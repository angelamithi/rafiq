"""Messages from one person are handled one at a time, in order; other people aren't held up."""
import asyncio

import pytest

from app.security.ratelimit import MemoryKV
from app.security.userlock import user_lock


@pytest.mark.asyncio
async def test_same_user_runs_one_at_a_time_in_order():
    kv = MemoryKV()
    events: list[str] = []

    async def job(name: str, delay: float, start_after: float) -> None:
        await asyncio.sleep(start_after)
        async with user_lock(kv, "u1"):
            events.append(f"{name}-start")
            await asyncio.sleep(delay)
            events.append(f"{name}-end")

    await asyncio.gather(job("first", 0.15, 0), job("second", 0.01, 0.02))
    assert events == ["first-start", "first-end", "second-start", "second-end"]


@pytest.mark.asyncio
async def test_different_users_run_side_by_side():
    kv = MemoryKV()
    events: list[str] = []

    async def job(ident: str) -> None:
        async with user_lock(kv, ident):
            events.append(f"{ident}-start")
            await asyncio.sleep(0.05)
            events.append(f"{ident}-end")

    await asyncio.gather(job("a"), job("b"))
    assert events[:2] == ["a-start", "b-start"]


@pytest.mark.asyncio
async def test_lock_released_after_error_and_not_stuck():
    kv = MemoryKV()
    with pytest.raises(RuntimeError):
        async with user_lock(kv, "u1"):
            raise RuntimeError("boom")
    assert await kv.get("ulock:u1") is None


@pytest.mark.asyncio
async def test_gives_up_waiting_rather_than_dropping_the_message():
    kv = MemoryKV()
    await kv.set("ulock:u1", "someone-else", ex=60)
    async with user_lock(kv, "u1", wait_for=0.1) as got:
        assert got is False
    assert await kv.get("ulock:u1") == "someone-else"   # not ours, so not released


@pytest.mark.asyncio
async def test_two_quick_messages_through_the_full_pipeline(chat):
    """Two messages sent at the same moment both get answered, and the user's state isn't corrupted."""
    from tests.conftest import onboard

    await onboard(chat)
    r1, r2 = await asyncio.gather(chat.say("menu"), chat.say("help"))
    assert r1 and r2
    r3 = await chat.say("menu")
    assert r3


@pytest.mark.asyncio
async def test_line_keeps_arrival_order_even_if_workers_start_in_reverse():
    """Three messages join the line in order; workers pick them up last-first. They still run first-first."""
    from app.security.userlock import join_line

    kv = MemoryKV()
    for mid in ("m1", "m2", "m3"):
        await join_line(kv, "u1", mid)
    done: list[str] = []

    async def worker(mid: str, start_after: float) -> None:
        await asyncio.sleep(start_after)
        async with user_lock(kv, "u1", mid):
            await asyncio.sleep(0.02)
            done.append(mid)

    await asyncio.gather(worker("m3", 0), worker("m2", 0.01), worker("m1", 0.03))
    assert done == ["m1", "m2", "m3"]
    assert await kv.lrange("uline:u1", 0, -1) == []


@pytest.mark.asyncio
async def test_lost_message_does_not_block_the_line_forever(monkeypatch):
    from app.security import userlock

    monkeypatch.setattr(userlock, "STALE_AFTER", 0.1)
    kv = MemoryKV()
    await userlock.join_line(kv, "u1", "lost")      # its worker crashed and never runs
    await userlock.join_line(kv, "u1", "next")
    async with user_lock(kv, "u1", "next", wait_for=2) as got:
        assert got
    assert await kv.lrange("uline:u1", 0, -1) == []


@pytest.mark.asyncio
async def test_duplicate_leaves_the_line():
    from app.security.userlock import join_line, leave_line

    kv = MemoryKV()
    await join_line(kv, "u1", "a")
    await join_line(kv, "u1", "a")      # webhook retry
    await leave_line(kv, "u1", "a")     # queue refused the duplicate
    assert await kv.lrange("uline:u1", 0, -1) == ["a"]


def test_eval_consistency_counts_flaky_cases_as_failed():
    from evals.harness import Result, combine, consistency

    run1 = [Result("a", "complete", None, None, True), Result("b", "complete", None, None, True)]
    run2 = [Result("a", "complete", None, None, True), Result("b", "complete", None, None, False, ["missing 'x'"])]
    merged = combine([run1, run2])
    assert [r.passed for r in merged] == [True, False]
    assert merged[1].runs_passed == 1 and merged[1].problems == ["run 2: missing 'x'"]
    assert consistency(merged) == (1, 2)
