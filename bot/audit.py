"""Structured audit logging — one record per request.

Emits a single JSON line per interaction to stdout. On AWS (container/VM)
stdout is collected into CloudWatch Logs, satisfying the auditability
requirement: who asked, the raw text, the decision, what ran, and the outcome.
"""

from __future__ import annotations

import json
import logging
from typing import Any

_logger = logging.getLogger("teams_aws_bot.audit")
if not _logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(_handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False


def record(
    *,
    user: str,
    user_display: str | None,
    authorized: bool,
    raw_text: str,
    tools_invoked: list[dict[str, Any]] | None = None,
    outcome: str,
    error: str | None = None,
) -> None:
    """Write one structured audit record."""
    entry = {
        "event": "bot_request",
        "user": user,
        "user_display": user_display,
        "authorized": authorized,
        "raw_text": raw_text,
        "tools_invoked": tools_invoked or [],
        "outcome": outcome,
        "error": error,
    }
    _logger.info(json.dumps(entry, default=str))
