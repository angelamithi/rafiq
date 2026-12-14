"""Cost per task, the daily AI budget (rules-only mode), ops alerts and the /ops page."""

from __future__ import annotations

import base64
import logging

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select

from app.config import get_settings
from app.db.models import AiUsage, TaskLog
from app.db.session import sessionmaker
from app.ops import usage
from app.ops.usage import BudgetExceeded, UsageRecorder
from tests.conftest import Chat, onboard


def gemini(answer: str = "salary_late", tin: int = 1000, tout: int = 200, purpose: str = "intent"):
    """A LangChain chat model with Rafiq's usage recorder attached, like app/agent/llm.py builds it."""
    msgs = iter([AIMessage(content=answer, usage_metadata={"input_tokens": tin, "output_tokens": tout,
                                                           "total_tokens": tin + tout})] * 20)
    return GenericFakeChatModel(messages=msgs, callbacks=[UsageRecorder(purpose, "google_genai:test")])


async def rows(model):
    async with sessionmaker()() as s:
        return list((await s.execute(select(model))).scalars())


def set_env(monkeypatch, **kw):
    for k, v in kw.items():
        monkeypatch.setenv(k.upper(), str(v))
    get_settings.cache_clear()


# ------------------------------------------------------------------ pricing and recording


def test_price_uses_settings(monkeypatch):
    set_env(monkeypatch, llm_price_input_per_million=0.5, llm_price_output_per_million=3)
    assert usage.price_micro(1000, 200) == 1100          # 0.0005 + 0.0006 USD


async def test_every_ai_call_is_priced_and_saved_without_personal_data(monkeypatch):
    set_env(monkeypatch, llm_price_input_per_million=0.5, llm_price_output_per_million=3)
    meter, token = usage.start_task("whatsapp")
    try:
        await gemini().ainvoke([HumanMessage("my phone is 0501234567")])
    finally:
        usage.end_task(token)
    [row] = await rows(AiUsage)
    assert (row.purpose, row.tokens_in, row.tokens_out, row.cost_micro, row.ok) == ("intent", 1000, 200, 1100, True)
    assert row.task_ref == meter.ref and meter.calls == 1 and meter.cost_micro == 1100
    assert "0501234567" not in str(vars(row))


async def test_each_message_is_one_logged_task(chat: Chat, monkeypatch):
    set_env(monkeypatch, llm_price_input_per_million=0.5, llm_price_output_per_million=3)
    await onboard(chat)
    before = len(await rows(TaskLog))
    chat.intent_model = gemini("salary_late")
    r = await chat.say("my boss hasnt given me money for october what can i do")
    assert "late salary" in r[0].text
    task = (await rows(TaskLog))[-1]
    assert len(await rows(TaskLog)) == before + 1
    assert task.route == "pay" and task.ai_calls == 1 and task.cost_micro == 1100 and not task.error
    assert task.channel == "whatsapp" and task.ms >= 0


async def test_rules_only_tasks_cost_nothing(chat: Chat):
    await onboard(chat)
    await chat.tap("pay:wc")
    task = (await rows(TaskLog))[-1]
    assert task.ai_calls == 0 and task.cost_micro == 0 and task.route == "pay"


async def test_duplicates_are_not_counted_as_tasks(chat: Chat):
    await onboard(chat)
    n = len(await rows(TaskLog))
    from app.channels.base import Incoming
    from app.service import process_message

    for _ in range(2):   # a webhook retry of the same message
        await process_message(Incoming(channel="whatsapp", external_id=chat.phone, message_id="same", text="menu"),
                              kv=chat.kv, send=chat._send)
    assert len(await rows(TaskLog)) == n + 1


# ------------------------------------------------------------------ daily budget


async def _spend(micro: int) -> None:
    async with sessionmaker()() as s:
        s.add(AiUsage(day=usage.today_utc(), purpose="main", model="m", cost_micro=micro))
        await s.commit()
    usage.reset_cache()


async def test_budget_refuses_calls_once_used_up(monkeypatch):
    set_env(monkeypatch, ai_daily_budget_usd=1)
    await _spend(1_000_000)
    meter, token = usage.start_task("telegram")
    try:
        with pytest.raises(BudgetExceeded):
            await gemini().ainvoke([HumanMessage("hi")])
    finally:
        usage.end_task(token)
    assert meter.budget_hit and meter.fallbacks == 1 and meter.calls == 0


async def test_budget_zero_means_no_cap(monkeypatch):
    set_env(monkeypatch, ai_daily_budget_usd=0)
    await _spend(50_000_000)
    assert await usage.over_budget() is False


async def test_rules_only_mode_still_answers_and_alerts_once(chat: Chat, monkeypatch, caplog):
    set_env(monkeypatch, ai_daily_budget_usd=1)
    await onboard(chat)
    await _spend(2_000_000)
    chat.intent_model = gemini("salary_late")
    caplog.set_level(logging.WARNING)
    r = await chat.say("my boss hasnt given me money for october what can i do")
    assert r and "late salary" not in r[0].text           # no AI guess, but she still gets the menu fallback
    assert "pay:wc" in chat.ids_of(r)
    task = (await rows(TaskLog))[-1]
    assert task.fallbacks == 1 and task.ai_calls == 0 and not task.error
    await chat.say("my boss hasnt given me money for november what can i do")
    assert sum("OPS ALERT [budget]" in m for m in caplog.messages) == 1


async def test_ai_failures_are_counted_and_alerted_past_threshold(chat: Chat, monkeypatch, caplog):
    set_env(monkeypatch, ai_failure_alert_threshold=2)
    await onboard(chat)

    class Down(GenericFakeChatModel):
        async def _agenerate(self, *a, **k):
            raise RuntimeError("api down")

    chat.intent_model = Down(messages=iter([]), callbacks=[UsageRecorder("intent", "m")])
    caplog.set_level(logging.WARNING)
    for month in ("october", "november"):
        r = await chat.say(f"my boss hasnt given me money for {month} what can i do")
        assert r                                             # still answered by the rules
    failed = [u for u in await rows(AiUsage) if not u.ok]
    assert len(failed) == 2
    assert any("OPS ALERT [ai_failures]" in m for m in caplog.messages)


async def test_agent_crash_is_logged_as_error_and_alerted(chat: Chat, monkeypatch, caplog):
    import app.service as service

    await onboard(chat)

    class Broken:
        async def ainvoke(self, *a, **k):
            raise RuntimeError("boom")

    monkeypatch.setattr(service, "build_graph", lambda: Broken())
    caplog.set_level(logging.WARNING)
    r = await chat.say("menu")
    assert "something went wrong" in r[0].text
    assert (await rows(TaskLog))[-1].error is True
    assert any("OPS ALERT [error]" in m for m in caplog.messages)


# ------------------------------------------------------------------ /ops page


@pytest.fixture
def ops_client(monkeypatch):
    set_env(monkeypatch, ops_password="s3cret-ops-pass")
    import app.main as main

    with TestClient(main.create_app()) as c:
        yield c


def _auth(pw: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"ops:{pw}".encode()).decode()}


def test_ops_is_off_without_a_password(monkeypatch):
    set_env(monkeypatch, ops_password="")
    import app.main as main

    with TestClient(main.create_app()) as c:
        assert c.get("/ops").status_code == 404
        assert c.get("/ops/api/summary").status_code == 404


def test_ops_needs_the_password(ops_client):
    r = ops_client.get("/ops")
    assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
    assert ops_client.get("/ops", headers=_auth("wrong")).status_code == 401
    assert ops_client.get("/ops?password=s3cret-ops-pass").status_code == 401   # never via the URL


def test_ops_limits_wrong_passwords(ops_client):
    for _ in range(20):
        ops_client.get("/ops", headers=_auth("nope"))
    assert ops_client.get("/ops", headers=_auth("s3cret-ops-pass")).status_code == 429


async def test_ops_shows_cost_per_task_and_budget(chat: Chat, monkeypatch):
    set_env(monkeypatch, llm_price_input_per_million=0.5, llm_price_output_per_million=3, ai_daily_budget_usd=5,
            ops_password="s3cret-ops-pass")
    await onboard(chat)
    chat.intent_model = gemini("salary_late")
    await chat.say("my boss hasnt given me money for october what can i do")
    from app.ops.report import compute

    async with sessionmaker()() as s:
        d = await compute(s)
    t = d["today"]
    assert t["tasks"] >= 7 and t["tasks_with_ai"] == 1 and t["spent_usd"] == pytest.approx(0.0011)
    assert t["cost_per_ai_task_usd"] == pytest.approx(0.0011) and not t["rules_only_mode"]
    assert any(a["agent"] == "pay" for a in d["by_agent"])
    assert d["by_model_use"][0]["purpose"] == "intent"


def test_ops_page_renders_without_personal_data(ops_client):
    r = ops_client.get("/ops", headers=_auth("s3cret-ops-pass"))
    assert r.status_code == 200 and "Cost per task" in r.text and "AI spend today" in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"
    j = ops_client.get("/ops/api/summary", headers=_auth("s3cret-ops-pass")).json()
    assert {"today", "window", "by_agent", "by_model_use", "by_day", "prices"} <= set(j)


# ------------------------------------------------------------------ public privacy policy


def test_privacy_page_is_public_and_matches_the_app(monkeypatch):
    set_env(monkeypatch, privacy_contact_email="privacy@afrivance.ai", data_retention_days_inactive=365)
    import app.main as main

    with TestClient(main.create_app()) as c:
        r = c.get("/privacy")
        assert r.status_code == 200 and "Rafiq privacy policy" in r.text
        for must in ("Google Gemini", "not legal advice", "12 months", 'id="delete"', "my data",
                     "mailto:privacy@afrivance.ai", get_settings().privacy_policy_version, "Data Protection"):
            assert must in r.text, must
        assert "<script" not in r.text and "default-src 'none'" in r.headers["content-security-policy"]
        d = c.get("/data-deletion", follow_redirects=False)
        assert d.status_code == 302 and d.headers["location"] == "/privacy#delete"


def test_privacy_page_without_email_points_to_the_chat(monkeypatch):
    set_env(monkeypatch, privacy_contact_email="")
    from app.privacy_page import render

    assert "mailto:" not in render() and "send <b>privacy</b> to Rafiq" in render()


# ------------------------------------------------------------------ demo in queue mode


async def test_demo_wait_treats_a_finished_job_as_done():
    """Regression: with keep_result=0 a finished job is 'not found'; the demo must not error."""
    from arq.jobs import JobStatus

    from app.demo.routes import _wait

    class Job:
        def __init__(self, seq):
            self.seq = list(seq)

        async def status(self):
            return self.seq.pop(0) if len(self.seq) > 1 else self.seq[0]

    await _wait(Job([JobStatus.queued, JobStatus.in_progress, JobStatus.not_found]), timeout=5)
    await _wait(Job([JobStatus.complete]), timeout=5)
    import time

    t = time.monotonic()
    await _wait(Job([JobStatus.queued]), timeout=0.5)     # gives up instead of hanging
    assert time.monotonic() - t < 2


def test_italic_is_rendered_not_shown_as_underscores():
    from app.channels.telegram import to_telegram_html

    out = to_telegram_html("_Question 1 of 4_\nLink https://x.com/a_b_c stays. *Bold* <b>")
    assert "<i>Question 1 of 4</i>" in out and "https://x.com/a_b_c" in out and "<b>Bold</b>" in out
    assert "&lt;b&gt;" in out                                  # user text is still escaped
    from app.demo.page import PAGE

    assert "<i>$2</i>" in PAGE                                 # the web demo renders _italic_ too


def test_fully_loaded_cost_counts_every_line_and_divides_by_successes():
    from app.ops.report import fully_loaded

    r = fully_loaded(30, ai_usd=0.005, template_usd=0.0314, template_sends=2, successful=150, tasks=184)
    names = [x["name"] for x in r["lines"]]
    assert any("AI" in n for n in names) and any("WhatsApp" in n for n in names)
    assert any("Hosting" in n for n in names) and any("checking" in n for n in names)
    assert {x["basis"] for x in r["lines"]} == {"measured", "estimate"}
    total = 0.005 + 0.0314 + 12.0 + 2 * 10.0
    assert r["total_usd"] == round(total, 2)
    assert r["per_successful_task_usd"] == round(total / 150, 4)
    assert r["at_10000_tasks_usd"] < r["at_1000_tasks_usd"] < r["per_successful_task_usd"]   # fixed costs spread out


async def test_template_fee_is_recorded(chat):
    from sqlalchemy import select

    from app.db.models import AiUsage
    from app.db.session import sessionmaker
    from app.ops.usage import TEMPLATE_PURPOSE, record_template

    await record_template()
    async with sessionmaker()() as s:
        rows = (await s.execute(select(AiUsage).where(AiUsage.purpose == TEMPLATE_PURPOSE))).scalars().all()
    assert len(rows) == 1 and rows[0].cost_micro == 15700


async def test_failed_and_not_understood_tasks_are_not_successes(chat):
    from datetime import date

    from app.db.models import TaskLog
    from app.db.session import sessionmaker
    from app.ops.report import compute

    async with sessionmaker()() as s:
        today = date.today()
        s.add_all([TaskLog(day=today, task_ref="a", channel="web", route="pay"),
                   TaskLog(day=today, task_ref="b", channel="web", route="fallback"),
                   TaskLog(day=today, task_ref="c", channel="web", route="pay", error=True)])
        await s.commit()
        d = await compute(s, days=1)
    assert d["window"]["successful_tasks"] >= 1
    assert d["fully_loaded"]["successful_tasks"] == d["window"]["successful_tasks"]
