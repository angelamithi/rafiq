"""Judges' demo: a web chat on the same pipeline as WhatsApp, plus the impact page.

Security:
- Off unless DEMO_ENABLED=true. A shared access code (DEMO_ACCESS_CODE, given
  to judges) starts a session; wrong codes are rate-limited.
- The session id lives in an HttpOnly, Secure, SameSite=Strict cookie signed
  with HMAC, so it can't be forged or read by page scripts.
- Every message goes through the normal pipeline: rate limits, injection
  scan, orchestrator, agent allow-lists, output guard. The demo adds no
  shortcuts and no admin powers.
- Demo users are channel "web" and are removed by the normal retention job.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from app.channels.base import Incoming
from app.config import get_settings

log = logging.getLogger(__name__)

COOKIE = "rafiq_demo"
router = APIRouter()


class _Store:
    """Thin wrapper so tests can swap Redis for a fake."""

    def __init__(self) -> None:
        self._r: Any = None

    @property
    def r(self) -> Any:
        if self._r is None:
            from app.channels.web import _redis

            self._r = _redis()
        return self._r


_store = _Store()


def _sign(sid: str) -> str:
    key = get_settings().id_hash_pepper.encode()
    return hmac.new(key, f"demo:{sid}".encode(), hashlib.sha256).hexdigest()[:32]


def _valid(raw: str | None) -> str | None:
    sid, _, sig = (raw or "").partition(".")
    if not sid or not sig or len(sid) != 32 or not hmac.compare_digest(sig, _sign(sid)):
        return None
    return sid


def _session(request: Request) -> str:
    sid = _valid(request.cookies.get(COOKIE))
    if not sid:
        raise HTTPException(401, "Please enter the demo password")
    return sid


# The device cookie remembers which demo profile this browser used, so signing in
# again (after a logout, a closed tab or a server restart) continues as the same
# person instead of starting setup from scratch. It grants nothing on its own:
# the password is still needed. "Start as a new user" forgets it.
DEVICE = "rafiq_demo_device"
SESSION_AGE, DEVICE_AGE = 7 * 86400, 30 * 86400


def _cookie(resp: JSONResponse, name: str, sid: str, age: int) -> None:
    resp.set_cookie(name, f"{sid}.{_sign(sid)}", max_age=age, httponly=True, secure=get_settings().is_production,
                    samesite="strict", path="/demo")


def _enabled() -> None:
    if not get_settings().demo_enabled:
        raise HTTPException(404)


class Login(BaseModel):
    code: str = Field(max_length=100)


class Send(BaseModel):
    text: str | None = Field(default=None, max_length=4000)
    button_id: str | None = Field(default=None, max_length=64)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    file_b64: str | None = Field(default=None, max_length=4_100_000)


@router.get("/demo", response_class=HTMLResponse)
async def page() -> HTMLResponse:
    _enabled()
    from app.demo.page import PAGE

    return HTMLResponse(PAGE, headers={"Cache-Control": "no-store",
                                       "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                       "script-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"})


@router.post("/demo/api/login")
async def login(body: Login, request: Request) -> JSONResponse:
    _enabled()
    s = get_settings()
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()
    key = f"demo:login:{hashlib.sha256(ip.encode()).hexdigest()[:16]}"
    tries = await _store.r.incr(key)
    if tries == 1:
        await _store.r.expire(key, 3600)
    if tries > 20:
        raise HTTPException(429, "Too many tries. Try again in an hour.")
    if not s.demo_access_code or not hmac.compare_digest(body.code.strip(), s.demo_access_code):
        raise HTTPException(403, "That password isn't right")
    known = _valid(request.cookies.get(DEVICE))
    sid = known or secrets.token_hex(16)
    resp = JSONResponse({"ok": True, "returning": bool(known)})
    _cookie(resp, COOKIE, sid, SESSION_AGE)
    _cookie(resp, DEVICE, sid, DEVICE_AGE)
    return resp


@router.get("/demo/api/session")
async def session_state(request: Request) -> JSONResponse:
    """Lets the page skip the sign-in screen while the session is still valid."""
    _enabled()
    return JSONResponse({"signed_in": bool(_valid(request.cookies.get(COOKIE))),
                         "returning": bool(_valid(request.cookies.get(DEVICE)))},
                        headers={"Cache-Control": "no-store"})


class Logout(BaseModel):
    forget: bool = False


@router.post("/demo/api/logout")
async def logout(body: Logout) -> JSONResponse:
    _enabled()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path="/demo")
    if body.forget:                       # "Start as a new user": the next sign-in gets a fresh profile
        resp.delete_cookie(DEVICE, path="/demo")
    return resp


async def _wait(job, timeout: float = 90.0) -> None:  # type: ignore[no-untyped-def]
    """Wait until the worker has handled the message. The worker keeps no results
    (keep_result=0), so a finished job reads as "not found": that means done."""
    import asyncio
    import time

    from arq.jobs import JobStatus

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if await job.status() in (JobStatus.complete, JobStatus.not_found):
            return
        await asyncio.sleep(0.2)


async def _run(msg: Incoming) -> None:
    s = get_settings()
    if s.use_queue:
        from arq import create_pool

        from app.worker import _redis_settings

        pool = await create_pool(_redis_settings())
        try:
            job = await pool.enqueue_job("process_incoming", msg.model_dump(), _job_id=f"msg:web:{msg.message_id}")
            if job is not None:
                await _wait(job)
        finally:
            await pool.aclose()
    else:
        from app.worker import handle_inline

        await handle_inline(msg)


async def _agent_for(sid: str) -> str | None:
    from sqlalchemy import select

    from app.db import repo
    from app.db.models import AuditLog, User
    from app.db.session import sessionmaker

    async with sessionmaker()() as s:
        uid = (await s.execute(select(User.id).where(User.identity_hash == repo.hash_identity("web", sid)))).scalar()
        if not uid:
            return None
        return (await s.execute(select(AuditLog.detail).where(AuditLog.user_ref == uid, AuditLog.event == "handled_by")
                                .order_by(AuditLog.id.desc()).limit(1))).scalar()


@router.post("/demo/api/send")
async def send(body: Send, request: Request) -> JSONResponse:
    _enabled()
    sid = _session(request)
    mid = uuid.uuid4().hex
    if body.file_b64:
        try:
            data = base64.b64decode(body.file_b64, validate=True)
        except ValueError:
            raise HTTPException(400, "Bad file")
        from app.channels.web import MAX_UPLOAD, store_media
        from app.media.reader import sniff

        mime = sniff(data)
        if len(data) > MAX_UPLOAD or mime is None:
            raise HTTPException(400, "Send a photo (JPG/PNG) or PDF under 3 MB")
        await store_media(_store.r, mid, data)
        msg = Incoming(channel="web", external_id=sid, message_id=mid, kind="media",
                       media_type="document" if mime == "application/pdf" else "image", media_id=mid,
                       text=(body.text or "").strip()[:1000])     # a question typed with the file = its caption
    elif body.latitude is not None and body.longitude is not None:
        msg = Incoming(channel="web", external_id=sid, message_id=mid, kind="location",
                       latitude=round(body.latitude, 5), longitude=round(body.longitude, 5))
    elif body.button_id:
        msg = Incoming(channel="web", external_id=sid, message_id=mid, kind="button", button_id=body.button_id)
    elif body.text and body.text.strip():
        msg = Incoming(channel="web", external_id=sid, message_id=mid, text=body.text)
    else:
        raise HTTPException(400, "Empty message")
    await _run(msg)
    from app.channels.web import drain

    return JSONResponse({"replies": await drain(_store.r, sid), "agent": await _agent_for(sid)})


@router.get("/demo/api/impact")
async def impact(request: Request) -> JSONResponse:
    _enabled()
    _session(request)
    from app.db.session import sessionmaker
    from app.demo.impact import compute

    async with sessionmaker()() as s:
        all_time = await compute(s)
        last30 = await compute(s, 30)
    return JSONResponse({"all_time": all_time, "last_30_days": last30, "eval": await _eval_latest()})


# ---------------------------------------------------------------- evaluation: run it from the page
#
# The eval suite (evals/cases.py) runs in a separate process with its own throwaway
# database and no AI calls (offline mode), so it can never touch real users or the budget.
# One run at a time for the whole service, and a fresh run at most every EVAL_COOLDOWN
# seconds; in between, the last result is shown.

EVAL_LAST, EVAL_LOCK, EVAL_COOLDOWN, EVAL_TIMEOUT = "demo:eval:last", "demo:eval:running", 300, 150
ROOT = Path(__file__).resolve().parents[2]


def _bundled_eval() -> dict[str, Any] | None:
    try:
        data = json.loads((ROOT / "evals" / "report.json").read_text())
    except (OSError, ValueError):
        return None
    res = data.get("results", [])
    return {"passed": sum(r["passed"] for r in res), "total": len(res), "failed": [r["id"] for r in res if not r["passed"]],
            "mode": data.get("meta", {}).get("mode", "offline"), "ran_at": None, "seconds": None, "source": "bundled"}


async def _eval_latest() -> dict[str, Any] | None:
    raw = await _store.r.get(EVAL_LAST)
    if raw:
        return json.loads(raw)
    return _bundled_eval()


async def _run_eval_process() -> dict[str, Any]:
    out = Path(tempfile.mkdtemp(prefix="rafiq-evalrun-"))
    # Minimal environment: no tokens or keys from this server reach the eval process.
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "TZ")}
    env["PYTHONPATH"] = str(ROOT)
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(sys.executable, str(ROOT / "scripts" / "run_evals.py"), "--out", str(out),
                                                cwd=str(ROOT), env=env, stdout=asyncio.subprocess.DEVNULL,
                                                stderr=asyncio.subprocess.DEVNULL)
    try:
        await asyncio.wait_for(proc.wait(), EVAL_TIMEOUT)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(504, "The evaluation took too long. Please try again later.")
    try:
        data = json.loads((out / "report.json").read_text())
    except (OSError, ValueError):
        log.warning("Eval run produced no report (exit %s)", proc.returncode)
        raise HTTPException(500, "The evaluation couldn't finish. Please try again later.")
    finally:
        shutil.rmtree(out, ignore_errors=True)
    res = data.get("results", [])
    return {"passed": sum(r["passed"] for r in res), "total": len(res), "failed": [r["id"] for r in res if not r["passed"]],
            "mode": data.get("meta", {}).get("mode", "offline"), "seconds": round(time.monotonic() - started, 1),
            "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "live"}


@router.post("/demo/api/eval")
async def run_eval(request: Request) -> JSONResponse:
    _enabled()
    _session(request)
    last = await _store.r.get(EVAL_LAST)
    if last:
        prev = json.loads(last)
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(prev["ran_at"])).total_seconds()
        if age < EVAL_COOLDOWN:
            return JSONResponse({**prev, "recent": True})
    if not await _store.r.set(EVAL_LOCK, "1", ex=EVAL_TIMEOUT + 30, nx=True):
        raise HTTPException(409, "An evaluation is already running. Please try again in a minute.")
    try:
        result = await _run_eval_process()
        await _store.r.set(EVAL_LAST, json.dumps(result), ex=30 * 86400)
        return JSONResponse(result)
    finally:
        await _store.r.delete(EVAL_LOCK)
