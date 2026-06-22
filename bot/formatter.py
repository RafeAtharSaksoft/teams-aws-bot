"""Format AWS tool results into Teams-readable text.

Teams messages have size limits, so large listings are truncated with a
"showing N of M" footer. Output is Markdown-ish plain text (Teams renders
basic Markdown); we avoid wide tables in favor of compact lines.
"""

from __future__ import annotations

from typing import Any

# Conservative cap well under Teams' hard limit, leaving room for the LLM's
# surrounding prose.
MAX_ITEMS = 25


def _truncate(items: list[Any], total: int) -> tuple[list[Any], str]:
    if total > len(items):
        return items, f"\n\n_Showing {len(items)} of {total}._"
    if total > MAX_ITEMS:
        return items[:MAX_ITEMS], f"\n\n_Showing {MAX_ITEMS} of {total}._"
    return items, ""


def format_result(tool_name: str, result: dict[str, Any]) -> str:
    """Render a single tool result. Falls back to a generic dump if unknown.

    This is primarily a safety net / direct-render path; in normal operation
    the LLM produces the final prose from the structured result. It is also
    used by the local test harness.
    """
    if isinstance(result, dict) and result.get("error"):
        return f"⚠️ {result['error']}"

    if tool_name in {"list_running_ec2", "list_all_ec2"}:
        return _format_instances(result)
    if tool_name == "describe_ec2_instance":
        return _format_instances(result)
    if tool_name == "list_ebs_volumes":
        return _format_volumes(result)
    if tool_name == "list_buckets_with_sizes":
        return _format_buckets(result)
    if tool_name in {"get_last_month_cost_by_service", "get_current_month_cost_by_service"}:
        return _format_cost(result)

    return f"```\n{result}\n```"


def _format_instances(result: dict[str, Any]) -> str:
    instances = result.get("instances", [])
    total = result.get("count", len(instances))
    if not instances:
        return "No matching EC2 instances found."
    shown, footer = _truncate(instances, total)
    lines = [f"**EC2 instances ({total}):**"]
    if result.get("by_state"):
        states = ", ".join(f"{k}: {v}" for k, v in result["by_state"].items())
        lines.append(f"_By state — {states}_")
    for i in shown:
        name = f" ({i['name']})" if i.get("name") else ""
        ip = i.get("public_ip") or i.get("private_ip") or "no-ip"
        lines.append(f"- `{i['instance_id']}`{name} — {i['type']}, {i['state']}, {i['az']}, {ip}")
    return "\n".join(lines) + footer


def _format_volumes(result: dict[str, Any]) -> str:
    volumes = result.get("volumes", [])
    total = result.get("count", len(volumes))
    if not volumes:
        return "No EBS volumes found."
    shown, footer = _truncate(volumes, total)
    lines = [f"**EBS volumes ({total}, {result.get('total_gib', 0)} GiB total):**"]
    for v in shown:
        attached = v["attachments"][0]["instance_id"] if v.get("attachments") else "unattached"
        lines.append(
            f"- `{v['volume_id']}` — {v['size_gib']} GiB {v['type']}, {v['state']}, {attached}"
        )
    return "\n".join(lines) + footer


def _format_buckets(result: dict[str, Any]) -> str:
    buckets = result.get("buckets", [])
    total = result.get("count", len(buckets))
    if not buckets:
        return "No S3 buckets found."
    shown, footer = _truncate(buckets, total)
    lines = [f"**S3 buckets ({total}):**"]
    for b in shown:
        size = b.get("size_human") or "size n/a"
        as_of = f" (as of {b['as_of'][:10]})" if b.get("as_of") else ""
        lines.append(f"- {b['bucket']} — {size}{as_of}")
    lines.append("\n_Sizes are from daily CloudWatch metrics, not live._")
    return "\n".join(lines) + footer


def _format_cost(result: dict[str, Any]) -> str:
    rows = result.get("by_service", [])
    period = result.get("period", {})
    currency = result.get("currency", "USD")
    header = f"**AWS cost {period.get('start')} → {period.get('end')} — total {result.get('total')} {currency}:**"
    if not rows:
        return header + "\n_No costs recorded for this period._"
    shown, footer = _truncate(rows, len(rows))
    lines = [header]
    for r in shown:
        lines.append(f"- {r['service']}: {r['amount']} {currency}")
    lines.append("\n_Cost Explorer data lags ~a day._")
    return "\n".join(lines) + footer
