"""Build the staging .env from the live one, with NEW secrets. Prints no secrets.

    python3 ~/rafiq-staging/scripts/make_staging_env.py ~/rafiq/.env ~/rafiq-staging/.env

Keeps from live: the AI key and model settings, the shared proxy network,
COMPOSE_FILE, database user/name, privacy text, prices.
Replaces: every password, key and token (staging never shares secrets with live),
the address, the container alias, and turns WhatsApp and Telegram off
(one WhatsApp number can only point at one server; staging is tested through /demo).
Plain Python, no extra packages, so it runs on the server itself.
"""

from __future__ import annotations

import base64
import os
import secrets
import sys
from pathlib import Path

DOMAIN = "staging.rafiq.afrivance.ai"

# Copied as-blank: live-only credentials staging must never hold.
BLANK = ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_BUSINESS_ACCOUNT_ID",
         "TELEGRAM_BOT_TOKEN", "OPS_ALERT_TELEGRAM_CHAT_ID", "ADMIN_TELEGRAM_CHAT_ID")


def parse(text: str) -> list[tuple[str | None, str]]:
    out: list[tuple[str | None, str]] = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            out.append((s.split("=", 1)[0].strip(), line))
        else:
            out.append((None, line))
    return out


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    live, target = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser()
    if live.resolve() == target.resolve():
        print("The staging .env must be a different file from the live one.")
        return 2
    if target.exists() and "--force" not in sys.argv:
        print(f"{target} already exists. Not overwriting it.")
        return 2
    rows = parse(live.read_text())
    values = {k: line.split("=", 1)[1].strip() for k, line in rows if k}
    pg_user = values.get("POSTGRES_USER", "rafiq")
    pg_db = values.get("POSTGRES_DB", "rafiq")
    pg_pw, rd_pw = secrets.token_urlsafe(24), secrets.token_urlsafe(24)

    new = {
        "COMPOSE_PROJECT_NAME": "rafiq-staging",
        "WEB_ALIAS": "rafiq-staging-web",
        "DOMAIN": DOMAIN,
        "PUBLIC_BASE_URL": f"https://{DOMAIN}",
        "WHATSAPP_ENABLED": "false",
        "TELEGRAM_ENABLED": "false",
        "FIELD_ENCRYPTION_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
        "ID_HASH_PEPPER": secrets.token_urlsafe(48),
        "WHATSAPP_VERIFY_TOKEN": secrets.token_urlsafe(24),
        "TELEGRAM_WEBHOOK_SECRET": secrets.token_urlsafe(32),
        "POSTGRES_PASSWORD": pg_pw,
        "DATABASE_URL": f"postgresql+asyncpg://{pg_user}:{pg_pw}@postgres:5432/{pg_db}",
        "REDIS_PASSWORD": rd_pw,
        "REDIS_URL": f"redis://:{rd_pw}@redis:6379/0",
        "DEMO_ENABLED": "true",
        "DEMO_ACCESS_CODE": secrets.token_urlsafe(12),
        "OPS_PASSWORD": secrets.token_urlsafe(16),
        "AI_DAILY_BUDGET_USD": "1",
        **{k: "" for k in BLANK},
    }
    lines, done = [], set()
    for key, line in rows:
        if key in new:
            lines.append(f"{key}={new[key]}")
            done.add(key)
        else:
            lines.append(line)
    lines += ["", "# --- added for staging ---"] + [f"{k}={v}" for k, v in new.items() if k not in done]
    target.write_text("\n".join(lines) + "\n")
    target.chmod(0o600)
    print(f"Wrote {target} (permissions 600) with new passwords and keys. No secrets printed.")
    print("WhatsApp and Telegram are off on staging; test it at https://" + DOMAIN + "/demo")
    print(f"See the staging demo password on the server only:  grep '^DEMO_ACCESS_CODE=' {target}")
    if "SHARED_PROXY_NETWORK" not in values:
        print("Note: SHARED_PROXY_NETWORK was not in the live .env; check the staging one has the right network.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
