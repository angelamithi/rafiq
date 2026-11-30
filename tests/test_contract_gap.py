"""'My offer says 7000 but my contract says 4000': understood and answered, wherever she asks it."""

from __future__ import annotations

import pytest

from app.modules.job_safety.rules import looks_like_offer
from app.modules.tasks import mismatch as mm
from tests.conftest import Chat, onboard
from tests.test_guardian import events

ASKED = "bu the issue is my offer letter reads 7000 aed while my contract salary is 4000"
OFFER = ("GULF HORIZON SERVICES LLC. Employment offer. Position: Customer Service Representative. Monthly salary: AED 7,000 "
         "(seven thousand UAE dirhams). Working hours as stated in the final employment contract and applicable law. "
         "Accommodation and annual leave as agreed. Visa and work permit provided by the employer.")


@pytest.mark.parametrize("text,offer,contract", [
    (ASKED, 7000, 4000),
    ("my contract says 4,000 but the offer was 7000", 7000, 4000),
    ("my offer said 5000, why is my contract only 3500?", 5000, 3500),
    ("is my contract ok? the offer said 2000", 2000, None),
])
def test_detects_her_question_and_the_amounts(text, offer, contract):
    assert mm.looks_like_mismatch(text) and not looks_like_offer(text)
    assert mm.amounts(text) == (offer, contract)


def test_a_pasted_offer_is_still_an_offer():
    assert looks_like_offer(OFFER) and not mm.looks_like_mismatch(OFFER)


async def test_answers_the_question_right_after_an_offer_check(chat: Chat):
    await onboard(chat)
    await chat.say(OFFER)                                    # checked as an offer (the earlier step in her chat)
    r = await chat.say(ASKED)
    text = " ".join(m.text for m in r)
    assert "Your contract pays less than your offer" in text and "AED 3,000 a month" in text and "AED 36,000 a year" in text
    assert "contract substitution" in text and "Don't sign" in text and "80084" in text
    assert "looks like a job offer" not in text and "No common warning signs" not in text
    assert {"task:contract", "pay:c:contract", "case:legal"} <= set(chat.ids_of(r))
    assert await events("contract_gap")


async def test_uses_the_offer_she_just_checked_when_only_the_contract_amount_is_given(chat: Chat):
    await onboard(chat)
    await chat.say(OFFER)
    r = await chat.say("but my contract only says 4000, what can I do?")
    assert "AED 7,000" in r[0].text and "AED 4,000" in r[0].text


async def test_complaint_is_prefilled_with_both_amounts(chat: Chat):
    await onboard(chat)
    await chat.say(ASKED)
    r = await chat.tap("pay:c:contract")
    draft = next(m for m in r if m.draft_title)
    assert "AED 7,000 a month" in draft.text and "AED 4,000 a month" in draft.text and "AED 3,000 less" in draft.text


async def test_contract_shield_reuses_the_offer_checked_today(chat: Chat):
    await onboard(chat)
    await chat.say(OFFER)
    r = await chat.tap("task:contract")
    assert "AED 7,000" in r[-1].text and "task:contract_last" in chat.ids_of(r)
    r = await chat.tap("task:contract_last")
    assert "Step 2" in r[0].text
    r = await chat.say("Employment contract. Job title: Customer Service Representative. Basic salary: AED 4,000 per month.")
    assert "worse than the offer" in " ".join(m.text for m in r)


async def test_same_or_better_contract(chat: Chat):
    await onboard(chat)
    r = await chat.say("my offer says 4000 and my contract says 4500, is that ok?")
    assert "same as or more than the offer" in r[0].text


async def test_asks_for_amounts_when_missing(chat: Chat):
    await onboard(chat)
    r = await chat.say("my contract is different from my offer, what should I do?")
    assert "offer 7000, contract 4000" in r[0].text and "task:contract" in chat.ids_of(r)


async def test_works_even_in_the_middle_of_another_question(chat: Chat):
    await onboard(chat)
    await chat.say("overtime calculator")                  # mid-question
    r = await chat.say(ASKED)
    assert "Your contract pays less than your offer" in r[0].text


@pytest.mark.parametrize("text", ["my contract says 4000 but I only got 2000 this month",
                                  "my contract salary is 1800 but they paid me 1000"])
def test_pay_received_is_a_wage_check_not_a_contract_question(text):
    assert not mm.looks_like_mismatch(text)


async def test_a_question_mid_task_goes_to_the_right_topic(chat: Chat):
    """She's in the overtime calculator but asks something else: the AI picks the topic instead of 'wrong answer'."""
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    await onboard(chat)
    await chat.say("overtime calculator")
    chat.intent_model = GenericFakeChatModel(messages=iter([AIMessage(content="legal_aid")] * 3))
    r = await chat.say("how can I get a free lawyer?")
    assert "80084" in " ".join(m.text for m in r) and "Question 1 of 4" not in r[0].text
