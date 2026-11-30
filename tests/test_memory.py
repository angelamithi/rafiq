"""24-hour conversation memory: kept encrypted and masked, used as context, forgotten on request and on deletion."""

from __future__ import annotations

import json

from app.memory import convo
from tests.conftest import Chat, onboard


async def _user_id(chat: Chat) -> str:
    from sqlalchemy import select

    from app.db.models import User
    from app.db.session import sessionmaker

    async with sessionmaker()() as s:
        return (await s.execute(select(User.id))).scalars().first()


async def test_turns_are_kept_encrypted_masked_and_for_24_hours(chat: Chat):
    await onboard(chat)
    await chat.say("my boss Ahmed called me on 0501234567 about my salary")
    uid = await _user_id(chat)
    raw = chat.kv.d[f"convo:{uid}"] if hasattr(chat.kv, "d") else await chat.kv.get(f"convo:{uid}")
    raw = raw if isinstance(raw, str) else raw[0] if isinstance(raw, tuple) else raw
    assert "0501234567" not in str(raw) and "salary" not in str(raw)          # encrypted at rest
    turns = await convo.recent(chat.kv, uid)
    said = [t["u"] for t in turns]
    assert any("[PHONE]" in s and "0501234567" not in s for s in said)       # masked before saving
    assert turns[-1]["r"]                                                    # Rafiq's reply is kept too


async def test_expiry_is_24_hours():
    class KV:
        def __init__(self):
            self.ex = None

        async def get(self, k):
            return None

        async def set(self, k, v, ex=None, nx=False):
            self.ex = ex
            return True

    kv = KV()
    await convo.add_turn(kv, "u1", "hello", ["hi"])
    assert kv.ex == 24 * 3600


async def test_only_the_last_turns_are_kept():
    from app.security.ratelimit import MemoryKV

    kv = MemoryKV()
    for i in range(30):
        await convo.add_turn(kv, "u1", f"message {i}", [f"reply {i}"])
    turns = await convo.recent(kv, "u1")
    assert len(turns) == convo.MAX_TURNS and turns[-1]["u"] == "message 29"


async def test_files_are_noted_not_kept(chat: Chat):
    from tests.test_contract_gap import GOOD_OFFER
    from tests.test_documents import loader_for, text_pdf

    chat.media_loader = loader_for(text_pdf(GOOD_OFFER))
    await onboard(chat)
    await chat.media("document", caption="is this genuine?")
    turns = await convo.recent(chat.kv, await _user_id(chat))
    assert turns[-1]["u"].startswith("[sent a PDF]") and "GULF HORIZON SERVICES LLC. Employment offer" not in turns[-1]["u"]


async def test_the_ai_sees_the_recent_conversation():
    seen = {}

    class Model:
        async def ainvoke(self, msgs):
            seen["prompt"] = msgs[-1].content

            class R:
                text = "job_check"
            return R()

    from app.agent.intent import classify

    label = await classify("is it real?", Model(), timeout=5, context="Worker: [sent a PDF]\nRafiq: I read your PDF. No common warning signs.")
    assert label == "job_check" and "recent conversation" in seen["prompt"] and "I read your PDF" in seen["prompt"]
    assert "Latest message to classify" in seen["prompt"]


async def test_forget_this_chat(chat: Chat):
    await onboard(chat)
    await chat.say("my salary is late again")
    uid = await _user_id(chat)
    assert await convo.recent(chat.kv, uid)
    r = await chat.say("forget this chat")
    assert "forgotten our recent chat" in r[0].text and await convo.recent(chat.kv, uid) == []
    r = await chat.say("privacy")
    assert "privacy:forget" in chat.ids_of(r) and "24 hours" in r[0].text


async def test_delete_my_data_also_forgets_the_chat(chat: Chat):
    await onboard(chat)
    await chat.say("my salary is late again")
    uid = await _user_id(chat)
    r = await chat.say("delete my data")
    nonce = next(i for i in chat.ids_of(r) if i.startswith("delete:yes:"))
    await chat.tap(nonce)
    assert await convo.recent(chat.kv, uid) == []


async def test_nothing_is_kept_before_she_agrees(chat: Chat):
    await chat.say("hi")
    r = await chat.tap("consent:no")
    from app.security.ratelimit import MemoryKV

    keys = [k for k in getattr(chat.kv, "_data", getattr(chat.kv, "d", {})) if str(k).startswith("convo:")]
    assert keys == []


async def test_privacy_notice_and_page_say_24_hours(chat: Chat):
    await chat.say("hi")
    r = await chat.tap("consent:more")
    assert "24 hours" in r[0].text and "forget this chat" in r[0].text and len(r[0].text) <= 1024
    from app.privacy_page import render

    assert "encrypted for 24 hours" in render() and "forget this chat" in render()


async def test_privacy_button_on_the_details_screen_opens_privacy(chat: Chat):
    await onboard(chat)
    await chat.say("my details")
    r = await chat.tap("menu:privacy")
    assert "privacy:forget" in chat.ids_of(r) and "privacy:delete" in chat.ids_of(r)
