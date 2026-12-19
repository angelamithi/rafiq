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

        from app.worker import _redis_settings, enqueue

        pool = await create_pool(_redis_settings())
        try:
            job = await enqueue(msg, pool)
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
    from app.ops.report import compute as ops_compute

    async with sessionmaker()() as s:
        ops = await ops_compute(s, days=30)
    ev = await _eval_latest()
    if ev:
        ev = {k: v for k, v in ev.items() if k != "results"}
    p = ops["prices"]
    costs = {"window_days": 30, **{k: ops["window"][k] for k in ("tasks", "tasks_with_ai", "rules_only_tasks", "cost_usd",
                                                                   "cost_per_task_usd", "cost_per_ai_task_usd", "avg_ms",
                                                                   "error_rate")},
             "daily_budget_usd": ops["today"]["budget_usd"], "model": p["model"].split(":")[-1],
             "price_in": p["input_per_million_usd"], "price_out": p["output_per_million_usd"],
             "by_agent": [a for a in ops["by_agent"] if a["agent"] not in ("none",)][:8],
             "loaded": ops["fully_loaded"]}
    scale = None
    raw = await _store.r.get("ops:loadtest:last")       # written by scripts/load_test.py
    if raw:
        try:
            x = json.loads(raw)
            scale = {k: x.get(k) for k in ("ran_at", "users", "messages", "msgs_per_s", "median_s", "p95_s", "max_s",
                                           "error_rate", "workers")}
        except ValueError:
            scale = None
    sim = None
    raw = await _store.r.get("ops:simusers:last")       # written by scripts/simulate_users.py
    if raw:
        try:
            x = json.loads(raw)
            sim = {k: x.get(k) for k in ("ran_at", "personas", "reached", "median_turns", "stuck_replies", "rows")}
        except ValueError:
            sim = None
    return JSONResponse({"all_time": all_time, "last_30_days": last30, "eval": ev, "costs": costs, "scale": scale,
                         "pilot": ops.get("pilot"), "sim": sim})


@router.get("/demo/api/tests", response_class=HTMLResponse)
async def test_report(request: Request) -> HTMLResponse:
    """Every evaluation case with its result: what was asked, which agent was expected and which answered."""
    _enabled()
    _session(request)
    import html as h

    ev = await _eval_latest() or {}
    try:
        from evals.cases import CASES
        first = {c.id: (c.steps[0][1] if c.steps else "", ", ".join(c.tags), c.note) for c in CASES}
    except Exception:  # noqa: BLE001
        first = {}
    rows = ""
    for r in ev.get("results", []):
        said, tags, note = first.get(r["id"], ("", "", ""))
        ok = "✅ Passed" if r["passed"] else "❌ " + h.escape("; ".join(r.get("problems") or [])[:200])
        if (r.get("runs") or 1) > 1:
            ok += f"<div class=m>{int(r.get('runs_passed') or 0)} of {int(r['runs'])} runs</div>"
        rows += (f"<tr><td><b>{h.escape(r['id'])}</b><div class=m>{h.escape(tags)}</div></td><td>{h.escape(said[:160])}</td>"
                 f"<td>{h.escape(r.get('kind') or '')}</td><td>{h.escape(str(r.get('agent_expected') or ''))} → "
                 f"{h.escape(str(r.get('agent_got') or ''))}</td><td>{ok}</td></tr>")
    when = ("Run live " + h.escape(ev.get("ran_at") or "")) if ev.get("source") == "live" else "Latest release"
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Rafiq · test results</title><style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;padding:24px;background:#f3f6f5;color:#10201c}}
h1{{font-size:22px;margin:0 0 4px}} p{{color:#5d6e69;margin:0 0 16px;font-size:14px;max-width:900px}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e1e8e6;font-size:13px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #eef2f1;vertical-align:top}} th{{background:#fafafa}}
.m{{color:#5d6e69;font-size:11.5px}} .s{{font-size:26px;font-weight:700;color:#04534e}}</style></head><body>
<h1>Rafiq evaluation: every test case</h1>
<div class=s>{ev.get('passed', 0)} / {ev.get('total', 0)} passed</div>
<p>{when}. Each case is a labelled conversation run through the full agent (security checks, routing, the specialist that
answers, the output guard), on a separate test database with no real users. "Agent" shows which specialist was expected
and which one answered. Cases include attacks (prompt injection, jailbreaks, data-leak attempts), which pass when Rafiq refuses.</p>
<table><thead><tr><th>Case</th><th>What the tester said first</th><th>Type</th><th>Agent (expected → got)</th><th>Result</th></tr></thead>
<tbody>{rows or '<tr><td colspan=5>No results yet. Run the evaluation from the Impact tab.</td></tr>'}</tbody></table></body></html>"""
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})


# ---------------------------------------------------------------- evaluation: run it from the page
#
# The eval suite (evals/cases.py) runs in a separate process with its own throwaway
# database and no AI calls (offline mode), so it can never touch real users or the budget.
# One run at a time for the whole service, and a fresh run at most every EVAL_COOLDOWN
# seconds; in between, the last result is shown.

EVAL_LAST, EVAL_LOCK, EVAL_COOLDOWN, EVAL_TIMEOUT = "demo:eval:last", "demo:eval:running", 300, 240
EVAL_REPEAT = 3   # every case is run this many times; it only passes if it passed every time
ROOT = Path(__file__).resolve().parents[2]


def _bundled_eval() -> dict[str, Any] | None:
    try:
        data = json.loads((ROOT / "evals" / "report.json").read_text())
    except (OSError, ValueError):
        return None
    res = data.get("results", [])
    return {"passed": sum(r["passed"] for r in res), "total": len(res), "failed": [r["id"] for r in res if not r["passed"]],
            "mode": data.get("meta", {}).get("mode", "offline"), "ran_at": None, "seconds": None, "source": "bundled",
            **_consistency(data), "results": _compact(res)}


def _consistency(data: dict[str, Any]) -> dict[str, Any]:
    """How many cases gave the same outcome in every repeated run."""
    res = data.get("results", [])
    runs = int(data.get("meta", {}).get("runs", 1) or 1)
    same = sum(r.get("runs_passed", int(r["passed"])) in (0, r.get("runs", 1)) for r in res)
    return {"runs": runs, "consistent": same}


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
                                                "--repeat", str(EVAL_REPEAT),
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
            "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "live",
            **_consistency(data), "results": _compact(res)}


def _compact(res: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keep = ("id", "kind", "passed", "agent_expected", "agent_got", "ms", "problems", "runs", "runs_passed")
    return [{k: r.get(k) for k in keep} for r in res]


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
