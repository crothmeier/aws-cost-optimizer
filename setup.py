from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="aws-cost-optimizer",
    version="1.0.0",
    author="AWS Cost Optimization Team",
    description="A CLI toolkit for optimizing AWS costs",
    long_description=long_description,
    long_description_content_type="text/markdown",
    packages=find_packages(),
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.8",
    install_requires=[
        "boto3>=1.28.0",
        "click>=8.1.0",
        "pandas>=2.0.0",
        "tabulate>=0.9.0",
        "python-dateutil>=2.8.0",
    ],
    entry_points={
        "console_scripts": [
            "aws-cost-optimizer=aws_cost_optimizer.cli:cli",
        ],
    },
)
