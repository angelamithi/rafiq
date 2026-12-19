"""Workers don't always write full sentences. These 15 messages, exactly as written, must each reach the
right help WITHOUT the AI (rules only), so they still work when the AI is off or over its daily limit."""
import pytest

from tests.conftest import Chat, onboard

CASES = [
    ("pls help me my boss not paying.", "Late salary"),
    ("i work 10 hours no extra money.", "Overtime calculator"),
    ("my salary gone where?", "Late salary"),
    ("madam take my passport.", "isn't allowed to keep your passport"),
    ("am tired of this company.", "allowed to leave your job"),
    ("they say if i complain they cancel my visa.", "Threats"),
    ("boss say go home no salary.", "still owe you"),
    ("i came for driver job now am doing cleaning.", "contract substitution"),
    ("my money is not correct.", "Wage check"),
    ("can u help me please am suffering.", "I'm here, and I'll help you"),
    ("I dont no what to do.", "I'm here, and I'll help you"),
    ("my company is cheating me.", "I'm here, and I'll help you"),
    ("they are saying sign this paper but i dont understand.", "Don't sign anything you don't understand"),
    ("salary 1500 promised 2200 why?", "AED 700"),
    ("help me i want leave this job.", "allowed to leave your job"),
]


@pytest.mark.parametrize("message,expected", CASES)
async def test_plain_words_reach_the_right_help(chat, message, expected):
    await onboard(chat)
    r = await chat.say(message)
    text = Chat.text_of(r)
    assert expected in text, text[:200]
    assert "didn't understand" not in text


@pytest.mark.parametrize("message", [
    "my employer told me to sign a new contract",   # a statement, not distress: goes elsewhere, not the 'sign' alarm
    "my boss is good", "i want to change my name", "my passport expires next month", "can my employer cancel my visa",
])
def test_plain_rules_dont_over_catch(message):
    from app.agent.graph import topic_from_text
    from app.modules.protection.node import single_sign
    assert topic_from_text(message) not in ("sign_paper", "leave_job", "sent_home")
    assert single_sign(message) != "threats"
