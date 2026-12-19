"""/ops: the team's page for cost per task, the daily AI budget, errors and fallbacks.

Security:
- Off (404) unless OPS_PASSWORD is set.
- HTTP Basic auth (user "ops"), compared in constant time. The password never
  goes in the URL, so it can't end up in access logs.
- Failed logins are limited per IP (20 an hour).
- Shows totals only: no user ids, phone numbers, names or message text exist
  in these tables to show.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.config import get_settings

router = APIRouter()
_basic = HTTPBasic(auto_error=False)
_fails: dict[str, list[float]] = {}
MAX_FAILS, WINDOW = 20, 3600.0


def _ip(request: Request) -> str:
    raw = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0].strip()
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


async def _authorize(request: Request) -> None:
    s = get_settings()
    if not s.ops_password:
        raise HTTPException(404)
    ip, now = _ip(request), time.monotonic()
    recent = [t for t in _fails.get(ip, []) if now - t < WINDOW]
    _fails[ip] = recent
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, "Too many tries. Try again later.")
    creds: HTTPBasicCredentials | None = await _basic(request)
    ok = bool(creds) and hmac.compare_digest(creds.username.encode(), b"ops") \
        and hmac.compare_digest(creds.password.encode(), s.ops_password.encode())
    if not ok:
        if creds:
            recent.append(now)
        raise HTTPException(401, "Login required", headers={"WWW-Authenticate": 'Basic realm="Rafiq ops"'})


async def _data() -> dict[str, Any]:
    from app.db.session import sessionmaker
    from app.ops.report import compute

    async with sessionmaker()() as session:
        return await compute(session)


@router.get("/ops/api/summary")
async def summary(request: Request) -> JSONResponse:
    await _authorize(request)
    return JSONResponse(await _data(), headers={"Cache-Control": "no-store"})


def _money(v: float) -> str:
    return f"${v:,.4f}" if v < 1 else f"${v:,.2f}"


def _table(rows: list[dict[str, Any]], cols: list[tuple[str, str]]) -> str:
    if not rows:
        return "<p class='muted'>No data yet.</p>"
    head = "".join(f"<th>{html.escape(label)}</th>" for _, label in cols)
    body = ""
    for r in rows:
        cells = ""
        for key, _ in cols:
            v = r.get(key)
            text = _money(v) if key.endswith("usd") and isinstance(v, (int, float)) else f"{v:,}" if isinstance(v, int) else str(v)
            cells += f"<td>{html.escape(text)}</td>"
        body += f"<tr>{cells}</tr>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


@router.get("/ops", response_class=HTMLResponse)
async def page(request: Request) -> HTMLResponse:
    await _authorize(request)
    d = await _data()
    t, w = d["today"], d["window"]
    mode = ("<span class='bad'>Rules-only mode: today's AI budget is used up</span>" if t["rules_only_mode"]
            else "<span class='good'>AI on</span>")
    tiles = [
        ("Tasks today", f"{t['tasks']:,}"),
        ("Cost per task", _money(t["cost_per_task_usd"])),
        ("Cost per AI task", _money(t["cost_per_ai_task_usd"])),
        ("AI spend today", f"{_money(t['spent_usd'])} of {_money(t['budget_usd'])} ({t['budget_used']:.0%})"),
        ("Answered by rules only", f"{t['rules_only_tasks']:,}"),
        ("Fallbacks to rules", f"{t['fallbacks']:,}"),
        ("Errors", f"{t['errors']:,} ({t['error_rate']:.1%})"),
        ("Average time", f"{t['avg_ms']:,} ms"),
    ]
    tiles_html = "".join(f"<div class='tile'><div class='k'>{html.escape(k)}</div><div class='v'>{html.escape(v)}</div></div>"
                         for k, v in tiles)
    p = d["prices"]
    body = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Rafiq ops</title><style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;padding:20px;background:#f6f7f9;color:#1d2433}}
h1{{font-size:20px;margin:0 0 4px}} h2{{font-size:15px;margin:28px 0 8px}} .muted{{color:#6b7280;font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin-top:14px}}
.tile{{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:12px}}
.k{{font-size:12px;color:#6b7280}} .v{{font-size:18px;font-weight:600;margin-top:4px}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid #e5e7eb;border-radius:10px;overflow:hidden;font-size:13px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #f0f1f3}} th{{background:#fafafa;font-weight:600}}
.good{{color:#047857;font-weight:600}} .bad{{color:#b91c1c;font-weight:600}}
</style></head><body>
<h1>Rafiq ops</h1><div class="muted">{mode} · totals only, no personal data · day = UTC</div>
<div class="grid">{tiles_html}</div>
<h2>Last {w['days']} days</h2>
<div class="muted">{w['tasks']:,} tasks · {_money(w['cost_usd'])} total · {_money(w['cost_per_task_usd'])} per task ·
{w['errors']:,} errors · {w['fallbacks']:,} fallbacks</div>
{_table(d['by_day'], [('day', 'Day'), ('tasks', 'Tasks'), ('cost_usd', 'AI cost'), ('errors', 'Errors')])}
<h2>Cost per successful task, fully loaded (last {d['fully_loaded']['days']} days)</h2>
<div class="muted">{d['fully_loaded']['successful_tasks']:,} of {d['fully_loaded']['tasks']:,} tasks succeeded
({d['fully_loaded']['success_rate']:.0%}) · total {_money(d['fully_loaded']['total_usd'])} ·
<b>{_money(d['fully_loaded']['per_successful_task_usd']) if d['fully_loaded']['per_successful_task_usd'] is not None else '–'} per successful task</b> ·
at 1,000 tasks/month {_money(d['fully_loaded']['at_1000_tasks_usd'])} · at 10,000 {_money(d['fully_loaded']['at_10000_tasks_usd'])}</div>
{_table(d['fully_loaded']['lines'], [('name', 'Cost line'), ('usd', 'USD'), ('basis', 'Measured or estimate')])}
<h2>Pilot success metric (last {d['pilot']['days']} days)</h2>
<div class="muted">{html.escape(d['pilot']['metric'])}: <b>{d['pilot']['workers_with_result']:,} of {d['pilot']['active_workers']:,}</b>
active workers · {d['pilot']['results']:,} results · median {d['pilot']['median_minutes_to_first_result'] if d['pilot']['median_minutes_to_first_result'] is not None else '–'} min from a new worker's first message to her first result</div>
{_table([{'kind': k, 'count': v} for k, v in d['pilot']['by_kind'].items()], [('kind', 'Result'), ('count', 'Count')])}
<h2>By agent</h2>
{_table(d['by_agent'], [('agent', 'Agent'), ('tasks', 'Tasks'), ('cost_usd', 'AI cost'), ('cost_per_task_usd', 'Per task')])}
<h2>By AI use</h2>
{_table(d['by_model_use'], [('purpose', 'Use'), ('calls', 'Calls'), ('tokens_in', 'Tokens in'),
                            ('tokens_out', 'Tokens out'), ('cost_usd', 'Cost'), ('failed', 'Failed')])}
<p class="muted">Prices: {html.escape(p['model'])} at ${p['input_per_million_usd']}/M input and
${p['output_per_million_usd']}/M output tokens (set in .env). JSON: /ops/api/summary</p>
</body></html>"""
    return HTMLResponse(body, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})
