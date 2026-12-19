"""The simulated-worker harness: a scripted stand-in for the persona AI drives a real conversation
from "hi" to a result, and the pilot success metric is counted the same way as for real workers."""
import re
from types import SimpleNamespace

from tests.conftest import Chat


class ScriptedWorker:
    """Behaves like a sensible worker: presses the obvious button, gives facts when asked."""

    def __init__(self, problem: str):
        self.problem = problem
        self.told = False

    async def ainvoke(self, history):
        last = history[-1].content
        buttons = re.findall(r"\[([^\]]+)\]", last)
        low = last.lower()
        pick = lambda *words: next((b for b in buttons for w in words if w in b.lower()), None)  # noqa: E731
        if "300" in last and "aed" in low:
            return SimpleNamespace(content="DONE")
        for words in (("yes, i agree", "agree", "yes"), ("hospitality", "domestic"), ("philippines", "kenya"),
                      ("skip",), ("looks right", "correct", "that's right", "all good", "yes")):
            b = pick(*words)
            if b and not self.told:
                return SimpleNamespace(content=b)
        if "name" in low and not self.told:
            return SimpleNamespace(content="Maria")
        if "deduct" in low:
            return SimpleNamespace(content=pick("no") or "No")
        if not self.told:
            self.told = True
            return SimpleNamespace(content=self.problem)
        return SimpleNamespace(content="DONE")


def _as_dicts(replies):
    from app.channels.web import to_json

    return [to_json(r) for r in replies]


async def test_simulated_worker_reaches_a_result(chat, monkeypatch):
    from scripts import simulate_users as sim

    async def send(kind, value):
        return _as_dicts(await (chat.say(value) if kind == "say" else chat.tap(value)))

    maria = next(p for p in sim.PERSONAS if p.key == "maria")
    run = await sim.run_persona(maria, send=send, model=ScriptedWorker(
        "My employer promised AED 1,800 a month but last month I was paid only AED 1,500"), sid="x")
    assert run.error is None and run.turns <= sim.MAX_TURNS
    assert run.checks_ok, run.transcript[-4:]

    async def outcomes(_sid):
        from sqlalchemy import select

        from app.db.models import AuditLog
        from app.db.session import sessionmaker
        from app.ops.pilot import OUTCOMES

        async with sessionmaker()() as s:
            return sorted(set((await s.execute(select(AuditLog.event).where(AuditLog.event.in_(list(OUTCOMES)))))
                              .scalars().all()))

    run.outcomes = await outcomes("x")
    summary = sim.summarize([(maria, run)])
    assert summary["simulated"] is True
    assert summary["reached"] == 1, (run.outcomes, run.transcript[-6:])


def test_every_persona_is_labelled_and_different():
    from scripts.simulate_users import PERSONAS

    assert len(PERSONAS) >= 5
    assert len({p.key for p in PERSONAS}) == len(PERSONAS)
    nationalities = {p.label.split(",")[-1].split("(")[0].strip() for p in PERSONAS}
    assert len(nationalities) >= 5
    assert all(p.expected for p in PERSONAS)
