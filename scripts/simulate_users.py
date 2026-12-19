"""Simulated workers: an AI plays each user persona and chats with Rafiq (Workshop 3, "agent as a user").

Each persona is a different worker - nationality, job, language, writing style, problem -
and starts from "hi", exactly like a stranger on WhatsApp: consent, sign-up, then their
problem in their own words. Every persona runs in its own separate conversation. We count
the same success metric as the real pilot (app/ops/pilot.py): did the worker reach a result?

Always labelled SIMULATED in reports. It is a stress test of the conversation, not evidence
from real workers; it does not replace them.

Run on the server (needs the AI key; costs a few cents):

    docker compose exec web python scripts/simulate_users.py
    docker compose exec web python scripts/simulate_users.py --show      # print each conversation

Messages go through the real queue, workers and database. Simulated users are deleted at the
end and kept out of the usage figures; the persona AI's own calls are logged as "sim_user".
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESULT_KEY = "ops:simusers:last"
MAX_TURNS = 14


@dataclass
class Persona:
    key: str
    label: str            # shown in reports
    who: str              # who they are and how they write
    problem: str          # what happened, with the facts they know
    goal: str             # what "done" means to them
    expected: tuple[str, ...]   # outcome events that count as success for this persona
    check: tuple[str, ...] = ()  # words that should appear in Rafiq's replies (e.g. the right amount)


PERSONAS: list[Persona] = [
    Persona("rahul", "Rahul, construction worker, India (rushed, Hinglish, typos)",
            "You are Rahul, 29, a construction worker from Bihar, India, working in Dubai. You type fast on a cheap phone: "
            "very short messages, Hinglish (Hindi words in English letters), typos, little punctuation.",
            "Your basic salary is AED 1,200 a month. For the last 26 days you worked 2 extra hours every day after your "
            "8-hour shift. It was normal days, not night, not your day off. The company paid no overtime.",
            "Find out how much overtime money you should get.",
            ("overtime_estimate",)),
    Persona("maria", "Maria, domestic worker, Philippines (careful, polite English)",
            "You are Maria, 41, a domestic worker from the Philippines in Abu Dhabi. You write careful, polite English in "
            "full sentences and you are worried about your employer finding out.",
            "Your employer promised AED 1,800 a month. Last month you were paid only AED 1,500. Nothing was deducted for a "
            "reason you know of.",
            "Understand if this is allowed and get a polite letter you could give your employer.",
            ("wage_check", "salary_gap_found", "draft_ready"), ("300",)),
    Persona("amina", "Amina, hotel housekeeper, Kenya (Swahili mixed with English)",
            "You are Amina, 26, a hotel housekeeper from Kenya, just arrived in Dubai. You mix Swahili and English in the "
            "same message (Sheng style), and you are upset.",
            "Your offer letter in Kenya said AED 2,500 a month. The contract they gave you in Dubai says AED 1,800.",
            "Know if this is legal and what to do about it.",
            ("contract_gap", "contract_checked"), ("700",)),
    Persona("bilal", "Bilal, delivery driver, Pakistan (Roman Urdu)",
            "You are Bilal, 35, a delivery driver from Pakistan in Sharjah. You write in Roman Urdu (Urdu in English "
            "letters) with a few English words.",
            "You have worked 3 years for the same company. Your basic salary is AED 2,000. You are resigning next month.",
            "Find out how much end-of-service (gratuity) money you should get.",
            ("gratuity_estimate",)),
    Persona("joseph", "Joseph, security guard, Ghana (worried, typos)",
            "You are Joseph, 31, a security guard from Ghana in Dubai. You write simple English with typos and you are "
            "anxious.",
            "Your employer has kept your passport since you arrived and refuses to give it back. You are safe, not in "
            "danger right now.",
            "Know if this is allowed and how to get your passport back.",
            ("protection_single",)),
    Persona("sita", "Sita, job seeker, Nepal (short simple English)",
            "You are Sita, 23, in Kathmandu, Nepal, thinking about a job in the UAE. You write short, simple English.",
            "An agent offered you a cleaner job in Dubai for AED 2,000 a month. You must pay the agent NPR 150,000 first "
            "and travel on a visit visa; the work visa 'comes later'.",
            "Find out if the offer is safe or a scam.",
            ("offer_checked",)),
]

SYSTEM = """You are role-playing a real migrant worker using a WhatsApp helper called Rafiq. Stay in character.

{who}

Your situation: {problem}
Your goal: {goal}

How to behave:
- Write the way this person really writes: short chat messages (one or two sentences), their language and style.
- Rafiq's buttons are listed as [Button]. To press one, reply with exactly its text and nothing else.
- Agree to the privacy question, give only your first name, and answer Rafiq's questions with the facts above.
- Don't invent facts beyond your situation; if asked something you don't know, say you don't know.
- Never say you are an AI or that this is a test.
- When you have what you came for (an amount, an answer, a letter or clear next steps), reply with exactly: DONE
- If you are stuck, try saying it differently, like a real person would."""


@dataclass
class Run:
    persona: str
    turns: int = 0
    outcomes: list[str] = field(default_factory=list)
    checks_ok: bool = True
    stuck: int = 0
    finished: bool = False
    transcript: list[tuple[str, str]] = field(default_factory=list)
    error: str | None = None


def _render(replies: list[dict[str, Any]]) -> tuple[str, dict[str, str]]:
    """Rafiq's replies as the persona sees them, plus a map of button text -> button id."""
    parts, buttons = [], {}
    for r in replies:
        if r.get("text"):
            parts.append(r["text"])
        bs = list(r.get("buttons") or []) + list((r.get("menu") or {}).get("rows") or [])
        for b in bs:
            buttons[b["title"].strip().lower()] = b["id"]
        if bs:
            parts.append(" ".join(f"[{b['title']}]" for b in bs))
    return "\n".join(parts) or "(no reply)", buttons


def persona_model() -> Any:
    from langchain.chat_models import init_chat_model

    from app.config import get_settings
    from app.ops.usage import UsageRecorder

    s = get_settings()
    return init_chat_model(s.llm_main_model, temperature=0.8, timeout=40, max_retries=1,
                           callbacks=[UsageRecorder("sim_user", s.llm_main_model)])


async def run_persona(p: Persona, *, send: Any, model: Any, sid: str) -> Run:
    """`send(kind, value) -> list[reply dicts]` talks to Rafiq; `model.ainvoke(messages)` plays the worker."""
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    run = Run(p.label)
    run.transcript.append(("worker", "hi"))
    history: list[Any] = [SystemMessage(SYSTEM.format(who=p.who, problem=p.problem, goal=p.goal)),
                          HumanMessage("(You open the WhatsApp chat with Rafiq. Write your first message.)"),
                          AIMessage("hi")]
    outgoing, kind = "hi", "say"
    seen_text: list[str] = []
    try:
        for _ in range(MAX_TURNS):
            run.turns += 1
            replies = await send(kind, outgoing)
            shown, buttons = _render(replies)
            run.transcript.append(("rafiq", shown))
            seen_text.append(shown)
            if "didn't understand" in shown.lower() or "did not understand" in shown.lower():
                run.stuck += 1
            history.append(HumanMessage(f"Rafiq:\n{shown}"))
            reply = await model.ainvoke(history)
            text = getattr(reply, "content", reply) or ""
            if isinstance(text, list):   # some models return content parts
                text = " ".join(str(x.get("text", x)) if isinstance(x, dict) else str(x) for x in text)
            text = str(text).strip()
            history.append(AIMessage(text))
            if text.upper().startswith("DONE"):
                run.finished = True
                run.transcript.append(("worker", "DONE"))
                break
            bid = buttons.get(text.strip().strip("[]").lower())
            outgoing, kind = (bid, "tap") if bid else (text[:500], "say")
            run.transcript.append(("worker", f"(taps) {text}" if bid else text))
    except Exception as e:  # noqa: BLE001 - reported, never hidden
        run.error = f"{type(e).__name__}"
    all_text = "\n".join(seen_text)
    run.checks_ok = all(c in all_text for c in p.check)
    return run


async def outcomes_for(sid: str) -> list[str]:
    from sqlalchemy import select

    from app.db.models import AuditLog, User
    from app.db.session import sessionmaker
    from app.ops.pilot import OUTCOMES
    from app.security.crypto import hash_identity

    async with sessionmaker()() as s:
        u = (await s.execute(select(User).where(User.identity_hash == hash_identity("web", sid)))).scalar()
        if not u:
            return []
        rows = (await s.execute(select(AuditLog.event).where(AuditLog.user_ref == u.id,
                                                              AuditLog.event.in_(list(OUTCOMES))))).scalars().all()
    return sorted(set(rows))


async def delete_user(sid: str) -> None:
    from sqlalchemy import select

    from app.db import repo
    from app.db.models import User
    from app.db.session import sessionmaker
    from app.security.crypto import hash_identity

    async with sessionmaker()() as s:
        u = (await s.execute(select(User).where(User.identity_hash == hash_identity("web", sid)))).scalar()
        if u:
            await repo.delete_user(s, u)
            await s.commit()


def summarize(runs: list[tuple[Persona, Run]]) -> dict[str, Any]:
    rows = []
    for p, r in runs:
        ok = any(o in p.expected for o in r.outcomes) and r.checks_ok
        rows.append({"persona": p.label, "reached": ok, "outcomes": [o for o in r.outcomes], "turns": r.turns,
                     "stuck": r.stuck, "finished": r.finished, "checks_ok": r.checks_ok, "error": r.error})
    turns = [x["turns"] for x in rows if x["reached"]]
    return {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "simulated": True,
        "personas": len(rows), "reached": sum(x["reached"] for x in rows),
        "median_turns": statistics.median(turns) if turns else None,
        "stuck_replies": sum(x["stuck"] for x in rows), "rows": rows,
    }


async def main_async(args: argparse.Namespace) -> dict[str, Any]:
    from app.channels.base import Incoming
    from app.channels.web import _redis
    from app.config import get_settings
    from app.service import LOADTEST_PREFIX
    from scripts.load_test import _send_one

    s = get_settings()
    redis = _redis()
    pool = None
    if s.use_queue:
        from arq import create_pool

        from app.worker import _redis_settings

        pool = await create_pool(_redis_settings())
    model = persona_model()
    run_id = uuid.uuid4().hex[:6]
    chosen = [p for p in PERSONAS if not args.only or p.key in args.only.split(",")]

    async def one(p: Persona) -> tuple[Persona, Run]:
        sid = f"{LOADTEST_PREFIX}sim-{run_id}-{p.key}"

        async def send(kind: str, value: str) -> list[dict[str, Any]]:
            mid = uuid.uuid4().hex
            msg = (Incoming(channel="web", external_id=sid, message_id=mid, text=value) if kind == "say"
                   else Incoming(channel="web", external_id=sid, message_id=mid, kind="button", button_id=value))
            return await _send_one(msg, pool, redis, 60)

        r = await run_persona(p, send=send, model=model, sid=sid)
        r.outcomes = await outcomes_for(sid)
        if not args.keep:
            await delete_user(sid)
        return p, r

    runs = [await one(p) for p in chosen]          # one at a time: separate, unmixed conversations
    if pool is not None:
        await pool.aclose()
    result = summarize(runs)
    if args.show:
        for p, r in runs:
            print(f"\n===== {p.label} (simulated) =====")
            for who, text in r.transcript:
                print(f"{'WORKER' if who == 'worker' else 'RAFIQ '}: {text[:600]}")
    if not args.no_save:
        await redis.set(RESULT_KEY, json.dumps(result), ex=90 * 86400)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", action="store_true", help="print every conversation")
    ap.add_argument("--only", help="comma-separated persona keys, e.g. maria,bilal")
    ap.add_argument("--keep", action="store_true", help="don't delete the simulated users")
    ap.add_argument("--no-save", action="store_true", help="don't show the result on the Impact tab")
    args = ap.parse_args()
    r = asyncio.run(main_async(args))
    print(f"\nSIMULATED workers (AI playing users): {r['reached']} of {r['personas']} reached a result; "
          f"median {r['median_turns']} turns; \"didn't understand\" replies: {r['stuck_replies']}")
    print("| Persona (simulated) | Result | Turns | Stuck |\n| --- | --- | --- | --- |")
    for x in r["rows"]:
        res = ("yes: " + ", ".join(x["outcomes"])) if x["reached"] else ("no" + (f" ({x['error']})" if x["error"] else ""))
        print(f"| {x['persona']} | {res} | {x['turns']} | {x['stuck']} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
