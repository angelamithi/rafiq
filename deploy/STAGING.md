# Staging: a test copy of Rafiq next to the live one

Two copies run on the same VPS, fully separate:

| | Live (judges and users) | Staging (you test changes here) |
|---|---|---|
| Folder | `~/rafiq` | `~/rafiq-staging` |
| Address | https://rafiq.afrivance.ai | https://staging.rafiq.afrivance.ai |
| Containers, database, Redis | `rafiq-*` | `rafiq-staging-*` (own volumes, own data) |
| Name on the shared proxy network | `rafiq-web` | `rafiq-staging-web` |
| WhatsApp | on | **off** (one number can only point at one webhook) |
| Telegram | live bot | a separate **test bot** from @BotFather |
| AI budget | `AI_DAILY_BUDGET_USD=5` | `AI_DAILY_BUDGET_USD=1` |

The rule: change staging first, test it, then update live with the same code.
Nothing here touches `shared_caddy`'s other sites or the other Afrivance containers.

## One-time setup

1. **DNS:** add an A record `staging.rafiq.afrivance.ai` → the VPS IP (same as `rafiq.afrivance.ai`).
2. **Code:** a second copy of the repo.
   ```bash
   git clone <your repo url> ~/rafiq-staging      # or unzip the same zip into ~/rafiq-staging
   cd ~/rafiq-staging
   cp .env.example .env && chmod 600 .env
   docker compose -p rafiq-staging build
   docker compose -p rafiq-staging run --rm --no-deps web python scripts/generate_secrets.py   # new keys: never reuse live ones
   nano .env
   ```
3. **Staging `.env`:** fill it like the live one, with these differences:
   ```ini
   COMPOSE_PROJECT_NAME=rafiq-staging
   COMPOSE_FILE=docker-compose.yml:docker-compose.shared-proxy.yml
   SHARED_PROXY_NETWORK=<same network name as live>
   WEB_ALIAS=rafiq-staging-web
   DOMAIN=staging.rafiq.afrivance.ai
   PUBLIC_BASE_URL=https://staging.rafiq.afrivance.ai
   WHATSAPP_ENABLED=false
   TELEGRAM_BOT_TOKEN=<test bot token>
   TELEGRAM_WEBHOOK_SECRET=<new random value>
   FIELD_ENCRYPTION_KEY=<new>          # from generate_secrets.py
   ID_HASH_PEPPER=<new>
   POSTGRES_PASSWORD=<new>
   REDIS_PASSWORD=<new>
   DEMO_ENABLED=true
   DEMO_ACCESS_CODE=<different from live>
   OPS_PASSWORD=<different from live>
   AI_DAILY_BUDGET_USD=1
   ```
   Same `GOOGLE_API_KEY` is fine (the budget caps it). Never paste `.env` into a chat or commit it.
4. **Start it:**
   ```bash
   cd ~/rafiq-staging && docker compose up -d --build
   docker compose ps          # rafiq-staging-web-1, -worker-1, -postgres-1, -redis-1
   ```
5. **Proxy:** add the staging block to the shared Caddyfile (backup first, edit in place, validate, reload):
   ```bash
   cp ~/proxy/Caddyfile ~/proxy/Caddyfile.backup-$(date +%F-%H%M)
   python3 ~/rafiq-staging/scripts/update_shared_caddy.py ~/proxy/Caddyfile --with-staging
   docker exec shared_caddy caddy validate --config /etc/caddy/Caddyfile
   docker exec shared_caddy caddy reload --config /etc/caddy/Caddyfile
   ```
   If validate fails: `cp ~/proxy/Caddyfile.backup-<time> ~/proxy/Caddyfile` (cp keeps the same file) and don't reload.
6. **Test bot webhook:** `docker compose exec worker python scripts/set_telegram_webhook.py` (the worker: web has no internet access)
7. Check: https://staging.rafiq.afrivance.ai/health → `{"status":"ok"}`, then chat to the test bot or open `/demo`.

## Every change after that

```bash
# 1. staging
cd ~/rafiq-staging && git pull && docker compose up -d --build
#    test: test bot, /demo, /ops (errors = 0?)
# 2. live, same code
cd ~/rafiq && git pull && docker compose up -d --build
```
If live breaks: `cd ~/rafiq && git checkout <previous commit> && docker compose up -d --build`.

During judging (4 Dec 2026 – 4 Jan 2027), only update live when staging has run clean for a day.
