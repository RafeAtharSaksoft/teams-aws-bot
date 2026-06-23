# CLAUDE.md

Guidance for AI assistants (and humans) working in this repo.

## ⚠️ Do NOT read or print sensitive files

- **Never read, open, cat, or print `.env`** (or any `.env.*` except `.env.example`).
  It holds live secrets: AWS access keys, the Anthropic API key, and the Azure
  client secret. If you need to know which keys exist, read **`.env.example`**
  instead — it documents every variable with no real values.
- **Never echo secret values** into chat, logs, commits, or generated files. If a
  task seems to require a secret, ask the user to supply or confirm it rather than
  reading it from `.env`.
- Do not add real credentials to any tracked file. `.env` is gitignored and must
  stay that way.
- Treat `AWS_*`, `ANTHROPIC_API_KEY`, and `CONNECTIONS__...__CLIENTSECRET` as
  secret anywhere they appear.

## What this is

An internal Microsoft Teams bot that answers natural-language questions about an
AWS account ("which EC2 instances are running?", "last month's cost by service").
**Phase 1 is read-only.** Routing is Teams → Azure Bot Service → this Python
aiohttp app (Microsoft 365 Agents SDK).

## The one rule the whole design enforces

> **The LLM only *decides* which operation to run. Our code *executes* it. The LLM
> never holds AWS credentials and never calls AWS.**

Consequences to preserve when editing:
- The LLM is reached **only** through `bot/llm.py`. AWS is reached **only** through
  `bot/aws_tools.py`. Don't call boto3 or LiteLLM from anywhere else.
- The orchestrator may only execute tools present in `aws_tools.TOOL_IMPLS`. An
  unknown/hallucinated tool name must be refused, never guessed or dynamically
  dispatched.
- Authorization (`bot/authz.py`) runs **before** any LLM or AWS call, so a denied
  user costs zero spend (including the ~$0.01/call Cost Explorer charge).
- Keep this read-only: do not add boto3 write/create/delete calls or `*` IAM
  actions. Write operations are a deliberately deferred phase (confirmation +
  admin tier).

## Request flow

```
Teams → Azure Bot Service → app.py (POST /api/messages)
  → bot/handler.py     extract text + identity, then:
  → bot/authz.py       allow-list check (email/UPN via TeamsInfo, AAD-id fallback)
  → bot/orchestrator.py  loop: llm.ask → LLM picks tool → WE run it → feed back
       ├─ bot/llm.py       LiteLLM wrapper (only LLM-aware module)
       ├─ bot/tools_schema.py  JSON-schema tool defs handed to the LLM
       └─ bot/aws_tools.py     boto3 read impls + TOOL_IMPLS registry
  → bot/formatter.py   shrink/truncate output for Teams limits
  → reply
  → bot/audit.py       one structured JSON record per request
```

## Files

| Path | Role |
|---|---|
| `app.py` | aiohttp + Agents SDK wiring; serves `/api/messages` |
| `harness.py` | run the orchestrator WITHOUT Teams/SDK (fastest local test) |
| `bot/config.py` | loads `.env` once → typed `Settings` singleton (`get_settings()`) |
| `bot/handler.py` | per-message wiring (authz → orchestrate → reply → audit) |
| `bot/authz.py` | read-tier allow-list; identity resolution |
| `bot/llm.py` | LiteLLM abstraction — the only provider-aware file |
| `bot/tools_schema.py` | the 7 read tools as function definitions |
| `bot/aws_tools.py` | boto3 read implementations + `TOOL_IMPLS` |
| `bot/orchestrator.py` | "LLM decides, our code executes" loop |
| `bot/formatter.py` | AWS output → Teams-readable text |
| `bot/audit.py` | structured per-request logging |
| `Dockerfile`, `docker-compose.yml`, `caddy/Caddyfile` | deploy (EC2 + Caddy) |
| `teams/manifest.json`, `teams/*.png` | Teams app package |
| `deploy/DEPLOY.md` | EC2 deploy + Teams sideload runbook |

## Conventions

- All config goes through `bot/config.py` / `get_settings()`. Don't read
  `os.environ` directly elsewhere (the SDK's own `CONNECTIONS__...` keys are the
  one exception, consumed in `app.py`).
- Tool functions return plain JSON-serializable dicts (fed back to the LLM *and*
  rendered by the formatter).
- Adding a read tool = three coordinated edits: a def in `tools_schema.py`, an
  impl in `aws_tools.py`, an entry in `TOOL_IMPLS` (and the matching IAM action).
- Honor AWS data-source quirks: S3 sizes come from daily CloudWatch metrics (not
  live); Cost Explorer lags ~a day and is metered per request — exactly one call
  per cost tool, never a loop.
- The Microsoft Agents SDK surface drifts between releases. If an import or app
  wiring fails, verify against the installed package under
  `venv/Lib/site-packages/microsoft_agents/` and the current quickstart before
  assuming the code is wrong.

## Running locally

Two levels (see `README.md` for full detail):

1. **Harness (no Teams, no SDK)** — needs only Anthropic + AWS keys in `.env`:
   ```
   python harness.py "which EC2 instances are running?"
   ```
2. **Full bot via the Agents Playground** — needs `ANONYMOUS_ALLOWED=true` and
   `DEV_ALLOW_ANONYMOUS=true` in `.env`:
   ```
   python app.py                 # terminal 1, listens on :3978
   teamsapptester                # terminal 2 (npm i -g @microsoft/teams-app-test-tool)
   ```
   The Playground mocks a Teams member (`alexw@example.com`), so the email
   allow-list is exercised — add that address to `READ_ALLOWED_USERS` to test the
   AWS path.

Quick sanity check after edits: `python -m py_compile app.py harness.py bot/*.py`.

## Before deploying (don't skip)

- Set `DEV_ALLOW_ANONYMOUS=false` and remove `ANONYMOUS_ALLOWED` on the deployed
  box; put only real teammate emails in `READ_ALLOWED_USERS`.
- Deferred migrations (land before any write phase): `.env` → SSM/Secrets Manager;
  IAM user keys → IAM role/OIDC.
