"""Command to analyze S3 buckets and generate lifecycle policies."""

import json
from datetime import datetime, timedelta
import pandas as pd
from typing import List, Dict, Any, Optional
from botocore.exceptions import ClientError

from aws_cost_optimizer.utils.aws_client import AWSClientManager
from aws_cost_optimizer.utils.reporting import (
    Report, print_info, print_success, print_error, print_warning, format_cost
)
from aws_cost_optimizer.utils.calculations import (
    calculate_s3_storage_cost, calculate_s3_lifecycle_savings, gb_to_tb
)


def get_bucket_size_and_class(s3_client, cloudwatch_client, bucket_name: str) -> Dict[str, Any]:
    """Get bucket size and storage class distribution."""
    try:
        # Get bucket size from CloudWatch
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=1)

        # Get StandardStorage metrics
        metrics = cloudwatch_client.get_metric_statistics(
            Namespace='AWS/S3',
            MetricName='BucketSizeBytes',
            Dimensions=[
                {'Name': 'BucketName', 'Value': bucket_name},
                {'Name': 'StorageType', 'Value': 'StandardStorage'}
            ],
            StartTime=start_time,
            EndTime=end_time,
            Period=86400,
            Statistics=['Average']
        )

        standard_size_bytes = 0
        if metrics['Datapoints']:
            standard_size_bytes = metrics['Datapoints'][0]['Average']

        standard_size_gb = standard_size_bytes / (1024 ** 3)

        # Try to get other storage class sizes
        storage_classes = {
            'StandardStorage': standard_size_gb,
            'StandardIAStorage': 0,
            'OneZoneIAStorage': 0,
            'GlacierStorage': 0,
            'DeepArchiveStorage': 0
        }

        for storage_type in ['StandardIAStorage', 'OneZoneIAStorage', 'GlacierStorage', 'DeepArchiveStorage']:
            try:
                metrics = cloudwatch_client.get_metric_statistics(
                    Namespace='AWS/S3',
                    MetricName='BucketSizeBytes',
                    Dimensions=[
                        {'Name': 'BucketName', 'Value': bucket_name},
                        {'Name': 'StorageType', 'Value': storage_type}
                    ],
                    StartTime=start_time,
                    EndTime=end_time,
                    Period=86400,
                    Statistics=['Average']
                )

                if metrics['Datapoints']:
                    size_bytes = metrics['Datapoints'][0]['Average']
                    storage_classes[storage_type] = size_bytes / (1024 ** 3)

            except ClientError:
                continue

        total_size_gb = sum(storage_classes.values())

        return {
            'total_size_gb': total_size_gb,
            'storage_classes': storage_classes
        }

    except ClientError as e:
        print_warning(f"Could not get size for bucket {bucket_name}: {e}")
        return {'total_size_gb': 0, 'storage_classes': {}}


def analyze_bucket_access_patterns(s3_client, cloudwatch_client, bucket_name: str) -> Dict[str, Any]:
    """Analyze bucket access patterns using CloudWatch metrics."""
    try:
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=30)

        # Get GET requests
        get_metrics = cloudwatch_client.get_metric_statistics(
            Namespace='AWS/S3',
            MetricName='AllRequests',
            Dimensions=[
                {'Name': 'BucketName', 'Value': bucket_name},
                {'Name': 'FilterId', 'Value': 'EntireBucket'}
            ],
            StartTime=start_time,
            EndTime=end_time,
            Period=86400,
            Statistics=['Sum']
        )

        total_requests = sum(dp['Sum'] for dp in get_metrics['Datapoints']) if get_metrics['Datapoints'] else 0
        avg_requests_per_day = total_requests / 30 if total_requests > 0 else 0

        # Determine access pattern
        if avg_requests_per_day == 0:
            access_pattern = 'no_access'
        elif avg_requests_per_day < 1:
            access_pattern = 'rare'
        elif avg_requests_per_day < 10:
            access_pattern = 'infrequent'
        else:
            access_pattern = 'frequent'

        return {
            'total_requests_30d': int(total_requests),
            'avg_requests_per_day': round(avg_requests_per_day, 2),
            'access_pattern': access_pattern
        }

    except ClientError:
        return {
            'total_requests_30d': 0,
            'avg_requests_per_day': 0,
            'access_pattern': 'unknown'
        }


def generate_lifecycle_policy(bucket_name: str, access_pattern: str, current_standard_size_gb: float) -> Dict[str, Any]:
    """Generate lifecycle policy based on access pattern."""

    # Policy templates based on access patterns
    policies = {
        'no_access': {
            'transition_to_ia_days': 30,
            'transition_to_glacier_days': 60,
            'transition_to_deep_archive_days': 90,
            'delete_after_days': None
        },
        'rare': {
            'transition_to_ia_days': 60,
            'transition_to_glacier_days': 120,
            'transition_to_deep_archive_days': 180,
            'delete_after_days': None
        },
        'infrequent': {
            'transition_to_ia_days': 90,
            'transition_to_glacier_days': 180,
            'transition_to_deep_archive_days': None,
            'delete_after_days': None
        },
        'frequent': {
            'transition_to_ia_days': None,
            'transition_to_glacier_days': None,
            'transition_to_deep_archive_days': None,
            'delete_after_days': None
        }
    }

    policy_params = policies.get(access_pattern, policies['infrequent'])

    # Build lifecycle rules
    rules = []

    rule = {
        'Id': f'{bucket_name}-lifecycle-optimization',
        'Status': 'Enabled',
        'Filter': {'Prefix': ''},
        'Transitions': []
    }

    if policy_params['transition_to_ia_days']:
        rule['Transitions'].append({
            'Days': policy_params['transition_to_ia_days'],
            'StorageClass': 'STANDARD_IA'
        })

    if policy_params['transition_to_glacier_days']:
        rule['Transitions'].append({
            'Days': policy_params['transition_to_glacier_days'],
            'StorageClass': 'GLACIER'
        })

    if policy_params['transition_to_deep_archive_days']:
        rule['Transitions'].append({
            'Days': policy_params['transition_to_deep_archive_days'],
            'StorageClass': 'DEEP_ARCHIVE'
        })

    if policy_params['delete_after_days']:
        rule['Expiration'] = {'Days': policy_params['delete_after_days']}

    if rule['Transitions'] or 'Expiration' in rule:
        rules.append(rule)

    lifecycle_policy = {
        'Rules': rules
    }

    return {
        'policy': lifecycle_policy,
        'policy_params': policy_params
    }


def calculate_policy_savings(current_size_gb: float, policy_params: Dict[str, Any]) -> Dict[str, float]:
    """Calculate potential savings from lifecycle policy."""
    current_cost = calculate_s3_storage_cost(current_size_gb, 'standard')

    # Estimate percentage of data in each tier after policy
    # This is a simplified model
    if policy_params['transition_to_ia_days']:
        ia_percentage = 30  # 30% moves to IA
    else:
        ia_percentage = 0

    if policy_params['transition_to_glacier_days']:
        glacier_percentage = 40  # 40% moves to Glacier
    else:
        glacier_percentage = 0

    if policy_params['transition_to_deep_archive_days']:
        deep_archive_percentage = 20  # 20% moves to Deep Archive
    else:
        deep_archive_percentage = 0

    standard_percentage = 100 - ia_percentage - glacier_percentage - deep_archive_percentage

    # Calculate new cost
    new_cost = (
        calculate_s3_storage_cost(current_size_gb * (standard_percentage / 100), 'standard') +
        calculate_s3_storage_cost(current_size_gb * (ia_percentage / 100), 'standard_ia') +
        calculate_s3_storage_cost(current_size_gb * (glacier_percentage / 100), 'glacier_flexible') +
        calculate_s3_storage_cost(current_size_gb * (deep_archive_percentage / 100), 'glacier_deep')
    )

    monthly_savings = current_cost - new_cost

    return {
        'current_monthly_cost': round(current_cost, 2),
        'new_monthly_cost': round(new_cost, 2),
        'monthly_savings': round(monthly_savings, 2),
        'annual_savings': round(monthly_savings * 12, 2),
        'savings_percentage': round((monthly_savings / current_cost * 100) if current_cost > 0 else 0, 2)
    }


def analyze_buckets(
    aws_manager: AWSClientManager,
    specific_bucket: Optional[str],
    min_size_gb: float
) -> List[Dict[str, Any]]:
    """Analyze S3 buckets and generate recommendations."""
    print_info("Analyzing S3 buckets...")

    s3_client = aws_manager.get_client('s3')
    cloudwatch_client = aws_manager.get_client('cloudwatch')

    bucket_analysis = []

    try:
        # Get buckets to analyze
        if specific_bucket:
            buckets = [{'Name': specific_bucket}]
        else:
            response = s3_client.list_buckets()
            buckets = response.get('Buckets', [])

        for bucket in buckets:
            bucket_name = bucket['Name']
            print_info(f"Analyzing bucket: {bucket_name}")

            # Get bucket size and storage classes
            size_info = get_bucket_size_and_class(s3_client, cloudwatch_client, bucket_name)

            # Skip if too small
            if size_info['total_size_gb'] < min_size_gb:
                continue

            # Analyze access patterns
            access_info = analyze_bucket_access_patterns(s3_client, cloudwatch_client, bucket_name)

            # Generate lifecycle policy
            current_standard_size = size_info['storage_classes'].get('StandardStorage', 0)

            if current_standard_size > 0:
                policy_info = generate_lifecycle_policy(
                    bucket_name,
                    access_info['access_pattern'],
                    current_standard_size
                )

                # Calculate savings
                savings_info = calculate_policy_savings(current_standard_size, policy_info['policy_params'])

                bucket_analysis.append({
                    'bucket_name': bucket_name,
                    'total_size_gb': round(size_info['total_size_gb'], 2),
                    'standard_storage_gb': round(current_standard_size, 2),
                    'access_pattern': access_info['access_pattern'],
                    'requests_per_day': access_info['avg_requests_per_day'],
                    'current_monthly_cost': savings_info['current_monthly_cost'],
                    'new_monthly_cost': savings_info['new_monthly_cost'],
                    'monthly_savings': savings_info['monthly_savings'],
                    'annual_savings': savings_info['annual_savings'],
                    'savings_percentage': savings_info['savings_percentage'],
                    'lifecycle_policy': policy_info['policy']
                })

    except ClientError as e:
        print_error(f"Error analyzing buckets: {e}")

    # Sort by annual savings
    bucket_analysis.sort(key=lambda x: x['annual_savings'], reverse=True)

    return bucket_analysis


def run_analysis(
    aws_manager: AWSClientManager,
    bucket: Optional[str],
    min_size_gb: float,
    output_file: str,
    output_format: str,
    generate_policies: bool
):
    """Run the S3 lifecycle analysis."""
    print_info("Starting S3 lifecycle analysis...")

    # Analyze buckets
    bucket_analysis = analyze_buckets(aws_manager, bucket, min_size_gb)

    if not bucket_analysis:
        print_info("No buckets found meeting the criteria.")
        return

    # Calculate total savings
    total_monthly_savings = sum(b['monthly_savings'] for b in bucket_analysis)
    total_annual_savings = sum(b['annual_savings'] for b in bucket_analysis)

    # Create report
    report = Report('s3-lifecycle', 'S3 Lifecycle Policy Recommendations')

    # Add summary
    report.add_summary('Buckets Analyzed', len(bucket_analysis))
    report.add_summary('Total Potential Monthly Savings', format_cost(total_monthly_savings))
    report.add_summary('Total Potential Annual Savings', format_cost(total_annual_savings))

    # Prepare data for display (without lifecycle_policy field)
    display_data = []
    for b in bucket_analysis:
        display_data.append({
            'bucket_name': b['bucket_name'],
            'total_size_gb': b['total_size_gb'],
            'standard_storage_gb': b['standard_storage_gb'],
            'access_pattern': b['access_pattern'],
            'requests_per_day': b['requests_per_day'],
            'current_monthly_cost': b['current_monthly_cost'],
            'monthly_savings': b['monthly_savings'],
            'annual_savings': b['annual_savings'],
            'savings_percentage': b['savings_percentage']
        })

    # Add data section
    if display_data:
        report.add_section('Lifecycle Recommendations', pd.DataFrame(display_data))
    else:
        report.add_section('Lifecycle Recommendations', [])

    # Generate policy files if requested
    if generate_policies:
        print_info("Generating lifecycle policy files...")
        import os
        os.makedirs('lifecycle_policies', exist_ok=True)

        for b in bucket_analysis:
            policy_file = f"lifecycle_policies/{b['bucket_name']}_lifecycle_policy.json"
            with open(policy_file, 'w') as f:
                json.dump(b['lifecycle_policy'], f, indent=2)
            print_success(f"Generated policy: {policy_file}")

        # Add implementation commands
        commands = [
            "# Apply lifecycle policies using AWS CLI:",
            ""
        ]
        for b in bucket_analysis[:5]:  # Show first 5 as examples
            policy_file = f"lifecycle_policies/{b['bucket_name']}_lifecycle_policy.json"
            commands.append(f"aws s3api put-bucket-lifecycle-configuration --bucket {b['bucket_name']} --lifecycle-configuration file://{policy_file}")

        if len(bucket_analysis) > 5:
            commands.append(f"# ... and {len(bucket_analysis) - 5} more")

        report.add_section('Implementation Commands', commands)

    # Output report
    if output_format in ['text', 'both']:
        text_file = output_file.replace('.json', '.txt') if output_file and output_file.endswith('.json') else output_file
        print("\n" + report.to_text(text_file))

    if output_format in ['json', 'both']:
        json_file = output_file if output_file and output_file.endswith('.json') else None
        if not json_file and output_file:
            json_file = output_file.replace('.txt', '.json')
        if json_file or output_format == 'json':
            report.to_json(json_file or 's3_lifecycle_report.json')
            print_success(f"JSON report saved to: {json_file or 's3_lifecycle_report.json'}")

    print_success(f"Analysis complete! Potential savings: {format_cost(total_annual_savings)}/year")
