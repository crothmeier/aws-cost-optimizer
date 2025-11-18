"""Command to generate EC2 and RDS rightsizing recommendations."""

from datetime import datetime, timedelta
import pandas as pd
from typing import List, Dict, Any, Tuple
from botocore.exceptions import ClientError

from aws_cost_optimizer.utils.aws_client import AWSClientManager
from aws_cost_optimizer.utils.reporting import (
    Report, print_info, print_success, print_error, print_warning, format_cost
)
from aws_cost_optimizer.utils.calculations import estimate_rightsizing_savings


# EC2 instance type hierarchy (simplified)
INSTANCE_TYPE_DOWNSIZING = {
    # t3 family
    't3.2xlarge': 't3.xlarge',
    't3.xlarge': 't3.large',
    't3.large': 't3.medium',
    't3.medium': 't3.small',
    't3.small': 't3.micro',
    # m5 family
    'm5.24xlarge': 'm5.16xlarge',
    'm5.16xlarge': 'm5.12xlarge',
    'm5.12xlarge': 'm5.8xlarge',
    'm5.8xlarge': 'm5.4xlarge',
    'm5.4xlarge': 'm5.2xlarge',
    'm5.2xlarge': 'm5.xlarge',
    'm5.xlarge': 'm5.large',
    'm5.large': 't3.large',
    # c5 family
    'c5.24xlarge': 'c5.18xlarge',
    'c5.18xlarge': 'c5.12xlarge',
    'c5.12xlarge': 'c5.9xlarge',
    'c5.9xlarge': 'c5.4xlarge',
    'c5.4xlarge': 'c5.2xlarge',
    'c5.2xlarge': 'c5.xlarge',
    'c5.xlarge': 'c5.large',
    'c5.large': 't3.large',
    # r5 family
    'r5.24xlarge': 'r5.16xlarge',
    'r5.16xlarge': 'r5.12xlarge',
    'r5.12xlarge': 'r5.8xlarge',
    'r5.8xlarge': 'r5.4xlarge',
    'r5.4xlarge': 'r5.2xlarge',
    'r5.2xlarge': 'r5.xlarge',
    'r5.xlarge': 'r5.large',
    'r5.large': 'm5.large',
}

# Approximate pricing (actual prices vary)
INSTANCE_PRICING = {
    't3.micro': 0.0104,
    't3.small': 0.0208,
    't3.medium': 0.0416,
    't3.large': 0.0832,
    't3.xlarge': 0.1664,
    't3.2xlarge': 0.3328,
    'm5.large': 0.096,
    'm5.xlarge': 0.192,
    'm5.2xlarge': 0.384,
    'm5.4xlarge': 0.768,
    'm5.8xlarge': 1.536,
    'm5.12xlarge': 2.304,
    'm5.16xlarge': 3.072,
    'm5.24xlarge': 4.608,
    'c5.large': 0.085,
    'c5.xlarge': 0.170,
    'c5.2xlarge': 0.340,
    'c5.4xlarge': 0.680,
    'c5.9xlarge': 1.530,
    'c5.12xlarge': 2.040,
    'c5.18xlarge': 3.060,
    'c5.24xlarge': 4.080,
    'r5.large': 0.126,
    'r5.xlarge': 0.252,
    'r5.2xlarge': 0.504,
    'r5.4xlarge': 1.008,
    'r5.8xlarge': 2.016,
    'r5.12xlarge': 3.024,
    'r5.16xlarge': 4.032,
    'r5.24xlarge': 6.048,
}


def get_instance_price(instance_type: str) -> float:
    """Get hourly price for instance type."""
    return INSTANCE_PRICING.get(instance_type, 0.10)


def get_cloudwatch_metrics(
    cloudwatch_client,
    namespace: str,
    metric_name: str,
    dimensions: List[Dict],
    lookback_days: int
) -> List[float]:
    """Get CloudWatch metric data points."""
    try:
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=lookback_days)

        response = cloudwatch_client.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric_name,
            Dimensions=dimensions,
            StartTime=start_time,
            EndTime=end_time,
            Period=3600,  # 1 hour periods
            Statistics=['Average', 'Maximum']
        )

        if response['Datapoints']:
            averages = [dp['Average'] for dp in response['Datapoints']]
            return averages
        return []

    except ClientError:
        return []


def analyze_ec2_instances(
    aws_manager: AWSClientManager,
    lookback_days: int,
    cpu_threshold: float,
    memory_threshold: float
) -> List[Dict[str, Any]]:
    """Analyze EC2 instances for rightsizing opportunities."""
    print_info("Analyzing EC2 instances...")

    ec2_client = aws_manager.get_client('ec2')
    cloudwatch_client = aws_manager.get_client('cloudwatch')

    recommendations = []

    try:
        response = ec2_client.describe_instances(
            Filters=[{'Name': 'instance-state-name', 'Values': ['running']}]
        )

        for reservation in response.get('Reservations', []):
            for instance in reservation.get('Instances', []):
                instance_id = instance['InstanceId']
                instance_type = instance['InstanceType']

                print_info(f"Analyzing instance {instance_id} ({instance_type})...")

                # Get CPU metrics
                cpu_metrics = get_cloudwatch_metrics(
                    cloudwatch_client,
                    'AWS/EC2',
                    'CPUUtilization',
                    [{'Name': 'InstanceId', 'Value': instance_id}],
                    lookback_days
                )

                if not cpu_metrics:
                    continue

                avg_cpu = sum(cpu_metrics) / len(cpu_metrics)
                max_cpu = max(cpu_metrics)
                p95_cpu = sorted(cpu_metrics)[int(len(cpu_metrics) * 0.95)] if len(cpu_metrics) > 0 else 0

                # Determine if instance is underutilized
                if avg_cpu < cpu_threshold and instance_type in INSTANCE_TYPE_DOWNSIZING:
                    recommended_type = INSTANCE_TYPE_DOWNSIZING[instance_type]

                    current_price = get_instance_price(instance_type)
                    recommended_price = get_instance_price(recommended_type)

                    savings_info = estimate_rightsizing_savings(
                        current_price,
                        recommended_price,
                        avg_cpu
                    )

                    recommendations.append({
                        'resource_type': 'EC2',
                        'instance_id': instance_id,
                        'current_type': instance_type,
                        'recommended_type': recommended_type,
                        'avg_cpu_percent': round(avg_cpu, 2),
                        'max_cpu_percent': round(max_cpu, 2),
                        'p95_cpu_percent': round(p95_cpu, 2),
                        'current_monthly_cost': savings_info['current_monthly_cost'],
                        'recommended_monthly_cost': savings_info['recommended_monthly_cost'],
                        'monthly_savings': savings_info['monthly_savings'],
                        'annual_savings': savings_info['annual_savings'],
                        'savings_percentage': savings_info['savings_percentage'],
                        'tags': {tag['Key']: tag['Value'] for tag in instance.get('Tags', [])}
                    })

    except ClientError as e:
        print_error(f"Error analyzing EC2 instances: {e}")

    return recommendations


def analyze_rds_instances(
    aws_manager: AWSClientManager,
    lookback_days: int,
    cpu_threshold: float
) -> List[Dict[str, Any]]:
    """Analyze RDS instances for rightsizing opportunities."""
    print_info("Analyzing RDS instances...")

    rds_client = aws_manager.get_client('rds')
    cloudwatch_client = aws_manager.get_client('cloudwatch')

    recommendations = []

    # RDS instance type downsizing map (simplified)
    rds_downsizing = {
        'db.m5.4xlarge': 'db.m5.2xlarge',
        'db.m5.2xlarge': 'db.m5.xlarge',
        'db.m5.xlarge': 'db.m5.large',
        'db.m5.large': 'db.t3.large',
        'db.t3.2xlarge': 'db.t3.xlarge',
        'db.t3.xlarge': 'db.t3.large',
        'db.t3.large': 'db.t3.medium',
        'db.t3.medium': 'db.t3.small',
        'db.r5.4xlarge': 'db.r5.2xlarge',
        'db.r5.2xlarge': 'db.r5.xlarge',
        'db.r5.xlarge': 'db.r5.large',
    }

    # RDS pricing (approximate)
    rds_pricing = {
        'db.t3.small': 0.034,
        'db.t3.medium': 0.068,
        'db.t3.large': 0.136,
        'db.t3.xlarge': 0.272,
        'db.t3.2xlarge': 0.544,
        'db.m5.large': 0.192,
        'db.m5.xlarge': 0.384,
        'db.m5.2xlarge': 0.768,
        'db.m5.4xlarge': 1.536,
        'db.r5.large': 0.24,
        'db.r5.xlarge': 0.48,
        'db.r5.2xlarge': 0.96,
        'db.r5.4xlarge': 1.92,
    }

    try:
        response = rds_client.describe_db_instances()

        for db in response.get('DBInstances', []):
            db_identifier = db['DBInstanceIdentifier']
            db_instance_class = db['DBInstanceClass']
            db_status = db['DBInstanceStatus']

            if db_status != 'available':
                continue

            print_info(f"Analyzing RDS instance {db_identifier} ({db_instance_class})...")

            # Get CPU metrics
            cpu_metrics = get_cloudwatch_metrics(
                cloudwatch_client,
                'AWS/RDS',
                'CPUUtilization',
                [{'Name': 'DBInstanceIdentifier', 'Value': db_identifier}],
                lookback_days
            )

            if not cpu_metrics:
                continue

            avg_cpu = sum(cpu_metrics) / len(cpu_metrics)
            max_cpu = max(cpu_metrics)
            p95_cpu = sorted(cpu_metrics)[int(len(cpu_metrics) * 0.95)] if len(cpu_metrics) > 0 else 0

            # Get connection metrics
            conn_metrics = get_cloudwatch_metrics(
                cloudwatch_client,
                'AWS/RDS',
                'DatabaseConnections',
                [{'Name': 'DBInstanceIdentifier', 'Value': db_identifier}],
                lookback_days
            )

            avg_connections = sum(conn_metrics) / len(conn_metrics) if conn_metrics else 0

            # Determine if instance is underutilized
            if avg_cpu < cpu_threshold and db_instance_class in rds_downsizing:
                recommended_class = rds_downsizing[db_instance_class]

                current_price = rds_pricing.get(db_instance_class, 0.10)
                recommended_price = rds_pricing.get(recommended_class, 0.05)

                savings_info = estimate_rightsizing_savings(
                    current_price,
                    recommended_price,
                    avg_cpu
                )

                recommendations.append({
                    'resource_type': 'RDS',
                    'instance_id': db_identifier,
                    'current_type': db_instance_class,
                    'recommended_type': recommended_class,
                    'engine': db.get('Engine', 'unknown'),
                    'avg_cpu_percent': round(avg_cpu, 2),
                    'max_cpu_percent': round(max_cpu, 2),
                    'p95_cpu_percent': round(p95_cpu, 2),
                    'avg_connections': round(avg_connections, 2),
                    'current_monthly_cost': savings_info['current_monthly_cost'],
                    'recommended_monthly_cost': savings_info['recommended_monthly_cost'],
                    'monthly_savings': savings_info['monthly_savings'],
                    'annual_savings': savings_info['annual_savings'],
                    'savings_percentage': savings_info['savings_percentage']
                })

    except ClientError as e:
        print_error(f"Error analyzing RDS instances: {e}")

    return recommendations


def run_analysis(
    aws_manager: AWSClientManager,
    lookback_days: int,
    cpu_threshold: float,
    memory_threshold: float,
    output_file: str,
    output_format: str
):
    """Run the rightsizing analysis."""
    print_info("Starting rightsizing analysis...")

    # Analyze EC2 instances
    ec2_recommendations = analyze_ec2_instances(
        aws_manager,
        lookback_days,
        cpu_threshold,
        memory_threshold
    )

    # Analyze RDS instances
    rds_recommendations = analyze_rds_instances(
        aws_manager,
        lookback_days,
        cpu_threshold
    )

    # Combine recommendations
    all_recommendations = ec2_recommendations + rds_recommendations

    if not all_recommendations:
        print_info("No rightsizing opportunities found.")
        return

    # Sort by annual savings
    all_recommendations.sort(key=lambda x: x['annual_savings'], reverse=True)

    # Calculate totals
    total_ec2_savings = sum(r['annual_savings'] for r in ec2_recommendations)
    total_rds_savings = sum(r['annual_savings'] for r in rds_recommendations)
    total_annual_savings = total_ec2_savings + total_rds_savings

    # Create report
    report = Report('rightsizing', 'EC2 and RDS Rightsizing Recommendations')

    # Add summary
    report.add_summary('Analysis Period (Days)', lookback_days)
    report.add_summary('CPU Threshold (%)', cpu_threshold)
    report.add_summary('Total EC2 Recommendations', len(ec2_recommendations))
    report.add_summary('Total RDS Recommendations', len(rds_recommendations))
    report.add_summary('EC2 Annual Savings Potential', format_cost(total_ec2_savings))
    report.add_summary('RDS Annual Savings Potential', format_cost(total_rds_savings))
    report.add_summary('Total Annual Savings Potential', format_cost(total_annual_savings))

    # Add data sections
    if ec2_recommendations:
        ec2_display = [{k: v for k, v in r.items() if k != 'tags'} for r in ec2_recommendations]
        report.add_section('EC2 Rightsizing Recommendations', pd.DataFrame(ec2_display))
    else:
        report.add_section('EC2 Rightsizing Recommendations', [])

    if rds_recommendations:
        report.add_section('RDS Rightsizing Recommendations', pd.DataFrame(rds_recommendations))
    else:
        report.add_section('RDS Rightsizing Recommendations', [])

    # Add implementation guidance
    guidance = [
        "RIGHTSIZING IMPLEMENTATION STEPS:",
        "",
        "EC2 Instances:",
        "1. Review the recommendations and verify the proposed instance types",
        "2. Test the new instance type in a non-production environment first",
        "3. Schedule a maintenance window for the change",
        "4. Stop the instance: aws ec2 stop-instances --instance-ids <instance-id>",
        "5. Modify instance type: aws ec2 modify-instance-attribute --instance-id <instance-id> --instance-type <new-type>",
        "6. Start the instance: aws ec2 start-instances --instance-ids <instance-id>",
        "",
        "RDS Instances:",
        "1. Review the recommendations carefully",
        "2. Create a snapshot before making changes",
        "3. Modify the instance during a maintenance window:",
        "   aws rds modify-db-instance --db-instance-identifier <db-id> --db-instance-class <new-class> --apply-immediately",
        "",
        "IMPORTANT CONSIDERATIONS:",
        "- Rightsizing requires instance restart (downtime)",
        "- Always test in non-production first",
        "- Monitor performance after rightsizing",
        "- Consider Reserved Instances for long-term workloads",
        "- Review CloudWatch metrics to validate recommendations"
    ]

    report.add_section('Implementation Guidance', guidance)

    # Add specific commands
    if all_recommendations:
        commands = ["# Example rightsizing commands:", ""]
        for rec in all_recommendations[:3]:
            if rec['resource_type'] == 'EC2':
                commands.append(f"# {rec['instance_id']}: {rec['current_type']} → {rec['recommended_type']}")
                commands.append(f"aws ec2 stop-instances --instance-ids {rec['instance_id']}")
                commands.append(f"aws ec2 modify-instance-attribute --instance-id {rec['instance_id']} --instance-type {rec['recommended_type']}")
                commands.append(f"aws ec2 start-instances --instance-ids {rec['instance_id']}")
                commands.append("")
            else:  # RDS
                commands.append(f"# {rec['instance_id']}: {rec['current_type']} → {rec['recommended_type']}")
                commands.append(f"aws rds modify-db-instance --db-instance-identifier {rec['instance_id']} --db-instance-class {rec['recommended_type']} --apply-immediately")
                commands.append("")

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
            report.to_json(json_file or 'rightsizing_report.json')
            print_success(f"JSON report saved to: {json_file or 'rightsizing_report.json'}")

    print_success(f"Analysis complete! Potential savings: {format_cost(total_annual_savings)}/year")
