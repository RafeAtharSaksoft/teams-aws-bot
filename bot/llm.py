"""LLM abstraction — the only module that knows which provider/model is used.

Wraps ``litellm.completion`` behind a single ``ask`` function so the rest of
the code stays provider-agnostic. Swapping models or providers is a matter of
changing ``LLM_MODEL`` (and the matching API key) in ``.env`` — no code change.

The provider key (e.g. ``ANTHROPIC_API_KEY``) is read from the environment by
LiteLLM automatically.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import litellm

from .config import get_settings


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # The raw assistant tool_call object, needed to echo back into the
    # message history so the provider can pair it with a tool result.
    raw: Any


@dataclass
class LLMResponse:
    text: str | None
    tool_calls: list[ToolCall]
    # Raw assistant message — appended verbatim to history before tool results.
    raw_message: Any


def ask(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> LLMResponse:
    """Send messages (+ optional tools) to the configured model.

    Returns a normalized response. Tool-call arguments arrive from LiteLLM as
    a JSON *string*; we parse them into a dict here so callers never have to.
    """
    settings = get_settings()
    kwargs: dict[str, Any] = {
        "model": settings.llm_model,
        "messages": messages,
        "max_tokens": settings.llm_max_tokens,
        # LiteLLM retries transient provider/network errors (incl. the
        # httpx "Server disconnected" we saw) with backoff.
        "num_retries": settings.llm_num_retries,
        # Fail fast rather than hang past the Teams response window.
        "timeout": settings.llm_timeout,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    # NOTE: this is a SYNCHRONOUS, blocking call. It must NOT run directly on
    # the asyncio event loop — callers invoke the orchestrator via
    # asyncio.to_thread so this sync client runs in a worker thread (its
    # supported context). Running it inside a live event loop can drop the
    # connection ("Server disconnected").
    resp = litellm.completion(**kwargs)
    message = resp.choices[0].message

    tool_calls: list[ToolCall] = []
    for tc in (getattr(message, "tool_calls", None) or []):
        try:
            args = json.loads(tc.function.arguments) if tc.function.arguments else {}
        except (json.JSONDecodeError, TypeError):
            args = {}
        tool_calls.append(
            ToolCall(id=tc.id, name=tc.function.name, arguments=args, raw=tc)
        )

    return LLMResponse(
        text=getattr(message, "content", None),
        tool_calls=tool_calls,
        raw_message=message,
    )
