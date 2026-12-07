"""Five simulated tester personas (not real people), written as a worker would type,
with typos and their own phrasing. Each must reach the right help without the AI."""
import pytest

from tests.conftest import Chat


async def _setup(c: Chat, name: str, sector: str, country: str) -> None:
    for k, v in (("say", "hi"), ("tap", "consent:yes"), ("say", name), ("tap", f"sector:{sector}"),
                 ("tap", f"country:{country}"), ("tap", "salary:skip"), ("tap", "summary:ok")):
        await (c.say(v) if k == "say" else c.tap(v))


@pytest.mark.asyncio
async def test_amina_short_salary_in_her_own_words(kv):
    c = Chat(kv, phone="254700000901")
    await _setup(c, "Amina", "hospitality", "Kenya")
    r = await c.say("hi rafiq my company pay me 1000 this month but they promised 1800. what can i do")
    assert "Wage check" in Chat.text_of(r)
    await c.tap("pay:wc_ded:no")
    letter = Chat.text_of(await c.tap("pay:emp"))
    assert "AED 1,800" in letter and "AED 800 is still unpaid" in letter


@pytest.mark.asyncio
async def test_ravi_overtime_with_a_typo(kv):
    c = Chat(kv, phone="254700000902")
    await _setup(c, "Ravi", "construction", "India")
    assert "Overtime calculator" in Chat.text_of(await c.say("overtym calculater"))
    await c.say("1400")
    await c.say("3 hours every day for 26 days")
    await c.tap("pay:q:0")
    assert "Overtime estimate" in Chat.text_of(await c.tap("pay:q:0"))


@pytest.mark.asyncio
async def test_grace_passport_kept(kv):
    c = Chat(kv, phone="254700000903")
    await _setup(c, "Grace", "domestic", "Uganda")
    r = await c.say("madam keeps my passport and says she will not give it")
    assert "isn't allowed to keep your passport" in Chat.text_of(r)
    assert "company name" in Chat.text_of(await c.tap("task:form:passport"))


@pytest.mark.asyncio
async def test_joseph_fake_offer(kv):
    c = Chat(kv, phone="254700000904")
    await _setup(c, "Joseph", "hospitality", "Kenya")
    r = await c.say("Is this job real? Hotel job in Dubai, salary AED 3000, pay KES 50,000 visa fee to agent before "
                    "travel by mpesa, come on visit visa, send your passport copy")
    assert "High risk" in Chat.text_of(r)


@pytest.mark.asyncio
async def test_fatima_contract_switch_then_menu(kv):
    c = Chat(kv, phone="254700000905")
    await _setup(c, "Fatima", "retail", "India")
    r = await c.say("my offer letter said 7000 aed but the contract they gave me in dubai says 4000. what should i do")
    assert "AED 3,000 a month" in Chat.text_of(r)
    assert "What would you like to do?" in Chat.text_of(await c.say("can i go back to main menu"))


@pytest.mark.parametrize("text", ["Amina Wanjiru", "Al Noor LLC", "HR Manager", "yes", "Grace"])
def test_typo_matching_leaves_ordinary_words_alone(text):
    from app.agent.graph import fuzzy_command

    assert fuzzy_command(text) is None
