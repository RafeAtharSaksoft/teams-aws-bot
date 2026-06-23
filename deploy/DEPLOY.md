# Deploy runbook — EC2 + Caddy (Phase 1)

Takes the working bot from your laptop to a public HTTPS endpoint on AWS and
into Teams. Assumes the code, `Dockerfile`, `docker-compose.yml`, and
`caddy/Caddyfile` from this repo.

> Do **Stage B (local validation)** from the plan first — get `python app.py`
> round-tripping via the Agents Playground and a dev tunnel before spending on
> infra. This runbook is Stages D–E.

---

## 0. Prerequisites
- The bot works locally (Playground + dev-tunnel "Test in Web Chat").
- You have the Entra **Client ID**, and the deployed bot's **public domain**
  (a domain you own, or `<elastic-ip>.sslip.io`).

## 1. Launch the instance
- AMI: Amazon Linux 2023 or Ubuntu 22.04. Type: `t3.micro` (free-tier) or
  `t4g.small` (ARM — use the `arm64` base image; our Dockerfile is multi-arch via
  the official `python` image).
- **Allocate an Elastic IP** and associate it — gives a stable endpoint across
  reboots.

## 2. Security group (inbound)
| Port | Source | Why |
|---|---|---|
| 443 | 0.0.0.0/0 | HTTPS from Azure Bot Service (no fixed Azure IP range; the JWT middleware is the real auth gate) |
| 80  | 0.0.0.0/0 | Let's Encrypt ACME HTTP-01 challenge |
| 22  | your IP/32 | SSH |

## 3. Install Docker
```bash
# Amazon Linux 2023
sudo dnf -y install docker
sudo systemctl enable --now docker
sudo usermod -aG docker ec2-user        # re-login after this
# docker compose plugin
sudo dnf -y install docker-compose-plugin || true
```

## 4. DNS for HTTPS  (Let's Encrypt will NOT issue for a bare IP)
- **Own a domain:** add an `A` record `bot.example.com → <elastic-ip>`.
- **No domain (free):** use `<elastic-ip>.sslip.io` — it resolves to the IP and
  Caddy obtains a real cert for it. Example: `13-52-7-9.sslip.io`.

## 5. Ship the code + secrets
```bash
git clone <your-repo> teams-aws-bot && cd teams-aws-bot
cp .env.example .env
# Edit .env on the box — set REAL values:
#   CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID / CLIENTSECRET / TENANTID
#   ANTHROPIC_API_KEY, LLM_MODEL
#   AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION
#   READ_ALLOWED_USERS=alice@corp.com,bob@corp.com   <- real emails
#   DEV_ALLOW_ANONYMOUS=false                          <- IMPORTANT in prod
# Remove/blank CONNECTIONS__...__ANONYMOUS_ALLOWED (no anonymous in prod).
```
`.env` is gitignored — it is created on the instance, never committed.

## 6. Bring it up
```bash
export SITE_ADDRESS=bot.example.com      # or <ip>.sslip.io ; used by Caddyfile
docker compose up -d --build
docker compose logs -f caddy             # watch the cert get issued
curl -I https://$SITE_ADDRESS/api/messages   # expect HTTP 200 (GET health route)
```

## 7. Point Azure Bot at it
- Azure Portal → your Bot resource → **Configuration** → Messaging endpoint:
  `https://<SITE_ADDRESS>/api/messages`  → Apply.
- **Verify:** Bot resource → **Test in Web Chat** sends a message and gets an AWS
  answer from the deployed box.
  - Note: in Web Chat the email allow-list isn't exercised (not a Teams channel).
    If you set `DEV_ALLOW_ANONYMOUS=false`, Web Chat users may be denied — that's
    expected; real allow-listing is verified in Teams (next).

## 8. Connect to Teams
1. Bot resource → **Channels** → add **Microsoft Teams**.
2. Edit `teams/manifest.json`: replace `REPLACE_WITH_ENTRA_CLIENT_ID` (two places:
   `id` and `bots[0].botId`) and `REPLACE_WITH_BOT_DOMAIN` (`validDomains` +
   developer URLs) with your Client ID and `SITE_ADDRESS`.
3. Zip the manifest + icons (the three files at the zip root, not a folder):
   ```bash
   cd teams && zip ../manifest.zip manifest.json color.png outline.png && cd ..
   ```
4. Upload to Teams: **Apps → Manage your apps → Upload an app → Upload a custom
   app**, or submit via the Teams Admin Center / Developer Portal per org policy.
   (Custom-app upload is often gated — line up your Teams admin early.)

## 9. Final verification
- Message the bot in Teams: *"which EC2 instances are running?"* → real data.
- A user **not** in `READ_ALLOWED_USERS` is politely refused.
- `docker compose logs bot` shows one structured audit JSON line per request
  (CloudWatch later; stdout for now).

---

## Operate
```bash
docker compose pull && docker compose up -d --build   # deploy new code
docker compose restart bot                            # after editing .env
docker compose logs -f bot                            # tail audit logs
```

## Deferred (before any write phase)
- Move `.env` secrets → **SSM Parameter Store / Secrets Manager**.
- Move IAM **user keys → IAM role** on the instance (drop long-lived keys).
- Ship `docker logs` → **CloudWatch Logs** (awslogs driver or CloudWatch agent).
