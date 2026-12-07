"""Load test: many people using Rafiq at the same time.

Simulates N synthetic users who each sign up and then use one feature (wage
check, overtime, offer check, ...), all at once. Messages go through the REAL
path: the queue, the workers, the database and Redis, exactly like WhatsApp
messages, but replies are collected instead of sent anywhere.

Run it on the server, inside the web container (best on staging first):

    docker compose exec web python scripts/load_test.py --users 50
    docker compose exec web python scripts/load_test.py --users 100 --ramp 20

    # more workers, then test again:
    docker compose up -d --scale worker=3
    docker compose exec web python scripts/load_test.py --users 100 --workers 3

Safe by design:
- Synthetic users only ("loadtest-..."), deleted at the end.
- Scripted messages the rules understand, so it makes (almost) no AI calls; any
  AI calls it does make are counted and shown.
- Kept out of the cost and usage figures on /ops and the Impact tab.
- Each user stays under the 20-messages-a-minute limit.

Prints reply times (median, 95th percentile, slowest), errors and messages per
second, and saves the result so the Impact tab can show it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESULT_KEY = "ops:loadtest:last"

ONBOARDING: list[tuple[str, str]] = [
    ("say", "hi"), ("tap", "consent:yes"), ("say", "Amina"), ("tap", "sector:hospitality"),
    ("tap", "country:Kenya"), ("tap", "salary:skip"), ("tap", "summary:ok"),
]

# What each synthetic user does after signing up (picked in turn).
SCENARIOS: dict[str, list[tuple[str, str]]] = {
    "wage check": [("say", "My employer was supposed to pay me AED 1,800, but I only received AED 1,000. What can I do?"),
                   ("tap", "pay:wc_ded:no"), ("tap", "pay:wc_draft")],
    "overtime": [("say", "overtime calculator"), ("say", "1500"), ("say", "2 hours a day for 10 days"),
                 ("tap", "pay:q:0"), ("tap", "pay:q:0")],
    "offer check": [("say", "Hotel job in Dubai, salary AED 3000, pay KES 50,000 visa fee to agent before travel, "
                            "come on visit visa, send your passport copy")],
    "contract swap": [("say", "my offer letter reads 7000 aed while my contract salary is 4000")],
    "part paid": [("tap", "pay:part"), ("say", "1500"), ("say", "1100")],
    "gratuity": [("say", "gratuity"), ("say", "2000 3")],
    "legal help": [("say", "free legal help")],
    "renewals": [("say", "my renewals")],
}


@dataclass
class UserRun:
    scenario: str
    times: list[float] = field(default_factory=list)   # seconds per message
    errors: list[str] = field(default_factory=list)


def percentile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, round(p / 100 * (len(xs) - 1))))
    return xs[k]


async def _send_one(msg: Any, pool: Any, redis: Any, timeout: float) -> list[dict[str, Any]]:
    from app.channels.web import drain
    from app.demo.routes import _wait

    if pool is not None:
        from app.worker import enqueue

        job = await enqueue(msg, pool)
        if job is None:
            raise RuntimeError("duplicate job")
        await asyncio.wait_for(_wait(job, timeout), timeout + 5)
    else:
        from app.worker import handle_inline

        await asyncio.wait_for(handle_inline(msg), timeout)
    return await drain(redis, msg.external_id)


async def run_user(n: int, run_id: str, scenario: str, *, pool: Any, redis: Any, think: float,
                   start_delay: float, timeout: float) -> UserRun:
    from app.channels.base import Incoming
    from app.service import LOADTEST_PREFIX

    res = UserRun(scenario)
    sid = f"{LOADTEST_PREFIX}{run_id}-{n}"
    await asyncio.sleep(start_delay)
    for kind, value in ONBOARDING + SCENARIOS[scenario]:
        mid = uuid.uuid4().hex
        msg = (Incoming(channel="web", external_id=sid, message_id=mid, text=value) if kind == "say"
               else Incoming(channel="web", external_id=sid, message_id=mid, kind="button", button_id=value))
        t0 = time.perf_counter()
        try:
            replies = await _send_one(msg, pool, redis, timeout)
            res.times.append(time.perf_counter() - t0)
            if not replies:
                res.errors.append(f"no reply to {kind} {value[:30]!r}")
        except asyncio.TimeoutError:
            res.errors.append(f"timed out on {kind} {value[:30]!r}")
        except Exception as e:  # noqa: BLE001 - every failure is reported, none hidden
            res.errors.append(f"{type(e).__name__} on {kind} {value[:30]!r}")
        await asyncio.sleep(think * random.uniform(0.5, 1.5))
    return res


async def ai_calls_today() -> tuple[int, float]:
    from sqlalchemy import func, select

    from app.db.models import AiUsage
    from app.db.session import sessionmaker
    from app.ops.usage import today_utc

    async with sessionmaker()() as s:
        row = (await s.execute(select(func.count(), func.coalesce(func.sum(AiUsage.cost_micro), 0))
                               .where(AiUsage.day == today_utc()))).one()
    return int(row[0]), int(row[1]) / 1_000_000


async def cleanup(run_id: str, users: int) -> int:
    from sqlalchemy import select

    from app.db import repo
    from app.db.models import User
    from app.db.session import sessionmaker
    from app.service import LOADTEST_PREFIX

    hashes = [repo.hash_identity("web", f"{LOADTEST_PREFIX}{run_id}-{n}") for n in range(users)]
    removed = 0
    async with sessionmaker()() as s:
        for u in (await s.execute(select(User).where(User.identity_hash.in_(hashes)))).scalars().all():
            await repo.delete_user(s, u)
            removed += 1
        await s.commit()
    return removed


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    from app.channels.web import _redis
    from app.config import get_settings

    s = get_settings()
    redis = _redis()
    pool = None
    if s.use_queue and not args.inline:
        from arq import create_pool

        from app.worker import _redis_settings

        pool = await create_pool(_redis_settings())

    run_id = uuid.uuid4().hex[:8]
    names = list(SCENARIOS)
    calls0, cost0 = await ai_calls_today()
    started = time.perf_counter()
    runs = await asyncio.gather(*[
        run_user(n, run_id, names[n % len(names)], pool=pool, redis=redis, think=args.think,
                 start_delay=args.ramp * n / max(args.users, 1), timeout=args.timeout)
        for n in range(args.users)
    ])
    wall = time.perf_counter() - started
    calls1, cost1 = await ai_calls_today()
    removed = 0 if args.keep else await cleanup(run_id, args.users)
    if pool is not None:
        await pool.aclose()

    times = [t for r in runs for t in r.times]
    errors = [e for r in runs for e in r.errors]
    sent = len(times) + sum(1 for e in errors if not e.startswith("no reply"))
    result = {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "users": args.users, "ramp_s": args.ramp, "messages": sent, "seconds": round(wall, 1),
        "msgs_per_s": round(sent / wall, 1) if wall else 0,
        "median_s": round(statistics.median(times), 2) if times else None,
        "p95_s": round(percentile(times, 95), 2), "max_s": round(max(times), 2) if times else None,
        "errors": len(errors), "error_rate": round(len(errors) / max(sent, 1), 4),
        "ai_calls": calls1 - calls0, "ai_cost_usd": round(cost1 - cost0, 4),
        "mode": "queue + workers" if pool is not None else "inline (no queue)", "workers": args.workers,
        "by_scenario": {n: {"users": sum(r.scenario == n for r in runs),
                            "median_s": round(statistics.median([t for r in runs if r.scenario == n for t in r.times] or [0]), 2)}
                        for n in names},
        "sample_errors": sorted(set(errors))[:10], "cleaned_up_users": removed,
    }
    if not args.no_save:
        await redis.set(RESULT_KEY, json.dumps(result), ex=90 * 86400)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--users", type=int, default=50, help="how many people at once (default 50)")
    ap.add_argument("--ramp", type=float, default=10, help="seconds over which they arrive (default 10)")
    ap.add_argument("--think", type=float, default=1.0, help="average pause between a person's messages, seconds")
    ap.add_argument("--timeout", type=float, default=60, help="seconds before a message counts as failed")
    ap.add_argument("--workers", type=int, default=None, help="how many workers are running (shown with the result)")
    ap.add_argument("--inline", action="store_true", help="skip the queue (local testing only)")
    ap.add_argument("--keep", action="store_true", help="don't delete the synthetic users afterwards")
    ap.add_argument("--no-save", action="store_true", help="don't show this result on the Impact tab")
    args = ap.parse_args()
    if not 1 <= args.users <= 500:
        ap.error("--users must be between 1 and 500")

    r = asyncio.run(main_async(args))
    print(f"\nRafiq load test: {r['users']} people at once ({r['mode']})")
    print(f"  messages handled : {r['messages']} in {r['seconds']} s ({r['msgs_per_s']} per second)")
    print(f"  reply time       : median {r['median_s']} s, 95% within {r['p95_s']} s, slowest {r['max_s']} s")
    print(f"  errors           : {r['errors']} ({r['error_rate']:.1%})")
    print(f"  AI calls         : {r['ai_calls']} (USD {r['ai_cost_usd']})")
    for e in r["sample_errors"]:
        print(f"    - {e}")
    print(f"  synthetic users removed: {r['cleaned_up_users']}")
    return 1 if r["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
