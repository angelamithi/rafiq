"""'Is the above offer genuine or a scam?': answer about the offer she just sent.

After an offer check, Rafiq remembers a short summary for 24 hours (in the cache,
never the database): risk level, warning-sign titles, employer, job, salary.
A follow-up question about "the above / this / that offer" gets a direct answer
instead of "paste the offer". Rafiq can never *prove* an offer is genuine, so it
says what it found and exactly how to confirm it.

Rules only, no AI.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.channels.base import Button, Outgoing
from app.i18n import S, t
from app.modules.job_safety.sources import agency_check_for

KEY = "offercheck:{uid}"

_REF = re.compile(r"\b(above|this|that|the|my|same|attached|previous|last|sent|shared)\b", re.I)
_OFFERW = re.compile(r"\b(offer|job offer|offer letter|letter|document|pdf|recruiter|agency|company)\b", re.I)
_ASK = re.compile(r"\b(genuine|real|legit\w*|scam\w*|fake|fraud\w*|safe|trust\w*|valid|authentic|accept)\b", re.I)

STRINGS: dict[str, dict[str, str]] = {
    "vd_low": {"en": (
        "🧐 *Is it genuine?*\nI can't prove an offer is real, but the one you sent{what} shows *no common scam signs* 🟢.\n\n"
        "*How to confirm it before you accept*\n"
        "1. Ask for the *official MOHRE offer letter*. A real UAE employer must give you one to sign before your work permit. "
        "Ask for its transaction number and check it on the MOHRE website or app: https://www.mohre.gov.ae\n"
        "2. Check the company exists: call it on a number from its *official website*, not the one in the message.\n"
        "3. {agency}\n"
        "4. *Never pay* for a visa, a job or \"processing\". In the UAE the employer pays these costs.\n\n"
        "If anyone asks you for money or your original passport, treat it as a scam and tell me.")},
    "vd_risky": {"en": (
        "🧐 *Is it genuine?*\nThe offer you sent{what} has *warning signs* {icon}:\n{flags}\n\n"
        "Treat it as a *likely scam* until it's proven real. Don't pay anything and don't send your original passport.\n\n"
        "*To check it*\n"
        "1. Ask for the *official MOHRE offer letter* and its transaction number, and check it on the MOHRE website or app: "
        "https://www.mohre.gov.ae\n"
        "2. Call the company on a number from its *official website*, not the one in the message.\n"
        "3. {agency}")},
    "vd_agency": {"en": "Check the recruitment agency is licensed: {name}: {link}"},
    "vd_agency_generic": {"en": "Check the recruitment agency is licensed with your country's labour ministry."},
    "vd_none": {"en": "I don't have an offer from you in the last 24 hours. Send it here (photo, PDF or the text) and I'll check it."},
}
S.update(STRINGS)


def asks_about_previous_offer(text: str) -> bool:
    s = text or ""
    return len(s) <= 250 and bool(_ASK.search(s)) and bool(_OFFERW.search(s)) and bool(_REF.search(s))


async def remember(kv: Any, user_id: str, *, risk: str, flags: list[str], employer: str | None, job: str | None,
                   salary: int | None) -> None:
    if kv is not None:
        await kv.set(KEY.format(uid=user_id), json.dumps({"risk": risk, "flags": flags[:6], "employer": employer,
                                                          "job": job, "salary": salary}), ex=86400)


async def recall(kv: Any, user_id: str) -> dict | None:
    if kv is None:
        return None
    raw = await kv.get(KEY.format(uid=user_id))
    try:
        d = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("risk") else None


def answer(d: dict, home_country: str | None, lang: str | None) -> list[Outgoing]:
    bits = [b for b in (d.get("employer"), d.get("job"), f"AED {int(d['salary']):,}" if d.get("salary") else None) if b]
    what = f" ({', '.join(bits)})" if bits else ""
    a = agency_check_for(home_country)
    agency = t("vd_agency", lang, name=a[0], link=a[1]) if a else t("vd_agency_generic", lang)
    buttons = [Button(id="job:questions", title=t("btn_questions", lang)), Button(id="job:agency", title=t("btn_check_agency", lang)),
               Button(id="job:check", title=t("btn_check_another", lang))]
    if d["risk"] == "low":
        return [Outgoing(text=t("vd_low", lang, what=what, agency=agency), buttons=buttons)]
    icon = "🔴" if d["risk"] == "high" else "🟠"
    flags = "\n".join(f"• {f}" for f in d.get("flags") or []) or "• (see the check above)"
    return [Outgoing(text=t("vd_risky", lang, what=what, icon=icon, flags=flags, agency=agency), buttons=buttons)]
