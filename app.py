"""aiohttp entry point — hosts the bot on POST /api/messages.

Built on the Microsoft 365 Agents SDK. ``load_configuration_from_env`` reads
the hierarchical ``CONNECTIONS__SERVICE_CONNECTION__SETTINGS__*`` keys from the
environment (.env) for single-tenant Client Secret auth.

The single 'message' activity handler delegates all logic to
``bot.handler.on_message``. Azure Bot Service POSTs Teams messages here; during
local development the Agents Playground / dev tunnel point at the same route.

NOTE: SDK package/symbol names evolve between releases. If an import fails,
re-check the current quickstart at
https://learn.microsoft.com/en-us/microsoft-365/agents-sdk/quickstart
"""

from __future__ import annotations

from os import environ

from aiohttp.web import Application, Request, Response, run_app

from microsoft_agents.activity import load_configuration_from_env
from microsoft_agents.authentication.msal import MsalConnectionManager
from microsoft_agents.hosting.aiohttp import (
    CloudAdapter,
    jwt_authorization_middleware,
    start_agent_process,
)
from microsoft_agents.hosting.core import (
    AgentApplication,
    Authorization,
    MemoryStorage,
    TurnContext,
    TurnState,
)

from bot.config import get_settings
from bot.handler import on_message

# --- SDK wiring -----------------------------------------------------------
_config = load_configuration_from_env(environ)

STORAGE = MemoryStorage()
CONNECTION_MANAGER = MsalConnectionManager(**_config)
ADAPTER = CloudAdapter(connection_manager=CONNECTION_MANAGER)
AUTHORIZATION = Authorization(STORAGE, CONNECTION_MANAGER, **_config)

AGENT_APP = AgentApplication[TurnState](
    storage=STORAGE,
    adapter=ADAPTER,
    authorization=AUTHORIZATION,
    **_config,
)


@AGENT_APP.activity("message")
async def _on_message(context: TurnContext, _state: TurnState):
    await on_message(context)


@AGENT_APP.conversation_update("membersAdded")
async def _on_members_added(context: TurnContext, _state: TurnState):
    await context.send_activity(
        "👋 Hi! Ask me about your AWS account — e.g. *which EC2 instances are running?*"
    )
    return True


# --- aiohttp server -------------------------------------------------------
async def _entry_point(req: Request) -> Response:
    return await start_agent_process(req, req.app["agent_app"], req.app["adapter"])


def create_app() -> Application:
    app = Application(middlewares=[jwt_authorization_middleware])
    app.router.add_post("/api/messages", _entry_point)
    app.router.add_get("/api/messages", lambda _req: Response(status=200))
    app["agent_app"] = AGENT_APP
    app["adapter"] = AGENT_APP.adapter
    # jwt_authorization_middleware reads the auth config from here on every
    # request; without it the middleware raises KeyError('agent_configuration').
    app["agent_configuration"] = CONNECTION_MANAGER.get_default_connection_configuration()
    return app


if __name__ == "__main__":
    _settings = get_settings()
    run_app(create_app(), host=_settings.host, port=_settings.port)
