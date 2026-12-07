"""Does Rafiq remember everything after a restart?

Run it in two halves, with a full restart in between:

    docker compose exec web python scripts/restart_check.py before
    docker compose down && docker compose up -d        # or reboot the server
    docker compose exec web python scripts/restart_check.py after

"before" creates one synthetic person, signs her up, saves a salary, and leaves
her half-way through the overtime calculator (question 2 of 4), so there is
something in the database (profile), in the 24-hour chat memory (Redis) and in
an unfinished conversation (her current step).

"after" checks all three survived, then answers question 2 to prove she carries
on exactly where she stopped, and deletes the synthetic person.
It is kept out of the cost and usage figures.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

MARK = "ops:restartcheck:sid"


async def _say(sid: str, kind: str, value: str) -> list[str]:
    from app.channels.base import Incoming
    from app.channels.web import _redis, drain
    from app.demo.routes import _run

    mid = uuid.uuid4().hex
    msg = (Incoming(channel="web", external_id=sid, message_id=mid, text=value) if kind == "say"
           else Incoming(channel="web", external_id=sid, message_id=mid, kind="button", button_id=value))
    await _run(msg)
    return [r["text"] for r in await drain(_redis(), sid)]


async def _user(sid: str):  # type: ignore[no-untyped-def]
    from sqlalchemy import select

    from app.db.models import User
    from app.db.session import sessionmaker
    from app.security.crypto import hash_identity

    async with sessionmaker()() as s:
        return (await s.execute(select(User).where(User.identity_hash == hash_identity("web", sid)))).scalar()


async def before() -> int:
    from app.channels.web import _redis
    from app.service import LOADTEST_PREFIX

    sid = f"{LOADTEST_PREFIX}restart-{uuid.uuid4().hex[:8]}"
    for kind, value in (("say", "hi"), ("tap", "consent:yes"), ("say", "Amina"), ("tap", "sector:hospitality"),
                        ("tap", "country:Kenya"), ("tap", "salary:skip"), ("tap", "summary:ok"),
                        ("say", "overtime calculator"), ("say", "1500")):
        last = await _say(sid, kind, value)
    if not any("Question 2 of 4" in t for t in last):
        print("FAIL: couldn't set up the test person (expected overtime question 2).")
        return 1
    await _redis().set(MARK, sid, ex=7 * 86400)
    print("Ready. Test person 'Amina' is half-way through the overtime calculator.")
    print("Now restart everything (docker compose down && docker compose up -d), then run:")
    print("    docker compose exec web python scripts/restart_check.py after")
    return 0


async def after() -> int:
    from app.channels.web import _redis
    from app.db import repo
    from app.db.session import sessionmaker
    from app.memory import convo
    from app.worker import _get_kv

    raw = await _redis().get(MARK)
    sid = raw.decode() if isinstance(raw, bytes) else raw
    if not sid:
        print("FAIL: no test person found. Run 'before' first. (If you did, Redis lost its data on restart.)")
        return 1
    checks: list[tuple[str, bool]] = []
    user = await _user(sid)
    checks.append(("Profile kept in the database", bool(user and user.consent_status == "granted")))
    turns = await convo.recent(await _get_kv(), user.id) if user else []
    checks.append(("24-hour chat memory kept", len(turns) >= 3))
    replies = await _say(sid, "say", "2 hours a day for 10 days") if user else []
    checks.append(("Carries on mid-conversation (overtime question 3)", any("Question 3 of 4" in t for t in replies)))

    if user:
        async with sessionmaker()() as s:
            u = await _user(sid)
            if u:
                await repo.delete_user(s, await s.merge(u))
                await s.commit()
        await convo.forget(await _get_kv(), user.id)
    await _redis().delete(MARK)

    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    passed = all(ok for _, ok in checks)
    print("\nRafiq remembers everything after a restart." if passed else "\nSomething was lost on restart (see FAIL above).")
    return 0 if passed else 1


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("before", "after"):
        print(__doc__)
        return 2
    return asyncio.run(before() if sys.argv[1] == "before" else after())


if __name__ == "__main__":
    raise SystemExit(main())
