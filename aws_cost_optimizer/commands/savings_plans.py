"""Command to analyze EC2 usage and recommend savings plans."""

from datetime import datetime, timedelta
import pandas as pd
from typing import List, Dict, Any
from collections import defaultdict
from botocore.exceptions import ClientError

from aws_cost_optimizer.utils.aws_client import AWSClientManager
from aws_cost_optimizer.utils.reporting import (
    Report, print_info, print_success, print_error, format_cost, format_percentage
)
from aws_cost_optimizer.utils.calculations import (
    calculate_reserved_instance_savings, calculate_spot_instance_savings
)


# Approximate EC2 pricing (actual prices vary by region and change over time)
EC2_PRICING = {
    't3.micro': {'on_demand': 0.0104, 'reserved_1yr': 0.0062, 'reserved_3yr': 0.0042, 'spot_avg': 0.0031},
    't3.small': {'on_demand': 0.0208, 'reserved_1yr': 0.0124, 'reserved_3yr': 0.0083, 'spot_avg': 0.0062},
    't3.medium': {'on_demand': 0.0416, 'reserved_1yr': 0.0248, 'reserved_3yr': 0.0166, 'spot_avg': 0.0125},
    't3.large': {'on_demand': 0.0832, 'reserved_1yr': 0.0496, 'reserved_3yr': 0.0332, 'spot_avg': 0.0250},
    'm5.large': {'on_demand': 0.096, 'reserved_1yr': 0.0587, 'reserved_3yr': 0.0397, 'spot_avg': 0.0288},
    'm5.xlarge': {'on_demand': 0.192, 'reserved_1yr': 0.1174, 'reserved_3yr': 0.0794, 'spot_avg': 0.0576},
    'm5.2xlarge': {'on_demand': 0.384, 'reserved_1yr': 0.2348, 'reserved_3yr': 0.1588, 'spot_avg': 0.1152},
    'c5.large': {'on_demand': 0.085, 'reserved_1yr': 0.0520, 'reserved_3yr': 0.0352, 'spot_avg': 0.0255},
    'c5.xlarge': {'on_demand': 0.170, 'reserved_1yr': 0.1040, 'reserved_3yr': 0.0704, 'spot_avg': 0.0510},
    'r5.large': {'on_demand': 0.126, 'reserved_1yr': 0.0771, 'reserved_3yr': 0.0521, 'spot_avg': 0.0378},
    'r5.xlarge': {'on_demand': 0.252, 'reserved_1yr': 0.1542, 'reserved_3yr': 0.1042, 'spot_avg': 0.0756},
}


def get_instance_price(instance_type: str, pricing_type: str = 'on_demand') -> float:
    """Get approximate hourly price for an instance type."""
    if instance_type in EC2_PRICING:
        return EC2_PRICING[instance_type].get(pricing_type, EC2_PRICING[instance_type]['on_demand'])
    # Default fallback pricing for unknown types
    return 0.10


def analyze_ec2_usage(aws_manager: AWSClientManager, lookback_days: int) -> List[Dict[str, Any]]:
    """Analyze EC2 instance usage patterns."""
    print_info(f"Analyzing EC2 usage over the last {lookback_days} days...")

    ec2_client = aws_manager.get_client('ec2')
    cloudwatch_client = aws_manager.get_client('cloudwatch')

    instance_usage = []

    try:
        # Get all instances (including stopped ones to see historical data)
        response = ec2_client.describe_instances()

        for reservation in response.get('Reservations', []):
            for instance in reservation.get('Instances', []):
                instance_id = instance['InstanceId']
                instance_type = instance['InstanceType']
                state = instance['State']['Name']
                launch_time = instance['LaunchTime']

                # Calculate runtime
                if state == 'running':
                    runtime_hours = lookback_days * 24
                else:
                    # For stopped instances, estimate based on launch time
                    age = datetime.now(launch_time.tzinfo) - launch_time
                    runtime_hours = min(age.total_seconds() / 3600, lookback_days * 24)

                # Get CloudWatch metrics for running instances
                avg_cpu = 0
                if state == 'running':
                    try:
                        end_time = datetime.utcnow()
                        start_time = end_time - timedelta(days=lookback_days)

                        metrics = cloudwatch_client.get_metric_statistics(
                            Namespace='AWS/EC2',
                            MetricName='CPUUtilization',
                            Dimensions=[{'Name': 'InstanceId', 'Value': instance_id}],
                            StartTime=start_time,
                            EndTime=end_time,
                            Period=86400,
                            Statistics=['Average']
                        )

                        if metrics['Datapoints']:
                            avg_cpu = sum(dp['Average'] for dp in metrics['Datapoints']) / len(metrics['Datapoints'])
                    except ClientError:
                        pass

                # Calculate costs
                on_demand_rate = get_instance_price(instance_type, 'on_demand')
                reserved_1yr_rate = get_instance_price(instance_type, 'reserved_1yr')
                spot_rate = get_instance_price(instance_type, 'spot_avg')

                instance_usage.append({
                    'instance_id': instance_id,
                    'instance_type': instance_type,
                    'state': state,
                    'runtime_hours': round(runtime_hours, 1),
                    'avg_cpu_percent': round(avg_cpu, 2),
                    'on_demand_hourly': on_demand_rate,
                    'reserved_1yr_hourly': reserved_1yr_rate,
                    'spot_hourly': spot_rate,
                    'tags': {tag['Key']: tag['Value'] for tag in instance.get('Tags', [])}
                })

    except ClientError as e:
        print_error(f"Error analyzing EC2 usage: {e}")

    return instance_usage


def recommend_reserved_instances(instance_usage: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Recommend Reserved Instances based on usage patterns."""
    print_info("Calculating Reserved Instance recommendations...")

    # Group instances by type
    instance_types = defaultdict(list)
    for instance in instance_usage:
        if instance['state'] == 'running':
            instance_types[instance['instance_type']].append(instance)

    recommendations = []

    for instance_type, instances in instance_types.items():
        count = len(instances)

        # Get pricing
        on_demand_rate = get_instance_price(instance_type, 'on_demand')
        reserved_1yr_rate = get_instance_price(instance_type, 'reserved_1yr')
        reserved_3yr_rate = get_instance_price(instance_type, 'reserved_3yr')

        # Calculate savings for 1-year RI
        savings_1yr = calculate_reserved_instance_savings(on_demand_rate, reserved_1yr_rate)

        # Calculate savings for 3-year RI
        savings_3yr = calculate_reserved_instance_savings(on_demand_rate, reserved_3yr_rate)

        # Total savings for all instances of this type
        total_monthly_savings_1yr = savings_1yr['monthly_savings'] * count
        total_monthly_savings_3yr = savings_3yr['monthly_savings'] * count

        recommendations.append({
            'instance_type': instance_type,
            'instance_count': count,
            'on_demand_monthly_cost': round(savings_1yr['monthly_on_demand_cost'] * count, 2),
            'reserved_1yr_monthly_cost': round(savings_1yr['monthly_reserved_cost'] * count, 2),
            'reserved_3yr_monthly_cost': round(savings_3yr['monthly_reserved_cost'] * count, 2),
            'monthly_savings_1yr': round(total_monthly_savings_1yr, 2),
            'annual_savings_1yr': round(total_monthly_savings_1yr * 12, 2),
            'monthly_savings_3yr': round(total_monthly_savings_3yr, 2),
            'annual_savings_3yr': round(total_monthly_savings_3yr * 12, 2),
            'savings_percentage_1yr': round(savings_1yr['savings_percentage'], 2),
            'savings_percentage_3yr': round(savings_3yr['savings_percentage'], 2)
        })

    # Sort by annual savings (1-year)
    recommendations.sort(key=lambda x: x['annual_savings_1yr'], reverse=True)

    return recommendations


def recommend_spot_instances(instance_usage: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Recommend Spot Instance candidates."""
    print_info("Identifying Spot Instance candidates...")

    spot_candidates = []

    for instance in instance_usage:
        if instance['state'] != 'running':
            continue

        instance_type = instance['instance_type']
        on_demand_rate = instance['on_demand_hourly']
        spot_rate = instance['spot_hourly']

        # Check if instance is a good spot candidate (stateless workloads, fault-tolerant)
        # For this example, we'll recommend instances with lower CPU that could handle interruptions
        if instance['avg_cpu_percent'] < 70:
            savings = calculate_spot_instance_savings(
                on_demand_rate,
                spot_rate,
                interruption_rate=5.0
            )

            spot_candidates.append({
                'instance_id': instance['instance_id'],
                'instance_type': instance_type,
                'avg_cpu_percent': instance['avg_cpu_percent'],
                'on_demand_monthly_cost': round(savings['monthly_on_demand_cost'], 2),
                'spot_monthly_cost': round(savings['monthly_spot_cost'], 2),
                'monthly_savings': round(savings['monthly_savings'], 2),
                'annual_savings': round(savings['annual_savings'], 2),
                'savings_percentage': round(savings['savings_percentage'], 2),
                'interruption_rate': savings['interruption_rate']
            })

    # Sort by annual savings
    spot_candidates.sort(key=lambda x: x['annual_savings'], reverse=True)

    return spot_candidates


def run_analysis(
    aws_manager: AWSClientManager,
    lookback_days: int,
    output_file: str,
    output_format: str
):
    """Run the savings plans analysis."""
    print_info("Starting savings plans analysis...")

    # Analyze EC2 usage
    instance_usage = analyze_ec2_usage(aws_manager, lookback_days)

    if not instance_usage:
        print_info("No EC2 instances found.")
        return

    # Generate recommendations
    ri_recommendations = recommend_reserved_instances(instance_usage)
    spot_recommendations = recommend_spot_instances(instance_usage)

    # Calculate totals
    total_ri_savings_1yr = sum(r['annual_savings_1yr'] for r in ri_recommendations)
    total_ri_savings_3yr = sum(r['annual_savings_3yr'] for r in ri_recommendations)
    total_spot_savings = sum(r['annual_savings'] for r in spot_recommendations)

    # Create report
    report = Report('savings-plans', 'EC2 Savings Plans Recommendations')

    # Add summary
    report.add_summary('Analysis Period (Days)', lookback_days)
    report.add_summary('Total EC2 Instances', len(instance_usage))
    report.add_summary('Running Instances', len([i for i in instance_usage if i['state'] == 'running']))
    report.add_summary('Reserved Instance Recommendations', len(ri_recommendations))
    report.add_summary('Spot Instance Candidates', len(spot_recommendations))
    report.add_summary('Potential Annual Savings (1-Year RI)', format_cost(total_ri_savings_1yr))
    report.add_summary('Potential Annual Savings (3-Year RI)', format_cost(total_ri_savings_3yr))
    report.add_summary('Potential Annual Savings (Spot)', format_cost(total_spot_savings))

    # Add data sections
    if ri_recommendations:
        report.add_section('Reserved Instance Recommendations', pd.DataFrame(ri_recommendations))
    else:
        report.add_section('Reserved Instance Recommendations', [])

    if spot_recommendations:
        report.add_section('Spot Instance Candidates', pd.DataFrame(spot_recommendations))
    else:
        report.add_section('Spot Instance Candidates', [])

    # Add implementation guidance
    guidance = [
        "IMPLEMENTATION STEPS:",
        "",
        "1. Reserved Instances (1-Year):",
        "   - Navigate to EC2 Console → Reserved Instances → Purchase Reserved Instances",
        "   - Select instance type, region, and 1-year term",
        "   - Choose 'All Upfront' for maximum savings",
        "",
        "2. Savings Plans (Alternative to RIs):",
        "   - Navigate to AWS Cost Management → Savings Plans",
        "   - Choose 'Compute Savings Plans' for flexibility across instance types",
        "   - Commit to hourly spend based on recommendations",
        "",
        "3. Spot Instances:",
        "   - Use Spot Instances for fault-tolerant, stateless workloads",
        "   - Implement Spot Instance interruption handling",
        "   - Consider Spot Fleet or Auto Scaling with mixed instance types",
        "",
        "IMPORTANT NOTES:",
        "- Reserved Instances require 1 or 3-year commitment",
        "- Savings Plans offer more flexibility than RIs",
        "- Spot Instances can be interrupted with 2-minute notice",
        "- Test workloads for Spot compatibility before migration"
    ]

    report.add_section('Implementation Guidance', guidance)

    # Output report
    if output_format in ['text', 'both']:
        text_file = output_file.replace('.json', '.txt') if output_file and output_file.endswith('.json') else output_file
        print("\n" + report.to_text(text_file))

    if output_format in ['json', 'both']:
        json_file = output_file if output_file and output_file.endswith('.json') else None
        if not json_file and output_file:
            json_file = output_file.replace('.txt', '.json')
        if json_file or output_format == 'json':
            report.to_json(json_file or 'savings_plans_report.json')
            print_success(f"JSON report saved to: {json_file or 'savings_plans_report.json'}")

    print_success(f"Analysis complete! Potential savings: {format_cost(total_ri_savings_1yr)}/year (1-Year RI)")
