"""Tool definitions handed to the LLM.

OpenAI-style JSON-schema function definitions (the shape LiteLLM expects
across providers). These tell the model WHAT it may ask for; the actual
execution lives in ``aws_tools.TOOL_IMPLS``. Keep names in sync with that
registry.
"""

from __future__ import annotations

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_running_ec2",
            "description": "List EC2 instances currently in the 'running' state, with id, name, type, AZ and IPs.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_all_ec2",
            "description": "List ALL EC2 instances regardless of state (running, stopped, terminated, etc.), with a count grouped by state.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_ec2_instance",
            "description": "Get details for a single EC2 instance, looked up by its instance id or by its Name tag.",
            "parameters": {
                "type": "object",
                "properties": {
                    "instance_id": {
                        "type": "string",
                        "description": "The EC2 instance id, e.g. i-0abc123. Use this when the user gives an id.",
                    },
                    "name": {
                        "type": "string",
                        "description": "The value of the instance's Name tag. Use this when the user refers to an instance by name.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_ebs_volumes",
            "description": "List EBS volumes with size, type, state, encryption and attachment info, plus total provisioned GiB.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_buckets_with_sizes",
            "description": (
                "List S3 buckets with their approximate size. Sizes come from daily CloudWatch "
                "metrics (not a live measurement) and may be missing for new or empty buckets."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_last_month_cost_by_service",
            "description": "Report last calendar month's AWS cost broken down by service (UnblendedCost, USD). Cost data lags ~a day.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_month_cost_by_service",
            "description": "Report the current calendar month's AWS cost so far (month-to-date) broken down by service. Cost data lags ~a day.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
