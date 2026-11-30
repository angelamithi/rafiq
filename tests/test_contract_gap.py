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
    assert "Contract substitution" in r[0].text and "task:contract" in chat.ids_of(r)     # no numbers: the steps
    r = await chat.say("my offer said 7000, why is my contract different?")
    assert "offer 7000, contract 4000" in r[0].text                                      # one number: ask for the other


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


# ------------------------------------------------------------------ follow-ups about the offer she sent, and captions

from tests.test_documents import loader_for, text_pdf  # noqa: E402

GOOD_OFFER = ("GULF HORIZON SERVICES LLC. Employment offer for the position of Customer Service Representative in Dubai. "
              "Monthly salary: AED 7,000. Working hours: 8 hours per day, 6 days a week. Annual leave: 30 days. "
              "Contract length: 2 years. Accommodation provided by the employer. Employment visa and work permit "
              "are arranged and paid for by the employer.")


async def test_is_the_above_offer_genuine_is_answered_not_asked_again(chat: Chat):
    chat.media_loader = loader_for(text_pdf(GOOD_OFFER))
    await onboard(chat)
    await chat.media("document")
    r = await chat.say("check for me the above job offer and tell me if its genuine or its scam")
    text = r[0].text
    assert "Is it genuine?" in text and "no common scam signs" in text and "MOHRE offer letter" in text
    assert "Never pay" in text and "Paste the job offer" not in text


async def test_same_answer_when_the_ai_picks_the_job_topic(chat: Chat):
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    chat.media_loader = loader_for(text_pdf(GOOD_OFFER))
    await onboard(chat)
    await chat.media("document")
    chat.intent_model = GenericFakeChatModel(messages=iter([AIMessage(content="job_check")] * 3))
    r = await chat.say("can u tell me more about it pls, worried")
    assert "Is it genuine?" in r[0].text or "Paste" not in r[0].text


async def test_risky_offer_follow_up_lists_the_warning_signs(chat: Chat):
    from tests.test_documents import SCAM_TEXT

    chat.media_loader = loader_for(text_pdf(SCAM_TEXT))
    await onboard(chat)
    await chat.media("document")
    r = await chat.say("is this offer legit?")
    assert "warning signs" in r[0].text and "likely scam" in r[0].text and "They ask you to pay fees" in r[0].text


async def test_no_offer_yet_asks_for_it(chat: Chat):
    await onboard(chat)
    r = await chat.say("is the above offer genuine?")
    assert "Send it here" in r[0].text


async def test_offer_sent_with_a_question_as_caption(chat: Chat):
    chat.media_loader = loader_for(text_pdf(GOOD_OFFER))
    await onboard(chat)
    r = await chat.media("document", caption="is this offer genuine or a scam?")
    text = chat.text_of(r)
    assert "I read your PDF" in text and "Is it genuine?" in text


async def test_contract_photo_with_the_offer_amount_as_caption(chat: Chat):
    contract = "EMPLOYMENT CONTRACT. Employer: Gulf Horizon Services LLC. Job title: Customer Service Representative. Basic salary: AED 4,000 per month."
    chat.media_loader = loader_for(text_pdf(contract))
    await onboard(chat)
    r = await chat.media("document", caption="my offer letter said 7000, is this contract ok?")
    text = chat.text_of(r)
    assert "Your contract pays less than your offer" in text and "AED 3,000 a month" in text


async def test_contract_photo_compared_with_the_offer_checked_today(chat: Chat):
    contract = "EMPLOYMENT CONTRACT. Job title: Customer Service Representative. Basic salary: AED 4,000 per month."
    await onboard(chat)
    chat.media_loader = loader_for(text_pdf(GOOD_OFFER))
    await chat.media("document")
    chat.media_loader = loader_for(text_pdf(contract))
    r = await chat.media("document", caption="and this is the contract they gave me")
    assert "AED 7,000" in chat.text_of(r) and "AED 4,000" in chat.text_of(r)


# ------------------------------------------------------------------ what to do, filing in writing, leaving the check

CONTRACT_4000 = "EMPLOYMENT CONTRACT. Job title: Customer Service Representative. Basic salary: AED 5,000 per month."


async def test_shield_result_offers_a_prefilled_written_complaint(chat: Chat):
    await onboard(chat)
    await chat.say(OFFER)
    await chat.tap("task:contract")
    await chat.tap("task:contract_last")
    r = await chat.say(CONTRACT_4000)
    text = chat.text_of(r)
    assert "written complaint" in text and "attach both" in text and "pay:c:contract" in chat.ids_of(r)
    r = await chat.tap("pay:c:contract")
    draft = next(m for m in r if m.draft_title)
    assert "AED 7,000" in draft.text and "AED 5,000" in draft.text and "Attached: my signed job offer" in draft.text


async def test_what_should_i_do_about_substitution_gets_the_steps(chat: Chat):
    await onboard(chat)
    r = await chat.say("so what should i do if its contract substictuion")
    text = chat.text_of(r)
    assert "Contract substitution" in text and "written complaint" in text and "attach both documents" in text
    assert "Step 1: send a photo" not in text


async def test_steps_use_her_numbers_once_known(chat: Chat):
    await onboard(chat)
    await chat.say(ASKED)                                   # offer 7000, contract 4000
    r = await chat.say("what can i do about contract substitution?")
    assert "AED 3,000 a month" in chat.text_of(r)


async def test_lets_go_back_to_main_menu_leaves_the_contract_check(chat: Chat):
    await onboard(chat)
    await chat.say(OFFER)
    await chat.tap("task:contract")
    await chat.tap("task:contract_last")
    r = await chat.say("lets go back to main menu")
    assert "pay:wc" in chat.ids_of(r) and "couldn't find the salary" not in chat.text_of(r)
