"""Pilot success metric (Workshop 3): one number, decided before the pilot, counted the
same way every time.

SUCCESS METRIC: the share of workers who reach a *result* - a calculated figure (wage
check, overtime, end-of-service pay, salary gap), a document check (contract or job
offer), a ready-to-send draft (employer letter or MOHRE complaint), an evidence pack, or
a safety answer - plus how long it took a new worker from her first message to her first
result.

How it is counted: from the audit log, which stores event names and an internal user id
only (never message text). Only workers who still exist are counted, so deleted test users
(load test, simulated users) and anyone who deleted their data drop out. What is left
out: messages that only browsed menus or asked general questions.
"""
from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select

from app.db.models import AuditLog, User

# Event names agents already record when a worker gets a real result.
OUTCOMES: dict[str, str] = {
    "wage_check": "Wage check result",
    "salary_gap_found": "Salary shortfall found",
    "overtime_estimate": "Overtime calculated",
    "gratuity_estimate": "End-of-service pay calculated",
    "payslip_read": "Payslip read",
    "contract_checked": "Contract checked",
    "contract_gap": "Offer vs contract gap found",
    "offer_checked": "Job offer checked",
    "draft_ready": "Letter or complaint drafted",
    "task_pack_built": "Evidence pack built",
    "case_opened": "Case opened",
    "protection_single": "Safety answer given",
    "protection_warning": "Safety answer given",
}


async def compute(session: Any, days: int = 30) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    active = int((await session.execute(select(func.count()).select_from(User)
                                         .where(User.last_seen_at >= since,
                                                User.consent_status == "granted"))).scalar() or 0)
    rows = (await session.execute(
        select(AuditLog.user_ref, AuditLog.event, AuditLog.created_at, User.created_at)
        .join(User, User.id == AuditLog.user_ref)
        .where(AuditLog.created_at >= since, AuditLog.event.in_(list(OUTCOMES)))
        .order_by(AuditLog.created_at))).all()

    by_kind: dict[str, int] = {}
    first: dict[str, tuple[datetime, datetime]] = {}
    for uid, event, at, joined in rows:
        label = OUTCOMES[event]
        by_kind[label] = by_kind.get(label, 0) + 1
        first.setdefault(uid, (at, joined))

    minutes = []
    for at, joined in first.values():
        if joined and joined.replace(tzinfo=joined.tzinfo or timezone.utc) >= since:   # new workers only
            j = joined if joined.tzinfo else joined.replace(tzinfo=timezone.utc)
            a = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
            minutes.append(max(0.0, (a - j).total_seconds() / 60))
    reached = len(first)
    return {
        "days": days,
        "metric": "Workers who reached a result (a figure, a document check, a draft, an evidence pack or a safety answer)",
        "active_workers": active,
        "workers_with_result": reached,
        "share": round(reached / active, 4) if active else None,
        "results": len(rows),
        "by_kind": dict(sorted(by_kind.items(), key=lambda kv: -kv[1])),
        "new_workers_timed": len(minutes),
        "median_minutes_to_first_result": round(statistics.median(minutes), 1) if minutes else None,
    }
