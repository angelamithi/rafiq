"""One serious sign on its own gets a calm answer and 'are you safe?', not 'I didn't understand'."""
import pytest

from tests.conftest import Chat, onboard

CASES = [
    ("my employer took my passport", "passport", "task:form:passport"),
    ("madam keeps my passport", "passport", "task:form:passport"),
    ("my sponsor is holding my passport", "passport", "task:form:passport"),
    ("my boss hit me", "crime", "pro:help"),
    ("my employer took my phone", "phone", "pro:help"),
    ("they don't give us food", "food", "pro:help"),
    ("i can't leave until i pay the agency", "recruitment fees", "pro:help"),
    ("they won't let me quit", "resign", "pro:help"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,word,button", CASES)
async def test_single_sign_answered(chat, text, word, button):
    await onboard(chat)
    r = await chat.say(text)
    body = Chat.text_of(r)
    assert "didn't understand" not in body
    assert word in body.lower() and "safe right now" in body.lower()
    assert {"pro:danger", "pro:safe", button} <= set(Chat.ids_of(r))


@pytest.mark.asyncio
async def test_passport_answer_leads_to_the_letter(chat):
    await onboard(chat)
    await chat.say("my employer took my passport")
    r = await chat.tap("task:form:passport")
    assert "didn't understand" not in Chat.text_of(r)


@pytest.mark.asyncio
async def test_two_signs_still_get_the_full_warning(chat):
    await onboard(chat)
    r = await chat.say("my boss took my passport and hit me")
    assert "warning sign" in Chat.text_of(r)


@pytest.mark.asyncio
async def test_job_offer_mentioning_passport_is_not_hijacked(chat):
    await onboard(chat)
    r = await chat.say("Hotel job in Dubai, salary AED 3000, pay KES 50,000 visa fee to agent before travel, "
                       "come on visit visa, send your passport copy")
    assert "safe right now" not in Chat.text_of(r).lower()
