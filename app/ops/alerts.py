"""Ops alerts: tell the team when something goes wrong, at most once an hour per kind.

Sent to OPS_ALERT_TELEGRAM_CHAT_ID, or else ADMIN_TELEGRAM_CHAT_ID (the team's chat), when set;
always written to the log. Alerts carry counts only, never user data.
"""

from __future__ import annotations

import logging
from typing import Any

from app.config import get_settings
from app.ops.usage import TaskMeter, today_utc

log = logging.getLogger(__name__)

HOUR = 3600


async def _count_today(column: str) -> int:
    from sqlalchemy import func, select

    from app.db.models import AiUsage, TaskLog
    from app.db.session import sessionmaker

    async with sessionmaker()() as s:
        if column == "errors":
            q = select(func.count()).select_from(TaskLog).where(TaskLog.day == today_utc(), TaskLog.error.is_(True))
        else:
            q = select(func.count()).select_from(AiUsage).where(AiUsage.day == today_utc(), AiUsage.ok.is_(False))
        return int((await s.execute(q)).scalar() or 0)


async def send_alert(kv: Any, kind: str, text: str, *, every: int = HOUR) -> bool:
    """Send once per `every` seconds per kind. Returns True if sent (or logged)."""
    if not await kv.set(f"ops:alert:{kind}", "1", ex=every, nx=True):
        return False
    log.warning("OPS ALERT [%s] %s", kind, text)
    chat = get_settings().ops_alert_telegram_chat_id or get_settings().admin_telegram_chat_id
    if chat and get_settings().telegram_bot_token:
        try:
            from app.channels.base import Outgoing
            from app.channels.telegram import TelegramClient

            await TelegramClient().send(chat, Outgoing(text=f"⚠️ Rafiq ops: {text}"))
        except Exception:
            log.warning("Could not send the ops alert to Telegram")
    return True


async def after_task(meter: TaskMeter, kv: Any) -> None:
    try:
        s = get_settings()
        if meter.error:
            n = await _count_today("errors")
            await send_alert(kv, "error", f"a message failed (agent: {meter.route or 'unknown'}). "
                                          f"Errors today: {n}. Details on /ops and in the logs.")
        if meter.budget_hit:
            await send_alert(kv, "budget", f"the AI daily budget (${s.ai_daily_budget_usd:.2f}) is used up. "
                                           "Rafiq is answering with rules only until midnight UTC.", every=6 * HOUR)
        if meter.ai_failed:
            n = await _count_today("ai_failures")
            if n >= s.ai_failure_alert_threshold:
                await send_alert(kv, "ai_failures", f"{n} AI calls failed today; Rafiq fell back to rules. "
                                                    "Check the Gemini key, quota and status.")
    except Exception:
        log.warning("Ops alert check failed")
