"""Reporting utilities for generating JSON and human-readable outputs."""

import json
from datetime import datetime
from typing import Dict, List, Any, Optional
from tabulate import tabulate
import pandas as pd


class Report:
    """Handles report generation in multiple formats."""

    def __init__(self, report_type: str, title: str):
        """
        Initialize report.

        Args:
            report_type: Type of report (e.g., 'unused-resources', 'savings-plan')
            title: Report title
        """
        self.report_type = report_type
        self.title = title
        self.timestamp = datetime.utcnow().isoformat()
        self.data = {}
        self.summary = {}

    def add_section(self, section_name: str, data: Any):
        """
        Add a section to the report.

        Args:
            section_name: Name of the section
            data: Data for the section (dict, list, or DataFrame)
        """
        self.data[section_name] = data

    def add_summary(self, key: str, value: Any):
        """
        Add summary information.

        Args:
            key: Summary key
            value: Summary value
        """
        self.summary[key] = value

    def to_json(self, output_file: Optional[str] = None) -> str:
        """
        Generate JSON report.

        Args:
            output_file: Optional file path to save JSON output

        Returns:
            JSON string
        """
        report_dict = {
            "report_type": self.report_type,
            "title": self.title,
            "timestamp": self.timestamp,
            "summary": self.summary,
            "data": self._serialize_data(self.data)
        }

        json_str = json.dumps(report_dict, indent=2, default=str)

        if output_file:
            with open(output_file, 'w') as f:
                f.write(json_str)

        return json_str

    def to_text(self, output_file: Optional[str] = None) -> str:
        """
        Generate human-readable text report.

        Args:
            output_file: Optional file path to save text output

        Returns:
            Formatted text string
        """
        lines = []
        lines.append("=" * 80)
        lines.append(f"{self.title}")
        lines.append("=" * 80)
        lines.append(f"Generated: {self.timestamp}")
        lines.append("")

        # Summary section
        if self.summary:
            lines.append("SUMMARY")
            lines.append("-" * 80)
            for key, value in self.summary.items():
                lines.append(f"  {key}: {value}")
            lines.append("")

        # Data sections
        for section_name, section_data in self.data.items():
            lines.append(f"\n{section_name.upper()}")
            lines.append("-" * 80)

            if isinstance(section_data, pd.DataFrame):
                if not section_data.empty:
                    lines.append(tabulate(section_data, headers='keys', tablefmt='grid', showindex=False))
                else:
                    lines.append("  No data found.")
            elif isinstance(section_data, list):
                if section_data:
                    if isinstance(section_data[0], dict):
                        # List of dicts - convert to table
                        df = pd.DataFrame(section_data)
                        lines.append(tabulate(df, headers='keys', tablefmt='grid', showindex=False))
                    else:
                        # Simple list
                        for item in section_data:
                            lines.append(f"  - {item}")
                else:
                    lines.append("  No data found.")
            elif isinstance(section_data, dict):
                for key, value in section_data.items():
                    lines.append(f"  {key}: {value}")
            else:
                lines.append(f"  {section_data}")

            lines.append("")

        text_output = "\n".join(lines)

        if output_file:
            with open(output_file, 'w') as f:
                f.write(text_output)

        return text_output

    def _serialize_data(self, data: Any) -> Any:
        """
        Serialize data for JSON output.

        Args:
            data: Data to serialize

        Returns:
            JSON-serializable data
        """
        if isinstance(data, pd.DataFrame):
            return data.to_dict('records')
        elif isinstance(data, dict):
            return {k: self._serialize_data(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._serialize_data(item) for item in data]
        else:
            return data


def format_cost(amount: float) -> str:
    """
    Format cost amount in USD.

    Args:
        amount: Cost amount

    Returns:
        Formatted string (e.g., '$123.45')
    """
    return f"${amount:,.2f}"


def format_percentage(value: float) -> str:
    """
    Format percentage value.

    Args:
        value: Percentage value (0-100)

    Returns:
        Formatted string (e.g., '45.67%')
    """
    return f"{value:.2f}%"


def print_success(message: str):
    """Print success message."""
    print(f"✓ {message}")


def print_error(message: str):
    """Print error message."""
    print(f"✗ ERROR: {message}")


def print_warning(message: str):
    """Print warning message."""
    print(f"⚠ WARNING: {message}")


def print_info(message: str):
    """Print info message."""
    print(f"ℹ {message}")
