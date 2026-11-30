"""Guided calculators: one question at a time, tap answers, saved salary reused, everyday answers understood."""

from __future__ import annotations

from app.modules.pay import guided as g
from tests.conftest import Chat, onboard
from tests.test_guardian import events


def test_everyday_answers_are_understood():
    assert g.parse_hours("none") == 0 and g.parse_hours("20") == 20
    assert g.parse_hours("2 x 22") == 44 and g.parse_hours("2 hours a day for 22 days") == 44
    assert g.parse_hours("about 2 per day 20 days") == 40 and g.parse_hours("lots") is None
    assert g.parse_hours("900") is None                                      # not a month of overtime
    assert g.parse_years("3 years 6 months") == 3.5 and g.parse_years("18 months") == 1.5 and g.parse_years("4") == 4
    assert g.parse_days("no") == 0 and g.parse_days("2") == 2 and g.parse_days("40") is None
    assert g.parse_got("nothing") == 0 and g.parse_got("1,000") == 1000
    assert g.parse_salary("about 50") is None and g.parse_salary("1500") == 1500


async def test_overtime_asks_one_question_at_a_time(chat: Chat):
    await onboard(chat)                                    # no salary saved
    r = await chat.say("overtime calculator")
    assert "Question 1 of 4" in r[0].text and "*basic*" in r[0].text
    r = await chat.say("1500")
    assert "Question 2 of 4" in r[0].text and {"pay:q:0", "pay:q:10", "pay:q:20"} <= set(chat.ids_of(r))
    r = await chat.say("lots")                             # not understood: explained, same buttons
    assert "number of hours" in r[0].text and "pay:q:0" in chat.ids_of(r)
    r = await chat.tap("pay:q:20")
    assert "Question 3 of 4" in r[0].text and "10pm and 4am" in r[0].text
    r = await chat.say("4")
    assert "Question 4 of 4" in r[0].text and "rest day" in r[0].text
    r = await chat.tap("pay:q:1")
    text = r[0].text.replace(",", "")
    assert "1500 ÷ 30 ÷ 8 = *AED 6.25*" in text and "AED 268.75" in text
    assert "AED 268.75" in r[1].text.replace(",", "") and "pay:c:hours" in chat.ids_of(r)
    assert await events("overtime_estimate")


async def test_overtime_reuses_saved_basic_and_per_day_hours(chat: Chat):
    await onboard(chat, salary="2400")
    r = await chat.tap("pay:ot")
    assert "AED 2,400" in r[0].text and "pay:q:2400" in chat.ids_of(r)
    await chat.tap("pay:q:2400")
    await chat.say("2 hours a day for 20 days")            # = 40 hours
    await chat.tap("pay:q:0")
    r = await chat.tap("pay:q:0")
    assert "40 extra hours" in r[0].text and "AED 500" in r[0].text      # 2400/240 = 10/h × 1.25 × 40


async def test_overtime_one_message_still_works(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")
    r = await chat.say("1500 20 4 1")
    assert "AED 268.75" in r[0].text.replace(",", "")


async def test_no_overtime_is_said_kindly(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")
    await chat.say("1500")
    for _ in range(3):
        r = await chat.tap("pay:q:0")
    assert "nothing extra to calculate" in r[0].text


async def test_menu_escapes_a_question(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")
    r = await chat.say("menu")
    assert "pay:wc" in chat.ids_of(r)


async def test_wage_check_button_asks_both_amounts_in_turn(chat: Chat):
    await onboard(chat, salary="1800")
    r = await chat.tap("pay:wc")
    assert "Question 1 of 2" in r[0].text and "AED 1,800" in r[0].text and "pay:q:1800" in chat.ids_of(r)
    r = await chat.tap("pay:q:1800")
    assert "Question 2 of 2" in r[0].text and "pay:q:0" in chat.ids_of(r)
    r = await chat.say("1000")
    assert "Potential shortfall: *AED 800*" in r[0].text and "pay:wc_ded:no" in chat.ids_of(r)


async def test_wage_check_nothing_received(chat: Chat):
    await onboard(chat)
    await chat.tap("pay:wc")
    await chat.say("2000")
    r = await chat.tap("pay:q:0")
    assert "Potential shortfall: *AED 2,000*" in r[0].text


async def test_gratuity_guided(chat: Chat):
    await onboard(chat)
    r = await chat.say("gratuity")
    assert "Question 1 of 2" in r[0].text
    await chat.say("3000")
    r = await chat.say("3 years 6 months")
    assert "3.5" in r[0].text and "AED" in r[0].text


async def test_hours_complaint_is_prefilled_from_the_overtime_result(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")
    await chat.say("1500")
    await chat.tap("pay:q:20")
    await chat.say("4")
    r = await chat.tap("pay:q:1")
    r = await chat.tap("pay:c:hours")
    draft = next(m for m in r if m.draft_title)
    assert "24 overtime hours" in draft.text and "4 hours between 10pm and 4am" in draft.text
    assert "1 rest day" in draft.text and "AED 268.75" in draft.text.replace(",", "")
    assert "[number] hours a day and [number] days a week" not in draft.text


async def test_gratuity_result_offers_a_prefilled_final_dues_complaint(chat: Chat):
    await onboard(chat)
    await chat.say("gratuity")
    await chat.say("3000")
    r = await chat.say("4")
    assert "pay:c:final" in chat.ids_of(r)
    r = await chat.tap("pay:c:final")
    draft = next(m for m in r if m.draft_title)
    assert "about 4 years" in draft.text and "AED 3,000" in draft.text and "AED 8,400" in draft.text   # 3000/30 × 84


async def test_my_data_shows_the_saved_calculations(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")
    await chat.say("1500 20 4 1")
    r = await chat.say("my data")
    assert "268.75" in " ".join(m.text for m in r)


async def test_gratuity_uses_the_saved_job_start(chat: Chat):
    from datetime import date, timedelta

    from app.db import repo
    from tests.conftest import set_profile  # noqa: F401  (same session helpers)

    await onboard(chat)
    from app.db.models import User
    from app.db.session import sessionmaker
    from sqlalchemy import select

    async with sessionmaker()() as s:
        u = (await s.execute(select(User))).scalars().first()
        await s.refresh(u, ["toolkit"])
        repo.update_toolkit(u, job_start=(date.today() - timedelta(days=int(365.25 * 4))).isoformat())
        await s.commit()
    await chat.say("gratuity")
    r = await chat.say("3000")
    assert "about *4 years*" in r[0].text and "pay:q:4" in chat.ids_of(r)
    r = await chat.tap("pay:q:4")
    assert "AED 8,400" in r[0].text
