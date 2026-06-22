"""Orchestrator — the glue that enforces "LLM decides, our code executes".

Flow:
  1. Send the user's message + tool definitions to the LLM.
  2. If the LLM chose tool(s), run ONLY the ones in TOOL_IMPLS (never the LLM),
     append each assistant tool_call AND its matching tool-result message
     (Anthropic requires this pairing), and loop back to the LLM.
  3. When the LLM returns prose with no further tool calls, that's the answer.

A hard iteration cap prevents runaway tool loops.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from . import llm
from .aws_tools import TOOL_IMPLS
from .tools_schema import TOOLS

MAX_TOOL_ROUNDS = 5

SYSTEM_PROMPT = (
    "You are an assistant that answers questions about an AWS account by calling the "
    "provided read-only tools. Rules:\n"
    "- Only use the tools provided; never invent data or claim to perform actions you "
    "cannot (this bot is READ-ONLY — you cannot create, modify, or delete anything).\n"
    "- If asked to change/create/delete resources, politely explain that only read "
    "queries are supported.\n"
    "- S3 sizes are daily approximations, not live; cost data lags ~a day. Mention these "
    "caveats when relevant.\n"
    "- Summarize results clearly and concisely for a Teams chat. Use short Markdown lists."
)


@dataclass
class OrchestratorResult:
    answer: str
    tools_invoked: list[dict[str, Any]] = field(default_factory=list)


def run(user_text: str) -> OrchestratorResult:
    """Process one user message end to end and return the final answer text."""
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_text},
    ]
    invoked: list[dict[str, Any]] = []

    for _ in range(MAX_TOOL_ROUNDS):
        resp = llm.ask(messages, tools=TOOLS)

        if not resp.tool_calls:
            return OrchestratorResult(
                answer=resp.text or "I couldn't produce an answer.",
                tools_invoked=invoked,
            )

        # Echo the assistant message (carrying the tool_calls) into history.
        messages.append(resp.raw_message)

        # Execute each requested tool with OUR code and append its result.
        for call in resp.tool_calls:
            output = _execute(call.name, call.arguments)
            invoked.append({"name": call.name, "args": call.arguments})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": json.dumps(output, default=str),
                }
            )

    # Loop cap reached — ask once more for a final answer without tools.
    final = llm.ask(messages)
    return OrchestratorResult(
        answer=final.text or "I reached the tool-call limit without a final answer.",
        tools_invoked=invoked,
    )


def _execute(name: str, args: dict[str, Any]) -> Any:
    """Run a tool by name. Unknown names are refused, never guessed."""
    impl = TOOL_IMPLS.get(name)
    if impl is None:
        return {"error": f"Unknown tool '{name}'. No action taken."}
    try:
        return impl(**args)
    except TypeError as exc:
        return {"error": f"Bad arguments for '{name}': {exc}"}
    except Exception as exc:  # surface AWS/permission errors to the LLM
        return {"error": f"'{name}' failed: {exc}"}
