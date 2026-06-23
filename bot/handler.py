"""Teams message handler — wires the pieces together for one turn.

Order of operations:
    authorize (who)  ->  orchestrate (decide + execute)  ->  reply  ->  audit

Authorization runs first so denied users cost us neither an LLM call nor an
AWS call. Every turn — allowed, denied, or errored — produces one audit record.
"""

from __future__ import annotations

import asyncio

from . import audit, authz, orchestrator


async def on_message(context) -> None:
    """Handle an incoming Teams 'message' activity."""
    activity = context.activity
    raw_text = (getattr(activity, "text", None) or "").strip()

    # Strip an @bot mention if present (Teams channel messages include it).
    try:
        recipient_id = activity.recipient.id
        cleaned = activity.remove_mention_text(recipient_id)
        if cleaned:
            raw_text = cleaned.strip()
    except Exception:  # not all activities support / need this
        pass

    auth = await authz.authorize(context)

    if not auth.authorized:
        await context.send_activity(authz.DENY_MESSAGE)
        audit.record(
            user=auth.identity,
            user_display=auth.display_name,
            authorized=False,
            raw_text=raw_text,
            outcome="denied",
        )
        return

    if not raw_text:
        await context.send_activity(
            "Ask me about your AWS account — e.g. *which EC2 instances are running?* "
            "or *last month's cost by service*."
        )
        audit.record(
            user=auth.identity,
            user_display=auth.display_name,
            authorized=True,
            raw_text=raw_text,
            outcome="empty_message",
        )
        return

    try:
        # orchestrator.run is synchronous and does blocking network I/O
        # (LiteLLM + boto3). Run it in a worker thread so it never blocks the
        # aiohttp event loop — keeps the bot responsive and lets the sync
        # LiteLLM client run in its supported (no-running-loop) context.
        result = await asyncio.to_thread(orchestrator.run, raw_text)
        await context.send_activity(result.answer)
        audit.record(
            user=auth.identity,
            user_display=auth.display_name,
            authorized=True,
            raw_text=raw_text,
            tools_invoked=result.tools_invoked,
            outcome="ok",
        )
    except Exception as exc:  # noqa: BLE001
        await context.send_activity(
            "Sorry — something went wrong handling that request. Please try again."
        )
        # Include the exception type (e.g. "APIConnectionError: Server
        # disconnected") so transient LLM/AWS failures are diagnosable from logs.
        audit.record(
            user=auth.identity,
            user_display=auth.display_name,
            authorized=True,
            raw_text=raw_text,
            outcome="error",
            error=f"{type(exc).__name__}: {exc}",
        )
