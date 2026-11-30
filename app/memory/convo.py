"""24-hour conversation memory, so Rafiq can follow a conversation like a person would.

What is kept: her last messages and Rafiq's replies (up to MAX_TURNS), so that "the
above offer", "it", "what I told you earlier" make sense. Rules:
- Encrypted (same key as the database fields) and kept in the cache only, never in
  the database, with a 24-hour expiry that restarts at each message. After 24 hours of
  silence it is gone automatically.
- Phone numbers, emails, ID/passport/card numbers are masked before saving.
- Files and voice notes are never kept: only "[sent a PDF]" etc.
- Deleted at once by "forget this chat" or "delete my data".
- Used only as background for the AI that picks the topic (wrapped as untrusted data);
  answers still come from Rafiq's checked rules.
"""

from __future__ import annotations

import json
from typing import Any

from app.security.crypto import decrypt, encrypt
from app.security.pii import mask

TTL = 24 * 3600
MAX_TURNS = 20           # one turn = her message + Rafiq's reply
MAX_CHARS = 600
KEY = "convo:{uid}"
RELATED = ("lastoffer:{uid}", "offercheck:{uid}")     # other 24-hour notes about her chat


def _clip(s: str) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= MAX_CHARS else s[: MAX_CHARS - 1] + "…"


async def recent(kv: Any, user_id: str, turns: int = MAX_TURNS) -> list[dict[str, str]]:
    if kv is None:
        return []
    raw = await kv.get(KEY.format(uid=user_id))
    try:
        data = json.loads(decrypt(raw) or "[]") if raw else []
    except (TypeError, ValueError):
        return []
    return [t for t in data if isinstance(t, dict)][-turns:]


async def add_turn(kv: Any, user_id: str, said: str, replies: list[str]) -> None:
    if kv is None or not (said or replies):
        return
    turns = await recent(kv, user_id)
    turns.append({"u": _clip(mask(said)), "r": _clip(mask(" / ".join(r for r in replies if r)))})
    await kv.set(KEY.format(uid=user_id), encrypt(json.dumps(turns[-MAX_TURNS:])) or "", ex=TTL)


async def forget(kv: Any, user_id: str) -> None:
    if kv is None:
        return
    for k in (KEY, *RELATED):
        await kv.delete(k.format(uid=user_id))


def as_context(turns: list[dict[str, str]], last: int = 6) -> str:
    """The last few turns as plain lines, for the AI that picks the topic."""
    lines = []
    for t in turns[-last:]:
        if t.get("u"):
            lines.append(f"Worker: {t['u'][:300]}")
        if t.get("r"):
            lines.append(f"Rafiq: {t['r'][:300]}")
    return "\n".join(lines)


def label_for(msg: Any) -> str:
    """What she 'said', for the memory: her words, or a short note for taps and files."""
    if msg.kind == "text":
        return msg.text or ""
    if msg.kind == "button":
        return f"[tapped: {msg.button_id}]"
    if msg.kind == "media":
        what = {"document": "a PDF", "image": "a photo", "audio": "a voice note"}.get(msg.media_type or "", "a file")
        return f"[sent {what}]" + (f" {msg.text}" if msg.text else "")
    if msg.kind == "location":
        return "[shared a location]"
    return ""
