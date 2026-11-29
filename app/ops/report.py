"""Numbers for the ops page: cost per task, budget, errors, fallbacks. Totals only, nothing per person."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import case, func, select

from app.config import get_settings
from app.db.models import AiUsage, TaskLog
from app.ops.usage import today_utc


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
        return {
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

    return {
        "today": {**await tasks_summary(today), "budget_usd": budget, "spent_usd": usd(spent),
                  "budget_used": round(spent / (budget * 1e6), 4) if budget > 0 else 0.0,
                  "rules_only_mode": budget > 0 and spent >= budget * 1e6},
        "window": {"days": days, **await tasks_summary(since)},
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
