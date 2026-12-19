"""Numbers for the ops page: cost per task, budget, errors, fallbacks. Totals only, nothing per person."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import case, func, select

from app.config import get_settings
from app.db.models import AiUsage, TaskLog
from app.ops.usage import TEMPLATE_PURPOSE, today_utc


def usd(micro: int | float) -> float:
    return round(float(micro) / 1e6, 6)


async def compute(session: Any, days: int = 7) -> dict[str, Any]:
    s = get_settings()
    today = today_utc()
    since = today - timedelta(days=days - 1)

    async def tasks_summary(day_from: Any) -> dict[str, Any]:
        q = select(func.count(), func.coalesce(func.sum(TaskLog.cost_micro), 0),
                   func.coalesce(func.sum(case((TaskLog.ai_calls > 0, 1), else_=0)), 0),
                   func.coalesce(func.sum(TaskLog.fallbacks), 0),
                   func.coalesce(func.sum(case((TaskLog.error.is_(True), 1), else_=0)), 0),
                   func.coalesce(func.avg(TaskLog.ms), 0)).where(TaskLog.day >= day_from)
        n, cost, with_ai, fallbacks, errors, avg_ms = (await session.execute(q)).one()
        n, cost, with_ai = int(n), int(cost), int(with_ai)
        # A successful task: answered without an error and not "sorry, I didn't understand".
        ok = int((await session.execute(select(func.count()).where(
            TaskLog.day >= day_from, TaskLog.error.is_(False), TaskLog.route.is_not(None),
            TaskLog.route != "fallback"))).scalar() or 0)
        return {
            "successful_tasks": ok, "success_rate": round(ok / n, 4) if n else 0.0,
            "tasks": n, "tasks_with_ai": with_ai, "rules_only_tasks": n - with_ai,
            "cost_usd": usd(cost),
            "cost_per_task_usd": usd(cost / n) if n else 0.0,
            "cost_per_ai_task_usd": usd(cost / with_ai) if with_ai else 0.0,
            "fallbacks": int(fallbacks), "errors": int(errors),
            "error_rate": round(int(errors) / n, 4) if n else 0.0,
            "avg_ms": int(avg_ms or 0),
        }

    spent = int((await session.execute(select(func.coalesce(func.sum(AiUsage.cost_micro), 0))
                                       .where(AiUsage.day == today))).scalar() or 0)
    budget = s.ai_daily_budget_usd

    by_route = (await session.execute(
        select(TaskLog.route, func.count(), func.coalesce(func.sum(TaskLog.cost_micro), 0))
        .where(TaskLog.day >= since).group_by(TaskLog.route))).all()
    by_purpose = (await session.execute(
        select(AiUsage.purpose, func.count(), func.coalesce(func.sum(AiUsage.tokens_in), 0),
               func.coalesce(func.sum(AiUsage.tokens_out), 0), func.coalesce(func.sum(AiUsage.cost_micro), 0),
               func.coalesce(func.sum(case((AiUsage.ok.is_(False), 1), else_=0)), 0))
        .where(AiUsage.day >= since).group_by(AiUsage.purpose))).all()
    by_day = (await session.execute(
        select(TaskLog.day, func.count(), func.coalesce(func.sum(TaskLog.cost_micro), 0),
               func.coalesce(func.sum(case((TaskLog.error.is_(True), 1), else_=0)), 0))
        .where(TaskLog.day >= since).group_by(TaskLog.day).order_by(TaskLog.day.desc()))).all()

    window = await tasks_summary(since)
    tmpl_n, tmpl_cost = (await session.execute(
        select(func.count(), func.coalesce(func.sum(AiUsage.cost_micro), 0))
        .where(AiUsage.day >= since, AiUsage.purpose == TEMPLATE_PURPOSE))).one()
    wa_tasks = int((await session.execute(select(func.count()).where(
        TaskLog.day >= since, TaskLog.channel == "whatsapp"))).scalar() or 0)
    loaded = fully_loaded(days, ai_usd=window["cost_usd"], template_usd=usd(int(tmpl_cost)),
                          template_sends=int(tmpl_n), successful=window["successful_tasks"],
                          tasks=window["tasks"], whatsapp_tasks=wa_tasks)

    from app.ops.pilot import compute as pilot_compute

    return {
        "pilot": await pilot_compute(session, days=max(days, 1)),
        "fully_loaded": loaded,
        "today": {**await tasks_summary(today), "budget_usd": budget, "spent_usd": usd(spent),
                  "budget_used": round(spent / (budget * 1e6), 4) if budget > 0 else 0.0,
                  "rules_only_mode": budget > 0 and spent >= budget * 1e6},
        "window": {"days": days, **window},
        "by_agent": sorted(({"agent": r or "none", "tasks": int(n), "cost_usd": usd(c),
                             "cost_per_task_usd": usd(int(c) / int(n)) if n else 0.0} for r, n, c in by_route),
                           key=lambda x: -x["tasks"]),
        "by_model_use": [{"purpose": p, "calls": int(n), "tokens_in": int(ti), "tokens_out": int(to),
                          "cost_usd": usd(c), "failed": int(f)} for p, n, ti, to, c, f in by_purpose],
        "by_day": [{"day": d.isoformat(), "tasks": int(n), "cost_usd": usd(c), "errors": int(e)}
                   for d, n, c, e in by_day],
        "prices": {"input_per_million_usd": s.llm_price_input_per_million,
                   "output_per_million_usd": s.llm_price_output_per_million, "model": s.llm_main_model},
    }


def _service_fee(replies: float, months: float) -> float:
    """WhatsApp replies cost money again from 1 Oct 2026, after a free tier per number per month."""
    s = get_settings()
    return max(0.0, replies - s.whatsapp_service_free_monthly * months) * s.whatsapp_service_usd


def fully_loaded(days: int, *, ai_usd: float, template_usd: float, template_sends: int,
                 successful: int, tasks: int, whatsapp_tasks: int = 0) -> dict[str, Any]:
    """Everything one successful task costs (Masterclass 3): every cost in the period, failed
    runs included, divided by the tasks that worked. Fixed costs are a share of the month."""
    s = get_settings()
    share = days / 30
    hosting = s.hosting_monthly_usd * share
    team = s.team_check_hours_monthly * s.team_hour_usd * share
    replies = whatsapp_tasks * s.whatsapp_replies_per_task
    service = _service_fee(replies, share)
    total = ai_usd + template_usd + service + hosting + team
    variable = ai_usd + template_usd
    rate = successful / tasks if tasks else 0.0
    var_per_task = variable / tasks if tasks else 0.0

    def at_scale(n: int) -> float:
        """Projected cost per successful task at n tasks a month, same success rate, every task on
        WhatsApp (the dearest channel, so the projection errs high)."""
        ok = n * (rate or 1.0)
        fixed = s.hosting_monthly_usd + s.team_check_hours_monthly * s.team_hour_usd
        return round((fixed + n * var_per_task + _service_fee(n * s.whatsapp_replies_per_task, 1)) / ok, 4)

    return {
        "days": days, "successful_tasks": successful, "tasks": tasks, "success_rate": round(rate, 4),
        "lines": [
            {"name": "AI (model calls, failed runs included)", "usd": round(ai_usd, 4), "basis": "measured"},
            {"name": f"WhatsApp template messages ({template_sends})", "usd": round(template_usd, 4), "basis": "measured"},
            {"name": f"WhatsApp replies beyond the free {s.whatsapp_service_free_monthly:,} a month", "usd": round(service, 4),
             "basis": "estimate"},
            {"name": "Hosting (Rafiq's share of the server)", "usd": round(hosting, 2), "basis": "estimate"},
            {"name": "Team checking time", "usd": round(team, 2), "basis": "estimate"},
        ],
        "total_usd": round(total, 2),
        "per_successful_task_usd": round(total / successful, 4) if successful else None,
        "at_1000_tasks_usd": at_scale(1000),
        "at_10000_tasks_usd": at_scale(10000),
        "assumptions": {"hosting_monthly_usd": s.hosting_monthly_usd, "team_hours_monthly": s.team_check_hours_monthly,
                        "team_hour_usd": s.team_hour_usd, "whatsapp_template_usd": s.whatsapp_template_usd,
                        "whatsapp_service_usd": s.whatsapp_service_usd, "whatsapp_replies_per_task": s.whatsapp_replies_per_task},
    }
