# AWS Cost Optimizer Examples

This directory contains example outputs and configurations for the AWS Cost Optimizer toolkit.

## Sample Outputs

### 1. Unused Resources Analysis

**File:** `sample_output/unused_resources_example.json`

Example output showing identified unused resources including:
- Unattached EBS volumes
- Idle EC2 instances
- Unused Elastic IPs
- Empty S3 buckets
- Orphaned snapshots

**Estimated Savings:** $5,481/year

### 2. S3 Lifecycle Recommendations

**File:** `sample_output/s3_lifecycle_example.json`

Example output showing S3 lifecycle optimization opportunities with:
- Access pattern analysis
- Storage class recommendations
- Cost savings calculations

**Estimated Savings:** $2,814/year

### 3. Sample Lifecycle Policy

**File:** `sample_lifecycle_policy.json`

Ready-to-apply S3 lifecycle policy that:
- Transitions to Standard-IA after 90 days
- Transitions to Glacier after 180 days

**Apply with:**
```bash
aws s3api put-bucket-lifecycle-configuration \
  --bucket your-bucket-name \
  --lifecycle-configuration file://sample_lifecycle_policy.json
```

## Usage Scenarios

### Scenario 1: Cost Reduction Initiative

**Goal:** Reduce AWS bill by 20% in Q1

**Approach:**
1. Run `analyze-unused-resources` across all regions
2. Clean up unused resources (quick wins)
3. Run `rightsizing-report` for long-term optimization
4. Implement Reserved Instances for steady-state workloads

**Commands:**
```bash
# Week 1: Find and remove waste
aws-cost-optimizer analyze-unused-resources --all-regions --format both -o week1_unused.json

# Week 2: Rightsize instances
aws-cost-optimizer rightsizing-report --lookback-days 30 --format both -o week2_rightsizing.json

# Week 3: Optimize storage
aws-cost-optimizer s3-lifecycle-generator --min-size-gb 10 --generate-policies --format both

# Week 4: Purchase commitments
aws-cost-optimizer recommend-savings-plans --lookback-days 60 --format both -o week4_savings.json
```

### Scenario 2: Monthly Cost Optimization Review

**Goal:** Continuous cost optimization

**Approach:**
Run monthly analysis and track trends

**Cron Job:**
```bash
# Add to crontab (runs on 1st of each month at 6 AM)
0 6 1 * * /usr/local/bin/aws-cost-optimizer analyze-unused-resources --all-regions --output /reports/$(date +\%Y-\%m)_unused.json --format both
```

### Scenario 3: Pre-Reserved Instance Purchase

**Goal:** Determine optimal RI commitment

**Approach:**
Analyze 90 days of usage before purchasing RIs

**Commands:**
```bash
# Analyze extended period for accurate recommendations
aws-cost-optimizer recommend-savings-plans \
  --lookback-days 90 \
  --output ri_analysis_90d.json \
  --format both

# Cross-reference with rightsizing to ensure instances won't change
aws-cost-optimizer rightsizing-report \
  --lookback-days 90 \
  --cpu-threshold 50 \
  --output rightsizing_90d.json \
  --format both
```

## Integration Examples

### Example 1: CI/CD Pipeline Integration

**Use Case:** Run cost analysis in CI/CD and fail if waste exceeds threshold

**GitHub Actions Workflow:**
```yaml
name: Cost Optimization Check
on:
  schedule:
    - cron: '0 0 * * 0'  # Weekly on Sunday

jobs:
  cost-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2

      - name: Setup Python
        uses: actions/setup-python@v2
        with:
          python-version: '3.9'

      - name: Install AWS Cost Optimizer
        run: |
          pip install -e .

      - name: Run Cost Analysis
        env:
          AWS_ACCESS_KEY_ID: ${{ secrets.AWS_ACCESS_KEY_ID }}
          AWS_SECRET_ACCESS_KEY: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
        run: |
          aws-cost-optimizer analyze-unused-resources \
            --all-regions \
            --output report.json \
            --format json

      - name: Upload Report
        uses: actions/upload-artifact@v2
        with:
          name: cost-report
          path: report.json
```

### Example 2: Terraform Integration

**Use Case:** Generate reports before/after infrastructure changes

**Script:**
```bash
#!/bin/bash
# pre_terraform.sh

echo "Running pre-Terraform cost analysis..."

aws-cost-optimizer analyze-unused-resources \
  --output reports/pre_terraform_unused.json \
  --format json

aws-cost-optimizer rightsizing-report \
  --output reports/pre_terraform_rightsizing.json \
  --format json

echo "Baseline cost reports generated. Review before applying Terraform changes."
```

### Example 3: Slack Notifications

**Use Case:** Send cost optimization alerts to Slack

**Python Script:**
```python
#!/usr/bin/env python3
import json
import subprocess
import requests

# Run analysis
result = subprocess.run(
    ['aws-cost-optimizer', 'analyze-unused-resources', '--format', 'json'],
    capture_output=True,
    text=True
)

report = json.loads(result.stdout)
savings = report['summary']['Estimated Monthly Savings']

# Send to Slack
webhook_url = 'https://hooks.slack.com/services/YOUR/WEBHOOK/URL'
message = {
    'text': f'💰 AWS Cost Optimization Report',
    'attachments': [{
        'color': 'good',
        'fields': [
            {'title': 'Potential Monthly Savings', 'value': savings, 'short': True},
            {'title': 'Unused Volumes', 'value': report['summary']['Total Unattached Volumes'], 'short': True}
        ]
    }]
}

requests.post(webhook_url, json=message)
```

## Best Practices

1. **Start with low-hanging fruit**: Begin with unused resources analysis
2. **Test in non-production**: Validate rightsizing recommendations in dev/staging first
3. **Monitor after changes**: Watch CloudWatch metrics for 1-2 weeks after implementing changes
4. **Regular reviews**: Run analyses monthly or quarterly
5. **Tag resources**: Use tags to exclude critical resources from automated recommendations
6. **Document decisions**: Keep track of why certain recommendations weren't implemented
7. **Combine with AWS Cost Explorer**: Use both tools for comprehensive cost management

## Troubleshooting Examples

### Example: Large Account with Many Resources

**Problem:** Tool times out or runs slowly

**Solution:** Analyze specific regions or resource types
```bash
# Analyze one region at a time
for region in us-east-1 us-west-2 eu-west-1; do
  aws-cost-optimizer --region $region analyze-unused-resources \
    --output ${region}_report.json \
    --format json
done

# Combine reports later
```

### Example: Missing CloudWatch Metrics

**Problem:** No data for rightsizing analysis

**Solution:** Enable detailed monitoring and increase lookback period
```bash
# Enable detailed monitoring for EC2
aws ec2 monitor-instances --instance-ids i-1234567890abcdef0

# Use longer lookback period
aws-cost-optimizer rightsizing-report --lookback-days 30
```

## Additional Resources

- [AWS Cost Optimization Best Practices](https://aws.amazon.com/pricing/cost-optimization/)
- [AWS Well-Architected Framework - Cost Optimization](https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html)
- [AWS Trusted Advisor](https://aws.amazon.com/premiumsupport/technology/trusted-advisor/)
- [AWS Compute Optimizer](https://aws.amazon.com/compute-optimizer/)
