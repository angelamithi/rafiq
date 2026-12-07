# Staging: a test copy of Rafiq next to the live one

Two copies run on the same VPS, fully separate:

| | Live (judges and users) | Staging (you test changes here) |
|---|---|---|
| Folder | `~/rafiq` | `~/rafiq-staging` |
| Address | https://rafiq.afrivance.ai | https://staging.rafiq.afrivance.ai |
| Containers, database, Redis | `rafiq-*` | `rafiq-staging-*` (own volumes, own data) |
| Name on the shared proxy network | `rafiq-web` | `rafiq-staging-web` |
| WhatsApp | on | **off** (one number can only point at one webhook) |
| Telegram | live bot | **off** (test through `/demo`; add a test bot from @BotFather later if wanted) |
| AI budget | `AI_DAILY_BUDGET_USD=5` | `AI_DAILY_BUDGET_USD=1` |

The rule: change staging first, test it, then update live with the same code.
Nothing here touches `shared_caddy`'s other sites or the other Afrivance containers.

## One-time setup

1. **DNS:** add an A record `staging.rafiq.afrivance.ai` → the VPS IP (same as `rafiq.afrivance.ai`).
2. **Code:** a second copy from the same zip.
   ```bash
   mkdir -p ~/rafiq-staging
   cd ~ && rm -rf rz && unzip -q rafiq-latest.zip -d rz && cp -a rz/rafiq/. rafiq-staging/ && rm -rf rz
   ```
3. **Staging `.env`:** built from the live one with NEW passwords and keys, WhatsApp and Telegram off. Prints no secrets.
   ```bash
   python3 ~/rafiq-staging/scripts/make_staging_env.py ~/rafiq/.env ~/rafiq-staging/.env
   ```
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
6. Check: https://staging.rafiq.afrivance.ai/health → `{"status":"ok"}`, then open `/demo`
   (password: `grep '^DEMO_ACCESS_CODE=' ~/rafiq-staging/.env`, on the server only).

## Load test on staging

```bash
cd ~/rafiq-staging
docker compose exec web python scripts/load_test.py --users 50 --workers 1
docker compose up -d --scale worker=3            # then compare
docker compose exec web python scripts/load_test.py --users 100 --workers 3
docker compose up -d --scale worker=1            # back to normal
```
Staging shares the VPS with live, so run it at a quiet time. The result shows on the staging Impact tab;
to show it on the live Impact tab, run the 50-user test once in `~/rafiq` too (synthetic users are deleted
afterwards and never count in the cost figures).

## Every change after that

```bash
# 1. staging (keeps its own .env)
cd ~ && rm -rf rz && unzip -q rafiq-latest.zip -d rz && cp -a rz/rafiq/. rafiq-staging/ && rm -rf rz
cd ~/rafiq-staging && docker compose up -d --build
#    test: /demo, /ops (errors = 0?)
# 2. live, same zip
cd ~ && rm -rf rz && unzip -q rafiq-latest.zip -d rz && cp -a rz/rafiq/. rafiq/ && rm -rf rz
cd ~/rafiq && docker compose up -d --build
```
Keep the previous zip (e.g. `rafiq-previous.zip`) so you can roll live back the same way if something breaks.

During judging (4 Dec 2026 – 4 Jan 2027), only update live when staging has run clean for a day.
