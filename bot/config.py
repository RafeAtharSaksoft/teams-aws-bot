"""Central configuration. Loads `.env` once and exposes typed settings.

Every secret and tunable lives here so the rest of the code never reads
``os.environ`` directly. The bot-identity keys (the ``CONNECTIONS__...``
hierarchy) are consumed separately by the Agents SDK in ``app.py`` via
``load_configuration_from_env`` — we do not duplicate them here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

# Load .env into the process environment exactly once, at import time.
load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _csv(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # --- LLM (LiteLLM) ---
    llm_model: str = field(default_factory=lambda: os.environ.get("LLM_MODEL", "anthropic/claude-sonnet-4-6"))
    llm_max_tokens: int = field(default_factory=lambda: int(os.environ.get("LLM_MAX_TOKENS", "1024")))
    # Retries for transient provider errors (e.g. "Server disconnected").
    llm_num_retries: int = field(default_factory=lambda: int(os.environ.get("LLM_NUM_RETRIES", "2")))
    # Per-request timeout (seconds) so a hung call fails fast instead of
    # stalling past the Teams response window.
    llm_timeout: int = field(default_factory=lambda: int(os.environ.get("LLM_TIMEOUT", "30")))

    # --- AWS ---
    aws_region: str = field(default_factory=lambda: os.environ.get("AWS_REGION", "us-east-1"))

    # --- Authorization ---
    # Lower-cased for case-insensitive matching. Entries may be emails,
    # UPNs, or Entra AAD object-id GUIDs.
    read_allowed_users: frozenset[str] = field(
        default_factory=lambda: frozenset(u.lower() for u in _csv("READ_ALLOWED_USERS"))
    )
    dev_allow_anonymous: bool = field(default_factory=lambda: _bool("DEV_ALLOW_ANONYMOUS", False))

    # --- Server ---
    # Bind 0.0.0.0 so a reverse proxy / sibling container can reach the app.
    # Override with HOST=127.0.0.1 for purely local runs if preferred.
    host: str = field(default_factory=lambda: os.environ.get("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.environ.get("PORT", "3978")))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton."""
    return Settings()
