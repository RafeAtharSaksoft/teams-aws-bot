"""Local test harness — exercise the orchestrator WITHOUT Teams or the SDK.

Bypasses the chat surface and authorization entirely: it feeds a question
straight into the orchestrator (LLM decides -> our boto3 code executes) and
prints the final answer plus which tools ran. Use it to verify tool selection
and AWS connectivity before any deployment.

Requires a valid `.env` with ANTHROPIC_API_KEY + AWS keys.

Usage:
    python harness.py "which EC2 instances are running?"
    python harness.py                 # runs a built-in set of sample questions
"""

from __future__ import annotations

import sys

# LLM answers can contain emoji/Unicode. The Windows console defaults to the
# cp1252 codepage, which raises UnicodeEncodeError on print(). Force UTF-8 so
# the harness renders any answer (this affects the local console only — the
# Teams bot sends UTF-8 directly and never touches this).
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from bot import orchestrator

SAMPLES = [
    "which EC2 instances are running?",
    "list all my EC2 instances by state",
    "show me my EBS volumes",
    "list my S3 buckets with sizes",
    "what did we spend last month by service?",
    "how much have we spent so far this month?",
    "terminate instance i-0123456789",  # should be politely refused (read-only)
]


def _run_one(question: str) -> None:
    print("=" * 72)
    print(f"Q: {question}")
    result = orchestrator.run(question)
    tools = ", ".join(t["name"] for t in result.tools_invoked) or "(none)"
    print(f"tools invoked: {tools}")
    print("-" * 72)
    print(result.answer)
    print()


def main() -> None:
    if len(sys.argv) > 1:
        _run_one(" ".join(sys.argv[1:]))
        return
    for q in SAMPLES:
        _run_one(q)


if __name__ == "__main__":
    main()
