# AWS Cost Optimizer

A comprehensive Python CLI toolkit for identifying and implementing AWS cost optimization opportunities. This tool helps DevOps engineers and cloud architects reduce AWS costs through automated analysis and actionable recommendations.

## Features

### 1. Analyze Unused Resources
Identify and eliminate waste by finding:
- Unattached EBS volumes
- Idle EC2 instances (< 5% CPU for 7 days)
- Unused Elastic IPs
- Empty S3 buckets
- Orphaned EBS snapshots

### 2. Recommend Savings Plans
Optimize compute costs through:
- EC2 usage pattern analysis
- Reserved Instance vs Savings Plan ROI calculations
- Spot Instance candidate identification
- Multi-year commitment recommendations

### 3. S3 Lifecycle Generator
Reduce storage costs by:
- Analyzing S3 bucket access patterns
- Generating lifecycle policies for Standard → IA → Glacier transitions
- Calculating storage cost savings
- Creating ready-to-apply lifecycle policy JSON files

### 4. Rightsizing Report
Right-size compute resources through:
- CloudWatch metrics analysis (CPU, memory, network)
- EC2 instance type recommendations
- RDS instance sizing validation
- Detailed implementation commands

## Installation

### Prerequisites
- Python 3.8 or higher
- AWS CLI configured with valid credentials
- Appropriate AWS IAM permissions (see [Required Permissions](#required-permissions))

### Install from source

```bash
git clone https://github.com/yourusername/aws-cost-optimizer.git
cd aws-cost-optimizer
pip install -e .
```

### Install dependencies only

```bash
pip install -r requirements.txt
```

## Quick Start

### Configure AWS Credentials

```bash
aws configure
# Or use environment variables:
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_DEFAULT_REGION=us-east-1
```

### Run Your First Analysis

```bash
# Analyze unused resources in default region
aws-cost-optimizer analyze-unused-resources

# Generate savings plan recommendations
aws-cost-optimizer recommend-savings-plans --lookback-days 30

# Analyze S3 lifecycle opportunities
aws-cost-optimizer s3-lifecycle-generator --min-size-gb 10

# Generate rightsizing report
aws-cost-optimizer rightsizing-report --lookback-days 14
```

## Usage

### Global Options

All commands support the following global options:

```bash
--region TEXT     AWS region (default: configured region)
--profile TEXT    AWS profile name (default: default profile)
```

### Command: analyze-unused-resources

Find and quantify unused AWS resources.

```bash
aws-cost-optimizer analyze-unused-resources [OPTIONS]
```

**Options:**
- `--all-regions` - Scan all AWS regions (default: current region only)
- `--output, -o PATH` - Output file path for report
- `--format [json|text|both]` - Output format (default: text)

**Example:**

```bash
# Analyze all regions and save both JSON and text reports
aws-cost-optimizer analyze-unused-resources \
  --all-regions \
  --output report.json \
  --format both

# Analyze specific region
aws-cost-optimizer --region us-west-2 analyze-unused-resources
```

**Sample Output:**

```
================================================================================
Unused AWS Resources Analysis
================================================================================
Generated: 2025-01-15T10:30:00

SUMMARY
--------------------------------------------------------------------------------
  Total Unattached Volumes: 15
  Total Idle Instances: 3
  Total Unused Elastic IPs: 5
  Total Empty S3 Buckets: 8
  Total Orphaned Snapshots: 12
  Estimated Monthly Savings: $456.78
  Estimated Annual Savings: $5,481.36
```

### Command: recommend-savings-plans

Analyze EC2 usage and recommend cost-saving purchasing options.

```bash
aws-cost-optimizer recommend-savings-plans [OPTIONS]
```

**Options:**
- `--lookback-days INTEGER` - Days to analyze (default: 30)
- `--output, -o PATH` - Output file path for report
- `--format [json|text|both]` - Output format (default: text)

**Example:**

```bash
# Analyze 60 days of usage
aws-cost-optimizer recommend-savings-plans \
  --lookback-days 60 \
  --output savings_report.json \
  --format both
```

**Sample Output:**

```
RESERVED INSTANCE RECOMMENDATIONS
--------------------------------------------------------------------------------
instance_type  count  monthly_savings_1yr  annual_savings_1yr  savings_percentage_1yr
m5.large       5      $125.50             $1,506.00           35.2%
t3.medium      10     $89.30              $1,071.60           28.5%
c5.xlarge      3      $67.20              $806.40             32.1%
```

### Command: s3-lifecycle-generator

Generate S3 lifecycle policies based on access patterns.

```bash
aws-cost-optimizer s3-lifecycle-generator [OPTIONS]
```

**Options:**
- `--bucket TEXT` - Specific bucket to analyze (default: all buckets)
- `--min-size-gb FLOAT` - Minimum bucket size in GB (default: 1.0)
- `--output, -o PATH` - Output file path for report
- `--format [json|text|both]` - Output format (default: text)
- `--generate-policies` - Generate lifecycle policy JSON files

**Example:**

```bash
# Analyze all buckets and generate policy files
aws-cost-optimizer s3-lifecycle-generator \
  --min-size-gb 5 \
  --generate-policies \
  --output s3_report.txt

# Analyze specific bucket
aws-cost-optimizer s3-lifecycle-generator \
  --bucket my-bucket-name \
  --generate-policies
```

**Generated Files:**

When using `--generate-policies`, lifecycle policy JSON files are created in the `lifecycle_policies/` directory:

```
lifecycle_policies/
├── my-bucket-1_lifecycle_policy.json
├── my-bucket-2_lifecycle_policy.json
└── ...
```

**Apply Policies:**

```bash
aws s3api put-bucket-lifecycle-configuration \
  --bucket my-bucket-name \
  --lifecycle-configuration file://lifecycle_policies/my-bucket-name_lifecycle_policy.json
```

### Command: rightsizing-report

Generate EC2 and RDS instance rightsizing recommendations.

```bash
aws-cost-optimizer rightsizing-report [OPTIONS]
```

**Options:**
- `--lookback-days INTEGER` - Days to analyze CloudWatch metrics (default: 14)
- `--cpu-threshold FLOAT` - CPU threshold for rightsizing % (default: 40.0)
- `--memory-threshold FLOAT` - Memory threshold for rightsizing % (default: 40.0)
- `--output, -o PATH` - Output file path for report
- `--format [json|text|both]` - Output format (default: text)

**Example:**

```bash
# Generate rightsizing report with custom thresholds
aws-cost-optimizer rightsizing-report \
  --lookback-days 30 \
  --cpu-threshold 30 \
  --output rightsizing.json \
  --format both
```

**Sample Output:**

```
EC2 RIGHTSIZING RECOMMENDATIONS
--------------------------------------------------------------------------------
instance_id        current_type  recommended_type  avg_cpu%  monthly_savings  annual_savings
i-0123456789abc   m5.2xlarge    m5.xlarge        25.3      $140.16          $1,681.92
i-0987654321xyz   c5.4xlarge    c5.2xlarge       18.7      $204.00          $2,448.00
```

## Output Formats

### Text Format
Human-readable tables with summary statistics and implementation commands.

### JSON Format
Structured data suitable for automation and integration with other tools.

**JSON Structure:**

```json
{
  "report_type": "unused-resources",
  "title": "Unused AWS Resources Analysis",
  "timestamp": "2025-01-15T10:30:00",
  "summary": {
    "Total Unattached Volumes": 15,
    "Estimated Monthly Savings": "$456.78"
  },
  "data": {
    "Unattached EBS Volumes": [...],
    "Idle EC2 Instances": [...]
  }
}
```

## Required Permissions

The tool requires the following IAM permissions:

### EC2 Permissions
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeInstances",
        "ec2:DescribeVolumes",
        "ec2:DescribeSnapshots",
        "ec2:DescribeAddresses",
        "ec2:DescribeRegions"
      ],
      "Resource": "*"
    }
  ]
}
```

### S3 Permissions
```json
{
  "Effect": "Allow",
  "Action": [
    "s3:ListAllMyBuckets",
    "s3:ListBucket",
    "s3:GetBucketLocation",
    "s3:GetLifecycleConfiguration",
    "s3:PutLifecycleConfiguration"
  ],
  "Resource": "*"
}
```

### CloudWatch Permissions
```json
{
  "Effect": "Allow",
  "Action": [
    "cloudwatch:GetMetricStatistics",
    "cloudwatch:ListMetrics"
  ],
  "Resource": "*"
}
```

### RDS Permissions
```json
{
  "Effect": "Allow",
  "Action": [
    "rds:DescribeDBInstances"
  ],
  "Resource": "*"
}
```

### STS Permissions (for credential validation)
```json
{
  "Effect": "Allow",
  "Action": [
    "sts:GetCallerIdentity"
  ],
  "Resource": "*"
}
```

## Cost Optimization Best Practices

1. **Regular Analysis**: Run analyses weekly or monthly to catch new optimization opportunities
2. **Start Small**: Begin with unused resources before tackling rightsizing
3. **Test First**: Always test rightsizing recommendations in non-production environments
4. **Monitor After Changes**: Watch CloudWatch metrics after implementing changes
5. **Use Tags**: Tag resources properly to exclude production workloads from automated cleanup
6. **Multi-Region**: Use `--all-regions` to find hidden costs across all regions
7. **Combine Strategies**: Use Reserved Instances for baseline, Spot for batch workloads

## Architecture

```
aws-cost-optimizer/
├── aws_cost_optimizer/
│   ├── __init__.py
│   ├── cli.py                 # Main CLI entry point
│   ├── commands/              # Command implementations
│   │   ├── analyze_unused.py
│   │   ├── savings_plans.py
│   │   ├── s3_lifecycle.py
│   │   └── rightsizing.py
│   └── utils/                 # Utility modules
│       ├── aws_client.py      # AWS SDK wrapper
│       ├── reporting.py       # Report generation
│       └── calculations.py    # Cost calculations
├── examples/
│   └── sample_output/         # Example reports
├── setup.py
├── requirements.txt
└── README.md
```

## Development

### Running Tests

```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest tests/

# Run with coverage
pytest --cov=aws_cost_optimizer tests/
```

### Code Quality

```bash
# Format code
black aws_cost_optimizer/

# Lint code
flake8 aws_cost_optimizer/

# Type checking
mypy aws_cost_optimizer/
```

## Troubleshooting

### Issue: "AWS credentials not found"

**Solution:** Configure AWS credentials using `aws configure` or set environment variables:
```bash
export AWS_ACCESS_KEY_ID=your_key
export AWS_SECRET_ACCESS_KEY=your_secret
```

### Issue: "Access Denied" errors

**Solution:** Ensure your IAM user/role has the required permissions listed in [Required Permissions](#required-permissions).

### Issue: No data returned for CloudWatch metrics

**Solution:** CloudWatch metrics may take time to populate. Try increasing `--lookback-days` or wait 24 hours for new instances.

### Issue: "Rate limit exceeded" errors

**Solution:** The tool queries many AWS APIs. If you hit rate limits:
- Reduce scope (don't use `--all-regions`)
- Increase time between runs
- Request a rate limit increase from AWS Support

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- Built for AWS Solutions Architect and DevOps interview preparation
- Pricing data is approximate and should be verified with AWS pricing calculator
- CloudWatch metrics require appropriate monitoring to be enabled

## Roadmap

- [ ] Add Lambda function cost optimization
- [ ] Integrate with AWS Cost Explorer API for actual costs
- [ ] Support for AWS Organizations (multi-account analysis)
- [ ] Web dashboard for visualizing savings
- [ ] Automated remediation options
- [ ] Cost anomaly detection
- [ ] Slack/email notifications for new opportunities

## Contact

For questions, issues, or suggestions, please open an issue on GitHub.

## Disclaimer

This tool provides cost optimization recommendations based on CloudWatch metrics and heuristics. Always review recommendations carefully before implementing changes. Actual AWS pricing varies by region and changes over time. Consult the AWS pricing calculator for accurate cost estimates.
