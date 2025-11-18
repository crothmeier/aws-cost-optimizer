"""AWS Client utilities for interacting with AWS services."""

import boto3
from typing import Optional
from botocore.exceptions import ClientError, NoCredentialsError


class AWSClientManager:
    """Manages AWS client connections and provides helper methods."""

    def __init__(self, region: Optional[str] = None, profile: Optional[str] = None):
        """
        Initialize AWS client manager.

        Args:
            region: AWS region (defaults to default region in config)
            profile: AWS profile name (defaults to default profile)
        """
        self.region = region
        self.profile = profile
        self.session = self._create_session()

    def _create_session(self):
        """Create boto3 session with specified profile and region."""
        session_kwargs = {}
        if self.profile:
            session_kwargs['profile_name'] = self.profile
        if self.region:
            session_kwargs['region_name'] = self.region
        return boto3.Session(**session_kwargs)

    def get_client(self, service: str):
        """
        Get boto3 client for specified service.

        Args:
            service: AWS service name (e.g., 'ec2', 's3', 'cloudwatch')

        Returns:
            boto3 client object
        """
        try:
            return self.session.client(service)
        except NoCredentialsError:
            raise Exception(
                "AWS credentials not found. Please configure AWS credentials using "
                "'aws configure' or set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY "
                "environment variables."
            )

    def get_resource(self, service: str):
        """
        Get boto3 resource for specified service.

        Args:
            service: AWS service name (e.g., 'ec2', 's3')

        Returns:
            boto3 resource object
        """
        try:
            return self.session.resource(service)
        except NoCredentialsError:
            raise Exception(
                "AWS credentials not found. Please configure AWS credentials."
            )

    def get_all_regions(self, service: str = 'ec2') -> list:
        """
        Get all available AWS regions for a service.

        Args:
            service: AWS service name

        Returns:
            List of region names
        """
        client = self.get_client(service)
        try:
            regions = client.describe_regions()['Regions']
            return [region['RegionName'] for region in regions]
        except ClientError:
            # Fallback to common regions if describe_regions fails
            return [
                'us-east-1', 'us-east-2', 'us-west-1', 'us-west-2',
                'eu-west-1', 'eu-west-2', 'eu-central-1',
                'ap-southeast-1', 'ap-southeast-2', 'ap-northeast-1'
            ]

    def validate_credentials(self) -> bool:
        """
        Validate AWS credentials by making a simple API call.

        Returns:
            True if credentials are valid, False otherwise
        """
        try:
            sts = self.get_client('sts')
            sts.get_caller_identity()
            return True
        except (ClientError, NoCredentialsError):
            return False
