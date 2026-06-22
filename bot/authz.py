"""Authorization — the "who". Runs BEFORE any LLM or AWS call.

Phase 1 has a single read tier gated by an allow-list of emails / UPNs
(and/or Entra AAD object-id GUIDs) in ``READ_ALLOWED_USERS``.

Identity resolution is the tricky part: the incoming Teams Activity exposes
``from_property.aad_object_id`` and ``.name`` directly, but NOT the user's
email/UPN. To match an email allow-list we must call the Teams roster API
(``TeamsInfo.get_member``). We try that first and fall back to the AAD object
id if the lookup is unavailable.

Local development (the Agents Playground in anonymous mode) has no real
identity at all; ``DEV_ALLOW_ANONYMOUS`` lets those requests through. It MUST
be false in any deployed environment.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import get_settings

# The Teams roster helper moved into microsoft-agents-hosting-teams in the new
# SDK. Import defensively so the bot still runs (falling back to AAD object id)
# if the symbol differs in the installed version.
try:  # pragma: no cover - import shape depends on installed SDK version
    from microsoft_agents.hosting.teams import TeamsInfo  # type: ignore
except Exception:  # noqa: BLE001
    TeamsInfo = None  # type: ignore


@dataclass
class AuthResult:
    authorized: bool
    tier: str  # "read" | "denied"
    identity: str  # best available identifier for auditing
    display_name: str | None


DENY_MESSAGE = (
    "Sorry — you're not on the allow-list for this bot. "
    "Ask an administrator to add you if you need access."
)


async def authorize(context) -> AuthResult:
    """Resolve the sender's identity and check it against the read allow-list."""
    settings = get_settings()
    frm = getattr(context.activity, "from_property", None)
    display_name = getattr(frm, "name", None) if frm else None
    aad_object_id = getattr(frm, "aad_object_id", None) if frm else None

    # Collect every identifier we can match against the allow-list.
    candidates: set[str] = set()
    if aad_object_id:
        candidates.add(aad_object_id.lower())

    email, upn = await _resolve_email_upn(context)
    for value in (email, upn):
        if value:
            candidates.add(value.lower())

    identity = email or upn or aad_object_id or "unknown"

    # No resolvable identity (e.g. anonymous Playground) — dev bypass only.
    if not candidates:
        if settings.dev_allow_anonymous:
            return AuthResult(True, "read", "anonymous-dev", display_name)
        return AuthResult(False, "denied", "unknown", display_name)

    if candidates & settings.read_allowed_users:
        return AuthResult(True, "read", identity, display_name)
    return AuthResult(False, "denied", identity, display_name)


async def _resolve_email_upn(context) -> tuple[str | None, str | None]:
    """Best-effort email/UPN lookup via the Teams roster API."""
    if TeamsInfo is None:
        return None, None
    frm = getattr(context.activity, "from_property", None)
    if not frm or not getattr(frm, "id", None):
        return None, None
    try:
        member = await TeamsInfo.get_member(context, frm.id)
    except Exception:  # not a Teams channel, or member not resolvable
        return None, None
    email = getattr(member, "email", None)
    upn = getattr(member, "user_principal_name", None)
    return email, upn
