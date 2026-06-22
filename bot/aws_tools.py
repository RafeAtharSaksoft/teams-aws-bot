"""boto3 read-only tool implementations — the "hands".

ONLY this module touches AWS. The LLM never runs anything here; the
orchestrator looks a chosen tool name up in ``TOOL_IMPLS`` and calls it.

Each implementation returns a plain JSON-serializable dict/list so the
result can be (a) fed back to the LLM and (b) rendered by the formatter.

Data-source quirks honored here:
  * S3 sizes are NOT live — they come from the daily CloudWatch
    ``BucketSizeBytes`` metric, so results are "as of" yesterday-ish.
  * Cost Explorer lags ~a day and costs ~$0.01 per request, so each
    cost tool makes exactly ONE call and never loops.
"""

from __future__ import annotations

import datetime as dt
from functools import lru_cache
from typing import Any

import boto3

from .config import get_settings


@lru_cache(maxsize=1)
def _session() -> boto3.Session:
    """One shared boto3 Session built from configured region + env keys.

    Credentials are picked up by boto3 from the standard
    ``AWS_ACCESS_KEY_ID`` / ``AWS_SECRET_ACCESS_KEY`` env vars.
    """
    return boto3.Session(region_name=get_settings().aws_region)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _name_tag(tags: list[dict[str, str]] | None) -> str | None:
    for tag in tags or []:
        if tag.get("Key") == "Name":
            return tag.get("Value")
    return None


def _instance_summary(inst: dict[str, Any]) -> dict[str, Any]:
    return {
        "instance_id": inst.get("InstanceId"),
        "name": _name_tag(inst.get("Tags")),
        "type": inst.get("InstanceType"),
        "state": inst.get("State", {}).get("Name"),
        "az": inst.get("Placement", {}).get("AvailabilityZone"),
        "private_ip": inst.get("PrivateIpAddress"),
        "public_ip": inst.get("PublicIpAddress"),
        "launch_time": _iso(inst.get("LaunchTime")),
    }


def _iso(value: Any) -> str | None:
    if isinstance(value, dt.datetime):
        return value.isoformat()
    return value


def _iter_instances(reservations: list[dict[str, Any]]):
    for res in reservations:
        for inst in res.get("Instances", []):
            yield inst


# --------------------------------------------------------------------------
# EC2 tools
# --------------------------------------------------------------------------

def list_running_ec2() -> dict[str, Any]:
    ec2 = _session().client("ec2")
    resp = ec2.describe_instances(
        Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
    )
    instances = [_instance_summary(i) for i in _iter_instances(resp.get("Reservations", []))]
    return {"count": len(instances), "instances": instances}


def list_all_ec2() -> dict[str, Any]:
    ec2 = _session().client("ec2")
    resp = ec2.describe_instances()
    instances = [_instance_summary(i) for i in _iter_instances(resp.get("Reservations", []))]
    by_state: dict[str, int] = {}
    for inst in instances:
        by_state[inst["state"]] = by_state.get(inst["state"], 0) + 1
    return {"count": len(instances), "by_state": by_state, "instances": instances}


def describe_ec2_instance(instance_id: str | None = None, name: str | None = None) -> dict[str, Any]:
    if not instance_id and not name:
        return {"error": "Provide either instance_id or name."}
    ec2 = _session().client("ec2")
    if instance_id:
        filters = None
        kwargs: dict[str, Any] = {"InstanceIds": [instance_id]}
    else:
        filters = [{"Name": "tag:Name", "Values": [name]}]
        kwargs = {"Filters": filters}
    try:
        resp = ec2.describe_instances(**kwargs)
    except Exception as exc:  # invalid id, not found, etc.
        return {"error": str(exc)}
    matches = [_instance_summary(i) for i in _iter_instances(resp.get("Reservations", []))]
    if not matches:
        return {"error": "No matching instance found.", "queried": instance_id or name}
    return {"count": len(matches), "instances": matches}


def list_ebs_volumes() -> dict[str, Any]:
    ec2 = _session().client("ec2")
    resp = ec2.describe_volumes()
    volumes = []
    for vol in resp.get("Volumes", []):
        attachments = [
            {"instance_id": a.get("InstanceId"), "device": a.get("Device"), "state": a.get("State")}
            for a in vol.get("Attachments", [])
        ]
        volumes.append(
            {
                "volume_id": vol.get("VolumeId"),
                "size_gib": vol.get("Size"),
                "type": vol.get("VolumeType"),
                "state": vol.get("State"),
                "az": vol.get("AvailabilityZone"),
                "encrypted": vol.get("Encrypted"),
                "attachments": attachments,
            }
        )
    total_gib = sum(v["size_gib"] or 0 for v in volumes)
    return {"count": len(volumes), "total_gib": total_gib, "volumes": volumes}


# --------------------------------------------------------------------------
# S3 tool (sizes via daily CloudWatch metric — NOT live)
# --------------------------------------------------------------------------

def list_buckets_with_sizes() -> dict[str, Any]:
    s3 = _session().client("s3")
    cw = _session().client("cloudwatch")

    buckets_resp = s3.list_buckets()
    # CloudWatch S3 daily storage metrics live in us-east-1 regardless of
    # bucket region; query a 3-day window and take the latest datapoint.
    end = dt.datetime.utcnow()
    start = end - dt.timedelta(days=3)

    results = []
    for b in buckets_resp.get("Buckets", []):
        bucket_name = b["Name"]
        size_bytes: float | None = None
        as_of: str | None = None
        try:
            metric = cw.get_metric_statistics(
                Namespace="AWS/S3",
                MetricName="BucketSizeBytes",
                Dimensions=[
                    {"Name": "BucketName", "Value": bucket_name},
                    {"Name": "StorageType", "Value": "StandardStorage"},
                ],
                StartTime=start,
                EndTime=end,
                Period=86400,
                Statistics=["Average"],
            )
            points = sorted(metric.get("Datapoints", []), key=lambda p: p["Timestamp"])
            if points:
                latest = points[-1]
                size_bytes = latest["Average"]
                as_of = _iso(latest["Timestamp"])
        except Exception as exc:  # metric may not exist for empty buckets
            results.append({"bucket": bucket_name, "size_bytes": None, "note": str(exc)})
            continue
        results.append(
            {
                "bucket": bucket_name,
                "size_bytes": size_bytes,
                "size_human": _humanize_bytes(size_bytes),
                "as_of": as_of,
            }
        )
    return {
        "count": len(results),
        "buckets": results,
        "note": "Sizes come from daily CloudWatch metrics (StandardStorage); "
        "they are not live and may be missing for new/empty buckets.",
    }


def _humanize_bytes(n: float | None) -> str | None:
    if n is None:
        return None
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    size = float(n)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.1f} {unit}"
        size /= 1024
    return None


# --------------------------------------------------------------------------
# Cost Explorer tools (one call each — ~$0.01/request, no loops)
# --------------------------------------------------------------------------

def _cost_by_service(start: str, end: str) -> dict[str, Any]:
    ce = _session().client("ce")
    resp = ce.get_cost_and_usage(
        TimePeriod={"Start": start, "End": end},
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )
    rows = []
    total = 0.0
    unit = "USD"
    for result in resp.get("ResultsByTime", []):
        for group in result.get("Groups", []):
            amount = float(group["Metrics"]["UnblendedCost"]["Amount"])
            unit = group["Metrics"]["UnblendedCost"]["Unit"]
            if amount <= 0:
                continue
            rows.append({"service": group["Keys"][0], "amount": round(amount, 2)})
            total += amount
    rows.sort(key=lambda r: r["amount"], reverse=True)
    return {
        "period": {"start": start, "end": end},
        "currency": unit,
        "total": round(total, 2),
        "by_service": rows,
        "note": "Cost Explorer data lags ~a day; amounts are UnblendedCost.",
    }


def get_last_month_cost_by_service() -> dict[str, Any]:
    today = dt.date.today()
    first_this_month = today.replace(day=1)
    last_month_end = first_this_month  # CE end is exclusive
    last_month_start = (first_this_month - dt.timedelta(days=1)).replace(day=1)
    return _cost_by_service(last_month_start.isoformat(), last_month_end.isoformat())


def get_current_month_cost_by_service() -> dict[str, Any]:
    today = dt.date.today()
    start = today.replace(day=1)
    # CE end is exclusive; use tomorrow to include today's (partial) data.
    end = today + dt.timedelta(days=1)
    return _cost_by_service(start.isoformat(), end.isoformat())


# --------------------------------------------------------------------------
# Registry — the only names the orchestrator may execute.
# --------------------------------------------------------------------------

TOOL_IMPLS = {
    "list_running_ec2": list_running_ec2,
    "list_all_ec2": list_all_ec2,
    "describe_ec2_instance": describe_ec2_instance,
    "list_ebs_volumes": list_ebs_volumes,
    "list_buckets_with_sizes": list_buckets_with_sizes,
    "get_last_month_cost_by_service": get_last_month_cost_by_service,
    "get_current_month_cost_by_service": get_current_month_cost_by_service,
}
