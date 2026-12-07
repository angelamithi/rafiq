"""Step 1 before MOHRE: a polite letter to the employer, filled from her own records."""

from __future__ import annotations

from tests.conftest import Chat, onboard
from tests.test_guardian import events

SHORT = "My employer was supposed to pay me AED 5,000, but I only received AED 1,000. What can I do?"


async def _shortfall(chat: Chat):
    await onboard(chat)
    await chat.say(SHORT)
    return await chat.tap("pay:wc_ded:no")


async def test_wage_check_offers_the_employer_letter_first(chat: Chat):
    r = await _shortfall(chat)
    assert chat.ids_of(r)[0] == "pay:emp" and "ask your employer in writing first" in r[-1].text


async def test_letter_is_filled_from_her_records(chat: Chat):
    await _shortfall(chat)
    r = await chat.tap("pay:emp")
    letter = next(m for m in r if m.draft_title == "Letter to employer")
    text = letter.text
    assert "Subject: Request for my unpaid salary" in text and "Wanjiru" in text
    assert "AED 5,000 a month" in text and "I received AED 1,000, so AED 4,000 is still unpaid" in text
    assert "the full amount of AED 4,000 by" in text and "Wage Protection System" in text
    assert "*" not in text and letter.keep_english                   # a plain letter, kept in English
    tips = r[-1]
    assert "Only send it if it feels safe" in tips.text and "80084" in tips.text
    assert {"pay:emp_sent", "pay:c:unpaid", "pay:wc_pack"} <= set(chat.ids_of(r))
    assert await events("employer_letter_drafted")


async def test_i_sent_it_notes_the_case_and_sets_a_reminder(chat: Chat):
    from sqlalchemy import select

    from app.db.models import UserReminder
    from app.db.session import sessionmaker

    await _shortfall(chat)
    await chat.tap("pay:emp")
    r = await chat.tap("pay:emp_sent")
    assert "Noted in your wages case" in r[-1].text and any(i.startswith("case:view:") for i in chat.ids_of(r))
    async with sessionmaker()() as s:
        rems = list((await s.execute(select(UserReminder).where(UserReminder.kind == "wages_letter"))).scalars())
    assert len(rems) == 1
    await chat.tap("pay:emp")
    await chat.tap("pay:emp_sent")                                   # sending again replaces, never piles up
    async with sessionmaker()() as s:
        assert len(list((await s.execute(select(UserReminder).where(UserReminder.kind == "wages_letter"))).scalars())) == 1


async def test_typed_and_menu_entry_points(chat: Chat):
    await onboard(chat)
    r = await chat.say("write to my employer")
    assert any(m.draft_title == "Letter to employer" for m in r)
    r = await chat.tap("pay:complaint")
    assert r[0].menu.rows[0].id == "pay:emp"


async def test_domestic_worker_gets_the_domestic_rule(chat: Chat):
    await onboard(chat, sector="domestic")
    await chat.say(SHORT)
    await chat.tap("pay:wc_ded:no")
    r = await chat.tap("pay:emp")
    letter = next(m for m in r if m.draft_title)
    assert "law on domestic workers" in letter.text and "Wage Protection System" not in letter.text


def test_unpaid_wages_pack_includes_the_employer_letter():
    from datetime import date

    from app.modules.tasks import pack as pk

    f = pk.PackFacts(name="Angie", employer="Al Noor", salary=5000, start=date(2024, 3, 1), log={"2026-10": "part"},
                     domestic=False, home_country="Kenya", sector="hospitality", received={"2026-10": 1000}, agreed=set())
    pdf = pk.build(f, date(2026, 11, 30), None, employer_letter="Subject: Request for my unpaid salary")
    assert pdf.startswith(b"%PDF") and len(pdf) > len(pk.build(f, date(2026, 11, 30), None))


async def test_letter_follow_up_fits_the_whatsapp_template(chat):
    """Outside the 24-hour window the follow-up goes through the reminder template, whose
    variable is cut to 60 characters: it must send the short version, not a cut sentence."""
    from datetime import date

    from app.db.models import User
    from app.db.session import sessionmaker
    from app.modules.reminders import store
    from app.security.crypto import encrypt

    async with sessionmaker()() as s:
        u = User(identity_hash="h-letter", channel="whatsapp", address_enc=encrypt("254700000777"),
                 consent_status="granted", step="ready", notifications_paused=0)
        s.add(u)
        await s.flush()
        await store.add(s, u.id, "wages_letter", date(2026, 12, 1), "Did your employer pay the salary you asked for in your letter? Long text")
        await s.commit()
        got = []

        async def send(r):
            got.append(r)
            return True

        assert await store.send_due(s, send, date(2026, 12, 1)) == 1
    params = got[0].template_params
    assert params == ["Has your employer paid the salary from your letter?"] and len(params[0]) <= 60
    assert "Did your employer pay" in got[0].text          # the full text when inside the window
