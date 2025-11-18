"""Main CLI entry point for AWS Cost Optimizer."""

import click
from aws_cost_optimizer.utils.aws_client import AWSClientManager
from aws_cost_optimizer.utils.reporting import print_error, print_info


@click.group()
@click.option('--region', default=None, help='AWS region (defaults to default region)')
@click.option('--profile', default=None, help='AWS profile name (defaults to default profile)')
@click.pass_context
def cli(ctx, region, profile):
    """
    AWS Cost Optimizer - A toolkit for optimizing AWS costs.

    This tool helps you identify cost optimization opportunities in your AWS environment
    including unused resources, rightsizing recommendations, and savings plan options.
    """
    # Ensure context object exists
    ctx.ensure_object(dict)

    # Initialize AWS client manager
    aws_manager = AWSClientManager(region=region, profile=profile)

    # Validate credentials
    if not aws_manager.validate_credentials():
        print_error("Invalid AWS credentials. Please configure AWS credentials.")
        ctx.exit(1)

    # Store in context for subcommands
    ctx.obj['aws_manager'] = aws_manager
    ctx.obj['region'] = region
    ctx.obj['profile'] = profile


@cli.command('analyze-unused-resources')
@click.option('--all-regions', is_flag=True, help='Scan all AWS regions')
@click.option('--output', '-o', type=click.Path(), help='Output file path for JSON report')
@click.option('--format', 'output_format', type=click.Choice(['json', 'text', 'both']), default='text', help='Output format')
@click.pass_context
def analyze_unused_resources(ctx, all_regions, output, output_format):
    """
    Analyze and identify unused AWS resources.

    This command scans for:
    - Unattached EBS volumes
    - Idle EC2 instances (<5% CPU for 7 days)
    - Unused Elastic IPs
    - Empty S3 buckets
    - Orphaned snapshots
    """
    from aws_cost_optimizer.commands.analyze_unused import run_analysis
    run_analysis(ctx.obj['aws_manager'], all_regions, output, output_format)


@cli.command('recommend-savings-plans')
@click.option('--lookback-days', type=int, default=30, help='Days to analyze for usage patterns')
@click.option('--output', '-o', type=click.Path(), help='Output file path for JSON report')
@click.option('--format', 'output_format', type=click.Choice(['json', 'text', 'both']), default='text', help='Output format')
@click.pass_context
def recommend_savings_plans(ctx, lookback_days, output, output_format):
    """
    Analyze EC2 usage and recommend savings plans.

    This command analyzes:
    - EC2 usage patterns over the lookback period
    - Reserved Instance vs Savings Plan ROI
    - Spot Instance candidates
    """
    from aws_cost_optimizer.commands.savings_plans import run_analysis
    run_analysis(ctx.obj['aws_manager'], lookback_days, output, output_format)


@cli.command('s3-lifecycle-generator')
@click.option('--bucket', help='Specific bucket to analyze (analyzes all if not specified)')
@click.option('--min-size-gb', type=float, default=1.0, help='Minimum bucket size in GB to analyze')
@click.option('--output', '-o', type=click.Path(), help='Output file path for JSON report')
@click.option('--format', 'output_format', type=click.Choice(['json', 'text', 'both']), default='text', help='Output format')
@click.option('--generate-policies', is_flag=True, help='Generate lifecycle policy JSON files')
@click.pass_context
def s3_lifecycle_generator(ctx, bucket, min_size_gb, output, output_format, generate_policies):
    """
    Analyze S3 buckets and generate lifecycle policies.

    This command:
    - Analyzes S3 bucket access patterns
    - Generates lifecycle policies for Standard→IA→Glacier transitions
    - Calculates potential storage cost savings
    """
    from aws_cost_optimizer.commands.s3_lifecycle import run_analysis
    run_analysis(ctx.obj['aws_manager'], bucket, min_size_gb, output, output_format, generate_policies)


@cli.command('rightsizing-report')
@click.option('--lookback-days', type=int, default=14, help='Days to analyze CloudWatch metrics')
@click.option('--cpu-threshold', type=float, default=40.0, help='CPU threshold for rightsizing (%)')
@click.option('--memory-threshold', type=float, default=40.0, help='Memory threshold for rightsizing (%)')
@click.option('--output', '-o', type=click.Path(), help='Output file path for JSON report')
@click.option('--format', 'output_format', type=click.Choice(['json', 'text', 'both']), default='text', help='Output format')
@click.pass_context
def rightsizing_report(ctx, lookback_days, cpu_threshold, memory_threshold, output, output_format):
    """
    Generate EC2 and RDS rightsizing recommendations.

    This command analyzes:
    - CloudWatch metrics for CPU, memory, and network utilization
    - EC2 instance type recommendations
    - RDS instance sizing validation
    """
    from aws_cost_optimizer.commands.rightsizing import run_analysis
    run_analysis(ctx.obj['aws_manager'], lookback_days, cpu_threshold, memory_threshold, output, output_format)


if __name__ == '__main__':
    cli(obj={})
