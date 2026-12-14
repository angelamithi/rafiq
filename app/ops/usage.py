"""AI usage, cost and the daily budget.

Every Gemini call goes through a LangChain callback (attached in app/agent/llm.py):
- before the call: if today's spend has reached AI_DAILY_BUDGET_USD the call is
  refused with BudgetExceeded. Every call site already catches model errors and
  falls back to rules, so the worker still gets an answer ("rules-only mode").
- after the call: tokens are priced and saved to ai_usage.

Each incoming message is one task. process_message wraps it in a TaskMeter so
the calls, cost, fallbacks, time and outcome of that task are saved to task_log.

Privacy: rows hold no user id, phone, name or message text. task_ref is random
per message, so a row cannot be linked back to a person.
"""

from __future__ import annotations

import logging
import secrets
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler

from app.config import get_settings

log = logging.getLogger(__name__)


class BudgetExceeded(RuntimeError):
    """Today's AI budget is used up; the caller falls back to rules."""


@dataclass
class TaskMeter:
    channel: str
    ref: str = field(default_factory=lambda: secrets.token_hex(8))
    started: float = field(default_factory=time.perf_counter)
    calls: int = 0
    cost_micro: int = 0
    fallbacks: int = 0
    ai_failed: bool = False
    budget_hit: bool = False
    error: bool = False
    route: str | None = None


_task: ContextVar[TaskMeter | None] = ContextVar("rafiq_task", default=None)


def current_task() -> TaskMeter | None:
    return _task.get()


def start_task(channel: str) -> tuple[TaskMeter, Any]:
    meter = TaskMeter(channel=channel)
    return meter, _task.set(meter)


def end_task(token: Any) -> None:
    _task.reset(token)


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def price_micro(tokens_in: int, tokens_out: int) -> int:
    s = get_settings()
    usd = tokens_in * s.llm_price_input_per_million / 1e6 + tokens_out * s.llm_price_output_per_million / 1e6
    return int(round(usd * 1e6))


# ---------------------------------------------------------------- budget (cached spend)

_CACHE_SECONDS = 30.0
_spend: dict[str, Any] = {"day": None, "micro": 0, "at": 0.0}


async def spent_today_micro(*, fresh: bool = False) -> int:
    day = today_utc()
    if not fresh and _spend["day"] == day and time.monotonic() - _spend["at"] < _CACHE_SECONDS:
        return int(_spend["micro"])
    from sqlalchemy import func, select

    from app.db.models import AiUsage
    from app.db.session import sessionmaker

    async with sessionmaker()() as s:
        total = (await s.execute(select(func.coalesce(func.sum(AiUsage.cost_micro), 0))
                                 .where(AiUsage.day == day))).scalar()
    _spend.update(day=day, micro=int(total or 0), at=time.monotonic())
    return int(_spend["micro"])


async def over_budget() -> bool:
    budget = get_settings().ai_daily_budget_usd
    if budget <= 0:
        return False
    try:
        return await spent_today_micro() >= int(budget * 1e6)
    except Exception:  # can't read spend: don't block the worker
        log.warning("Could not read today's AI spend")
        return False


def reset_cache() -> None:
    _spend.update(day=None, micro=0, at=0.0)


# ---------------------------------------------------------------- recording

def _tokens(response: Any) -> tuple[int, int]:
    try:
        msg = response.generations[0][0].message
        um = getattr(msg, "usage_metadata", None) or {}
        if um:
            return int(um.get("input_tokens") or 0), int(um.get("output_tokens") or 0)
    except (AttributeError, IndexError, TypeError):
        pass
    usage = (getattr(response, "llm_output", None) or {}).get("token_usage") or {}
    return int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)


async def _save(purpose: str, model: str, tin: int, tout: int, cost: int, ok: bool, ref: str | None) -> None:
    from app.db.models import AiUsage
    from app.db.session import sessionmaker

    async with sessionmaker()() as s:
        s.add(AiUsage(day=today_utc(), purpose=purpose[:24], model=model[:64], tokens_in=tin, tokens_out=tout,
                      cost_micro=cost, ok=ok, task_ref=ref))
        await s.commit()
    if _spend["day"] == today_utc():
        _spend["micro"] = int(_spend["micro"]) + cost


async def record_call(purpose: str, model: str, tokens_in: int, tokens_out: int, *, ok: bool = True) -> int:
    cost = price_micro(tokens_in, tokens_out)
    meter = current_task()
    if meter:
        meter.calls += 1
        meter.cost_micro += cost
        if not ok:
            meter.fallbacks += 1
            meter.ai_failed = True
    try:
        await _save(purpose, model, tokens_in, tokens_out, cost, ok, meter.ref if meter else None)
    except Exception:
        log.warning("Could not save AI usage")
    return cost


class UsageRecorder(AsyncCallbackHandler):
    """Counts and prices every call of one model; refuses calls over the daily budget."""

    raise_error = True   # lets BudgetExceeded stop the call (other errors here are caught)

    def __init__(self, purpose: str, model: str) -> None:
        self.purpose, self.model = purpose, model

    async def _check(self) -> None:
        if await over_budget():
            meter = current_task()
            if meter:
                meter.fallbacks += 1
                meter.budget_hit = True
            raise BudgetExceeded("AI daily budget reached")

    async def on_chat_model_start(self, serialized: Any, messages: Any, **kwargs: Any) -> None:
        await self._check()

    async def on_llm_start(self, serialized: Any, prompts: Any, **kwargs: Any) -> None:
        await self._check()

    async def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        try:
            tin, tout = _tokens(response)
            await record_call(self.purpose, self.model, tin, tout)
        except Exception:
            log.warning("Could not record AI usage")

    async def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        if isinstance(error, BudgetExceeded):
            return
        try:
            await record_call(self.purpose, self.model, 0, 0, ok=False)
        except Exception:
            log.warning("Could not record AI failure")


# ---------------------------------------------------------------- tasks

async def save_task(meter: TaskMeter) -> None:
    from app.db.models import TaskLog
    from app.db.session import sessionmaker

    if not (meter.route or meter.calls or meter.error):
        return   # duplicates, rate limits and blocked input are not tasks
    if meter.channel == "loadtest":
        return   # synthetic load-test users never count as real usage
    ms = int((time.perf_counter() - meter.started) * 1000)
    try:
        async with sessionmaker()() as s:
            s.add(TaskLog(day=today_utc(), task_ref=meter.ref, channel=meter.channel[:16],
                          route=(meter.route or None) and meter.route[:32], ai_calls=meter.calls,
                          cost_micro=meter.cost_micro, fallbacks=meter.fallbacks, ms=ms, error=meter.error))
            await s.commit()
    except Exception:
        log.warning("Could not save task log")


TEMPLATE_PURPOSE = "wa_template"


async def record_template() -> None:
    """A delivered WhatsApp template message: a channel fee, logged beside AI calls so the
    fully loaded cost per task includes it. Never breaks the send if logging fails."""
    try:
        await _save(TEMPLATE_PURPOSE, "whatsapp", 0, 0, int(round(get_settings().whatsapp_template_usd * 1e6)), True, None)
    except Exception:  # noqa: BLE001
        log.warning("Could not record a WhatsApp template fee")
