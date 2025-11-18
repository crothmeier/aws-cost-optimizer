"""Command to analyze and identify unused AWS resources."""

from datetime import datetime, timedelta
import pandas as pd
from typing import List, Dict, Any
from botocore.exceptions import ClientError

from aws_cost_optimizer.utils.aws_client import AWSClientManager
from aws_cost_optimizer.utils.reporting import (
    Report, print_info, print_success, print_error, format_cost
)
from aws_cost_optimizer.utils.calculations import (
    calculate_ebs_cost, calculate_snapshot_cost, calculate_elastic_ip_cost
)


def find_unattached_volumes(aws_manager: AWSClientManager, region: str) -> List[Dict[str, Any]]:
    """Find unattached EBS volumes in a region."""
    print_info(f"Scanning for unattached EBS volumes in {region}...")

    ec2_client = aws_manager.get_client('ec2')
    unattached_volumes = []

    try:
        response = ec2_client.describe_volumes(
            Filters=[{'Name': 'status', 'Values': ['available']}]
        )

        for volume in response.get('Volumes', []):
            volume_id = volume['VolumeId']
            size_gb = volume['Size']
            volume_type = volume['VolumeType']
            create_time = volume['CreateTime']
            age_days = (datetime.now(create_time.tzinfo) - create_time).days

            monthly_cost = calculate_ebs_cost(size_gb, volume_type)

            unattached_volumes.append({
                'region': region,
                'volume_id': volume_id,
                'size_gb': size_gb,
                'volume_type': volume_type,
                'age_days': age_days,
                'monthly_cost_usd': round(monthly_cost, 2),
                'tags': {tag['Key']: tag['Value'] for tag in volume.get('Tags', [])}
            })

    except ClientError as e:
        print_error(f"Error scanning volumes in {region}: {e}")

    return unattached_volumes


def find_idle_instances(aws_manager: AWSClientManager, region: str, days: int = 7) -> List[Dict[str, Any]]:
    """Find EC2 instances with low CPU utilization."""
    print_info(f"Scanning for idle EC2 instances in {region}...")

    ec2_client = aws_manager.get_client('ec2')
    cloudwatch_client = aws_manager.get_client('cloudwatch')
    idle_instances = []

    try:
        # Get all running instances
        response = ec2_client.describe_instances(
            Filters=[{'Name': 'instance-state-name', 'Values': ['running']}]
        )

        for reservation in response.get('Reservations', []):
            for instance in reservation.get('Instances', []):
                instance_id = instance['InstanceId']
                instance_type = instance['InstanceType']

                # Get CPU utilization from CloudWatch
                end_time = datetime.utcnow()
                start_time = end_time - timedelta(days=days)

                try:
                    metrics = cloudwatch_client.get_metric_statistics(
                        Namespace='AWS/EC2',
                        MetricName='CPUUtilization',
                        Dimensions=[{'Name': 'InstanceId', 'Value': instance_id}],
                        StartTime=start_time,
                        EndTime=end_time,
                        Period=86400,  # 1 day
                        Statistics=['Average']
                    )

                    if metrics['Datapoints']:
                        avg_cpu = sum(dp['Average'] for dp in metrics['Datapoints']) / len(metrics['Datapoints'])

                        if avg_cpu < 5.0:  # Less than 5% CPU
                            launch_time = instance['LaunchTime']
                            age_days = (datetime.now(launch_time.tzinfo) - launch_time).days

                            idle_instances.append({
                                'region': region,
                                'instance_id': instance_id,
                                'instance_type': instance_type,
                                'avg_cpu_percent': round(avg_cpu, 2),
                                'age_days': age_days,
                                'private_ip': instance.get('PrivateIpAddress', 'N/A'),
                                'tags': {tag['Key']: tag['Value'] for tag in instance.get('Tags', [])}
                            })

                except ClientError:
                    # Skip instances we can't get metrics for
                    continue

    except ClientError as e:
        print_error(f"Error scanning instances in {region}: {e}")

    return idle_instances


def find_unused_elastic_ips(aws_manager: AWSClientManager, region: str) -> List[Dict[str, Any]]:
    """Find unattached Elastic IPs."""
    print_info(f"Scanning for unused Elastic IPs in {region}...")

    ec2_client = aws_manager.get_client('ec2')
    unused_ips = []

    try:
        response = ec2_client.describe_addresses()

        for address in response.get('Addresses', []):
            # Check if not associated with an instance
            if 'InstanceId' not in address:
                allocation_id = address.get('AllocationId', 'N/A')
                public_ip = address.get('PublicIp', 'N/A')

                # Estimate 30 days of waste (720 hours)
                monthly_cost = calculate_elastic_ip_cost(720)

                unused_ips.append({
                    'region': region,
                    'allocation_id': allocation_id,
                    'public_ip': public_ip,
                    'monthly_cost_usd': round(monthly_cost, 2),
                    'tags': {tag['Key']: tag['Value'] for tag in address.get('Tags', [])}
                })

    except ClientError as e:
        print_error(f"Error scanning Elastic IPs in {region}: {e}")

    return unused_ips


def find_empty_s3_buckets(aws_manager: AWSClientManager) -> List[Dict[str, Any]]:
    """Find empty S3 buckets."""
    print_info("Scanning for empty S3 buckets...")

    s3_client = aws_manager.get_client('s3')
    empty_buckets = []

    try:
        response = s3_client.list_buckets()

        for bucket in response.get('Buckets', []):
            bucket_name = bucket['Name']

            try:
                # Check if bucket is empty
                objects = s3_client.list_objects_v2(Bucket=bucket_name, MaxKeys=1)

                if objects.get('KeyCount', 0) == 0:
                    # Get bucket region
                    try:
                        location = s3_client.get_bucket_location(Bucket=bucket_name)
                        region = location['LocationConstraint'] or 'us-east-1'
                    except ClientError:
                        region = 'unknown'

                    create_date = bucket['CreationDate']
                    age_days = (datetime.now(create_date.tzinfo) - create_date).days

                    empty_buckets.append({
                        'bucket_name': bucket_name,
                        'region': region,
                        'age_days': age_days,
                        'created_date': create_date.strftime('%Y-%m-%d')
                    })

            except ClientError:
                # Skip buckets we can't access
                continue

    except ClientError as e:
        print_error(f"Error scanning S3 buckets: {e}")

    return empty_buckets


def find_orphaned_snapshots(aws_manager: AWSClientManager, region: str) -> List[Dict[str, Any]]:
    """Find EBS snapshots with no corresponding volume."""
    print_info(f"Scanning for orphaned snapshots in {region}...")

    ec2_client = aws_manager.get_client('ec2')
    orphaned_snapshots = []

    try:
        # Get all snapshots owned by this account
        response = ec2_client.describe_snapshots(OwnerIds=['self'])
        snapshots = response.get('Snapshots', [])

        # Get all volume IDs
        volumes_response = ec2_client.describe_volumes()
        volume_ids = {vol['VolumeId'] for vol in volumes_response.get('Volumes', [])}

        for snapshot in snapshots:
            snapshot_id = snapshot['SnapshotId']
            volume_id = snapshot.get('VolumeId', '')

            # Check if source volume still exists
            if volume_id and volume_id not in volume_ids:
                size_gb = snapshot['VolumeSize']
                start_time = snapshot['StartTime']
                age_days = (datetime.now(start_time.tzinfo) - start_time).days

                monthly_cost = calculate_snapshot_cost(size_gb)

                orphaned_snapshots.append({
                    'region': region,
                    'snapshot_id': snapshot_id,
                    'volume_id': volume_id,
                    'size_gb': size_gb,
                    'age_days': age_days,
                    'monthly_cost_usd': round(monthly_cost, 2),
                    'description': snapshot.get('Description', 'N/A')
                })

    except ClientError as e:
        print_error(f"Error scanning snapshots in {region}: {e}")

    return orphaned_snapshots


def run_analysis(
    aws_manager: AWSClientManager,
    all_regions: bool,
    output_file: str,
    output_format: str
):
    """Run the unused resources analysis."""
    print_info("Starting unused resources analysis...")

    # Determine regions to scan
    if all_regions:
        regions = aws_manager.get_all_regions()
        print_info(f"Scanning {len(regions)} regions...")
    else:
        regions = [aws_manager.region or 'us-east-1']

    # Collect data
    all_unattached_volumes = []
    all_idle_instances = []
    all_unused_ips = []
    all_orphaned_snapshots = []

    for region in regions:
        # Create regional client manager
        regional_manager = AWSClientManager(region=region, profile=aws_manager.profile)

        all_unattached_volumes.extend(find_unattached_volumes(regional_manager, region))
        all_idle_instances.extend(find_idle_instances(regional_manager, region))
        all_unused_ips.extend(find_unused_elastic_ips(regional_manager, region))
        all_orphaned_snapshots.extend(find_orphaned_snapshots(regional_manager, region))

    # S3 is global, scan once
    empty_buckets = find_empty_s3_buckets(aws_manager)

    # Calculate total savings
    total_ebs_savings = sum(v['monthly_cost_usd'] for v in all_unattached_volumes)
    total_ip_savings = sum(ip['monthly_cost_usd'] for ip in all_unused_ips)
    total_snapshot_savings = sum(s['monthly_cost_usd'] for s in all_orphaned_snapshots)
    total_monthly_savings = total_ebs_savings + total_ip_savings + total_snapshot_savings

    # Create report
    report = Report('unused-resources', 'Unused AWS Resources Analysis')

    # Add summary
    report.add_summary('Total Unattached Volumes', len(all_unattached_volumes))
    report.add_summary('Total Idle Instances', len(all_idle_instances))
    report.add_summary('Total Unused Elastic IPs', len(all_unused_ips))
    report.add_summary('Total Empty S3 Buckets', len(empty_buckets))
    report.add_summary('Total Orphaned Snapshots', len(all_orphaned_snapshots))
    report.add_summary('Estimated Monthly Savings', format_cost(total_monthly_savings))
    report.add_summary('Estimated Annual Savings', format_cost(total_monthly_savings * 12))

    # Add data sections
    if all_unattached_volumes:
        report.add_section('Unattached EBS Volumes', pd.DataFrame(all_unattached_volumes))
    else:
        report.add_section('Unattached EBS Volumes', [])

    if all_idle_instances:
        report.add_section('Idle EC2 Instances', pd.DataFrame(all_idle_instances))
    else:
        report.add_section('Idle EC2 Instances', [])

    if all_unused_ips:
        report.add_section('Unused Elastic IPs', pd.DataFrame(all_unused_ips))
    else:
        report.add_section('Unused Elastic IPs', [])

    if empty_buckets:
        report.add_section('Empty S3 Buckets', pd.DataFrame(empty_buckets))
    else:
        report.add_section('Empty S3 Buckets', [])

    if all_orphaned_snapshots:
        report.add_section('Orphaned Snapshots', pd.DataFrame(all_orphaned_snapshots))
    else:
        report.add_section('Orphaned Snapshots', [])

    # Add implementation commands
    commands = []
    if all_unattached_volumes:
        commands.append("# Delete unattached volumes (review carefully!):")
        for vol in all_unattached_volumes[:3]:  # Show first 3 as examples
            commands.append(f"aws ec2 delete-volume --volume-id {vol['volume_id']} --region {vol['region']}")
        if len(all_unattached_volumes) > 3:
            commands.append(f"# ... and {len(all_unattached_volumes) - 3} more")

    if all_unused_ips:
        commands.append("\n# Release unused Elastic IPs:")
        for ip in all_unused_ips[:3]:
            if ip['allocation_id'] != 'N/A':
                commands.append(f"aws ec2 release-address --allocation-id {ip['allocation_id']} --region {ip['region']}")

    if commands:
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
            report.to_json(json_file or 'unused_resources_report.json')
            print_success(f"JSON report saved to: {json_file or 'unused_resources_report.json'}")

    print_success(f"Analysis complete! Potential savings: {format_cost(total_monthly_savings)}/month")
