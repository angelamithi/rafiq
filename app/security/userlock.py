"""One message at a time per person, in the order she sent them.

Several workers take messages from the queue at once. Without this, two quick
messages from the same person ("overtime calculator", then "1500") could be
handled side by side, or the second before the first, and her answers would
land on the wrong question.

How it works:
1. When a message arrives (webhook or demo), its id is added to the end of that
   person's line in Redis, *before* it goes on the job queue (`join_line`).
2. A worker that picks it up waits until the message is at the front of the
   line, then also takes a short lock, handles it, and removes it from the line.
3. Everything expires on its own. A message that is lost (worker crash) can hold
   the line for at most STALE_AFTER seconds before it is skipped, and no message
   ever waits more than WAIT_FOR seconds: after that it is handled anyway, because
   a late answer is better than none.

Messages that never joined a line (local runs without the queue) just take the lock.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

log = logging.getLogger(__name__)

LOCK_TTL = 70          # seconds; longer than the worker's 60 s job timeout
LINE_TTL = 86_400      # an idle person's line disappears after a day
WAIT_FOR = 45.0        # longest a message waits for the ones before it
STALE_AFTER = 30.0     # a front-of-line message not finished by then is skipped
POLL = 0.05


def _line(ident: str) -> str:
    return f"uline:{ident}"


def _has_lines(kv: Any) -> bool:
    return all(hasattr(kv, m) for m in ("rpush", "lrange", "lrem"))


async def join_line(kv: Any, ident: str, message_id: str) -> None:
    """Call when the message arrives, before it is put on the job queue."""
    if _has_lines(kv):
        await kv.rpush(_line(ident), message_id)
        await kv.expire(_line(ident), LINE_TTL)


async def leave_line(kv: Any, ident: str, message_id: str) -> None:
    """Undo join_line (e.g. the queue refused a duplicate)."""
    if _has_lines(kv):
        await kv.lrem(_line(ident), -1, message_id)


async def _wait_for_turn(kv: Any, ident: str, message_id: str, deadline: float) -> None:
    key = _line(ident)
    if message_id not in await kv.lrange(key, 0, -1):
        return                                   # not in a line: nothing to wait for
    head, head_since = None, time.monotonic()
    while time.monotonic() < deadline:
        line = await kv.lrange(key, 0, -1)
        if not line or line[0] == message_id or message_id not in line:
            return
        if line[0] != head:
            head, head_since = line[0], time.monotonic()
        elif time.monotonic() - head_since > STALE_AFTER:
            log.warning("skipping a message that held a person's line for %ss", STALE_AFTER)
            await kv.lrem(key, 1, head)
            head = None
            continue
        await asyncio.sleep(POLL)
    log.warning("waited %ss for earlier messages; handling this one anyway", WAIT_FOR)


@asynccontextmanager
async def user_lock(kv: Any, ident: str, message_id: str | None = None, *,
                    wait_for: float = WAIT_FOR) -> AsyncIterator[bool]:
    """Hold the person's turn while the block runs. Yields True if we got the lock."""
    deadline = time.monotonic() + wait_for
    in_line = bool(message_id) and _has_lines(kv)
    if in_line:
        await _wait_for_turn(kv, ident, message_id, deadline)  # type: ignore[arg-type]
    key = f"ulock:{ident}"
    token = secrets.token_hex(8)
    got = False
    while True:
        if await kv.set(key, token, ex=LOCK_TTL, nx=True):
            got = True
            break
        if time.monotonic() >= deadline:
            log.warning("user lock wait timed out; continuing without it")
            break
        await asyncio.sleep(POLL)
    try:
        yield got
    finally:
        if in_line:
            await kv.lrem(_line(ident), 1, message_id)
        if got and await kv.get(key) == token:     # never release someone else's lock
            await kv.delete(key)
