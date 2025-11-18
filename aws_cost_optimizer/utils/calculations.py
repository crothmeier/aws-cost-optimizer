"""Cost calculation utilities."""

from datetime import datetime, timedelta
from typing import Dict, List, Optional


# AWS Pricing estimates (approximate, actual prices vary by region)
PRICING = {
    'ebs': {
        'gp3': 0.08,  # per GB-month
        'gp2': 0.10,
        'io1': 0.125,
        'io2': 0.125,
        'st1': 0.045,
        'sc1': 0.015,
        'standard': 0.05,
        'snapshot': 0.05
    },
    'ec2': {
        'elastic_ip': 0.005,  # per hour when not attached
    },
    's3': {
        'standard': 0.023,  # per GB-month
        'standard_ia': 0.0125,
        'onezone_ia': 0.01,
        'glacier_instant': 0.004,
        'glacier_flexible': 0.0036,
        'glacier_deep': 0.00099,
        'intelligent_tiering': 0.023
    },
    'nat_gateway': {
        'hourly': 0.045,
        'data_processing': 0.045  # per GB
    }
}


def calculate_ebs_cost(volume_size_gb: int, volume_type: str, hours_per_month: int = 730) -> float:
    """
    Calculate monthly cost for an EBS volume.

    Args:
        volume_size_gb: Volume size in GB
        volume_type: EBS volume type (gp2, gp3, io1, etc.)
        hours_per_month: Hours in the month (default: 730)

    Returns:
        Monthly cost in USD
    """
    price_per_gb = PRICING['ebs'].get(volume_type, 0.10)
    return volume_size_gb * price_per_gb


def calculate_snapshot_cost(snapshot_size_gb: int) -> float:
    """
    Calculate monthly cost for an EBS snapshot.

    Args:
        snapshot_size_gb: Snapshot size in GB

    Returns:
        Monthly cost in USD
    """
    return snapshot_size_gb * PRICING['ebs']['snapshot']


def calculate_elastic_ip_cost(hours_unattached: int) -> float:
    """
    Calculate cost for an unattached Elastic IP.

    Args:
        hours_unattached: Number of hours the IP has been unattached

    Returns:
        Cost in USD
    """
    return hours_unattached * PRICING['ec2']['elastic_ip']


def calculate_s3_storage_cost(size_gb: float, storage_class: str) -> float:
    """
    Calculate monthly S3 storage cost.

    Args:
        size_gb: Storage size in GB
        storage_class: S3 storage class

    Returns:
        Monthly cost in USD
    """
    # Normalize storage class name
    storage_class_key = storage_class.lower().replace('-', '_')
    price_per_gb = PRICING['s3'].get(storage_class_key, 0.023)
    return size_gb * price_per_gb


def calculate_s3_lifecycle_savings(
    current_size_gb: float,
    current_class: str,
    target_class: str,
    transition_percentage: float = 100.0
) -> Dict[str, float]:
    """
    Calculate potential savings from S3 lifecycle transition.

    Args:
        current_size_gb: Current storage size in GB
        current_class: Current storage class
        target_class: Target storage class
        transition_percentage: Percentage of data to transition

    Returns:
        Dict with current_cost, new_cost, and monthly_savings
    """
    size_to_transition = current_size_gb * (transition_percentage / 100.0)
    size_remaining = current_size_gb - size_to_transition

    current_cost = calculate_s3_storage_cost(current_size_gb, current_class)
    new_cost = (
        calculate_s3_storage_cost(size_remaining, current_class) +
        calculate_s3_storage_cost(size_to_transition, target_class)
    )

    return {
        'current_cost': current_cost,
        'new_cost': new_cost,
        'monthly_savings': current_cost - new_cost,
        'annual_savings': (current_cost - new_cost) * 12
    }


def calculate_nat_gateway_cost(hours: int, data_processed_gb: float = 0) -> float:
    """
    Calculate NAT Gateway cost.

    Args:
        hours: Number of hours the NAT Gateway has been running
        data_processed_gb: Amount of data processed in GB

    Returns:
        Total cost in USD
    """
    hourly_cost = hours * PRICING['nat_gateway']['hourly']
    data_cost = data_processed_gb * PRICING['nat_gateway']['data_processing']
    return hourly_cost + data_cost


def calculate_reserved_instance_savings(
    on_demand_hourly_rate: float,
    reserved_hourly_rate: float,
    hours_per_month: int = 730
) -> Dict[str, float]:
    """
    Calculate savings from Reserved Instances.

    Args:
        on_demand_hourly_rate: On-Demand hourly rate
        reserved_hourly_rate: Reserved Instance hourly rate
        hours_per_month: Hours per month (default: 730)

    Returns:
        Dict with savings information
    """
    monthly_on_demand = on_demand_hourly_rate * hours_per_month
    monthly_reserved = reserved_hourly_rate * hours_per_month
    monthly_savings = monthly_on_demand - monthly_reserved
    savings_percentage = (monthly_savings / monthly_on_demand) * 100 if monthly_on_demand > 0 else 0

    return {
        'monthly_on_demand_cost': monthly_on_demand,
        'monthly_reserved_cost': monthly_reserved,
        'monthly_savings': monthly_savings,
        'annual_savings': monthly_savings * 12,
        'savings_percentage': savings_percentage
    }


def calculate_spot_instance_savings(
    on_demand_hourly_rate: float,
    spot_hourly_rate: float,
    hours_per_month: int = 730,
    interruption_rate: float = 5.0
) -> Dict[str, float]:
    """
    Calculate potential savings from Spot Instances.

    Args:
        on_demand_hourly_rate: On-Demand hourly rate
        spot_hourly_rate: Spot Instance hourly rate
        hours_per_month: Hours per month (default: 730)
        interruption_rate: Expected interruption rate percentage

    Returns:
        Dict with savings information
    """
    monthly_on_demand = on_demand_hourly_rate * hours_per_month
    monthly_spot = spot_hourly_rate * hours_per_month

    # Adjust for interruption overhead
    overhead_factor = 1 + (interruption_rate / 100)
    adjusted_monthly_spot = monthly_spot * overhead_factor

    monthly_savings = monthly_on_demand - adjusted_monthly_spot
    savings_percentage = (monthly_savings / monthly_on_demand) * 100 if monthly_on_demand > 0 else 0

    return {
        'monthly_on_demand_cost': monthly_on_demand,
        'monthly_spot_cost': adjusted_monthly_spot,
        'monthly_savings': monthly_savings,
        'annual_savings': monthly_savings * 12,
        'savings_percentage': savings_percentage,
        'interruption_rate': interruption_rate
    }


def estimate_rightsizing_savings(
    current_hourly_rate: float,
    recommended_hourly_rate: float,
    utilization_percentage: float,
    hours_per_month: int = 730
) -> Dict[str, float]:
    """
    Calculate savings from rightsizing EC2 instances.

    Args:
        current_hourly_rate: Current instance hourly rate
        recommended_hourly_rate: Recommended instance hourly rate
        utilization_percentage: Current utilization percentage
        hours_per_month: Hours per month

    Returns:
        Dict with savings information
    """
    current_monthly_cost = current_hourly_rate * hours_per_month
    recommended_monthly_cost = recommended_hourly_rate * hours_per_month
    monthly_savings = current_monthly_cost - recommended_monthly_cost

    savings_percentage = (monthly_savings / current_monthly_cost) * 100 if current_monthly_cost > 0 else 0

    return {
        'current_monthly_cost': current_monthly_cost,
        'recommended_monthly_cost': recommended_monthly_cost,
        'monthly_savings': monthly_savings,
        'annual_savings': monthly_savings * 12,
        'savings_percentage': savings_percentage,
        'current_utilization': utilization_percentage
    }


def days_to_hours(days: int) -> int:
    """Convert days to hours."""
    return days * 24


def hours_to_days(hours: int) -> int:
    """Convert hours to days."""
    return hours // 24


def gb_to_tb(gb: float) -> float:
    """Convert GB to TB."""
    return gb / 1024.0


def tb_to_gb(tb: float) -> float:
    """Convert TB to GB."""
    return tb * 1024.0
