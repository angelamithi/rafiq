"""The pilot success metric counts workers who reached a real result, not menu browsing."""
from tests.conftest import Chat, onboard


async def test_wage_check_and_draft_count_as_results(chat):
    from app.db.session import sessionmaker
    from app.ops.pilot import compute

    await onboard(chat)
    await chat.say("menu")
    async with sessionmaker()() as s:
        before = await compute(s, days=30)
    assert before["workers_with_result"] == 0 and before["active_workers"] >= 1

    await chat.say("My employer was supposed to pay me AED 1,800, but I only received AED 1,000. What can I do?")
    await chat.tap("pay:wc_ded:no")
    r = await chat.tap("pay:emp")
    assert "AED 1,800" in Chat.text_of(r)
    async with sessionmaker()() as s:
        after = await compute(s, days=30)
    assert after["workers_with_result"] == 1
    assert "Wage check result" in after["by_kind"]
    assert "Letter or complaint drafted" in after["by_kind"]
    assert after["median_minutes_to_first_result"] is not None


async def test_deleted_users_drop_out_of_the_metric(chat):
    from app.db.session import sessionmaker
    from app.ops.pilot import compute

    await onboard(chat)
    await chat.say("my offer letter reads 7000 aed while my contract salary is 4000")
    async with sessionmaker()() as s:
        assert (await compute(s, days=30))["workers_with_result"] == 1
    r = await chat.say("delete my data")
    confirm = [b for b in Chat.ids_of(r) if b.startswith("delete:yes:")]
    await chat.tap(confirm[0])
    async with sessionmaker()() as s:
        assert (await compute(s, days=30))["workers_with_result"] == 0
