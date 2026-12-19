"""Guided questions for the pay calculators: one question at a time, with tap answers.

Instead of "send 4 numbers in this order", Rafiq asks each thing it needs, offers
the common answers as buttons, reuses what it already knows (her saved salary),
and understands everyday answers ("none", "2 hours a day for 22 days",
"3 years and 6 months"). Power users can still send everything in one message.

Flows:
- ot: overtime   basic -> hours -> night -> rest
- wc: wage check agreed -> got
- gr: gratuity   basic -> years

Rules only, no AI. Answers are kept in the encrypted toolkit until the result,
then cleared.
"""

from __future__ import annotations

import re
from typing import Any

from app.channels.base import Button, Outgoing
from app.db import repo
from app.i18n import S, t
from app.modules.pay import amounts as am

FLOWS: dict[str, list[str]] = {"ot": ["basic", "hours", "night", "rest"], "wc": ["agreed", "got"], "gr": ["basic", "years"]}
KEY = "pay_q"
MAX_HOURS, MAX_REST, MAX_YEARS = 400, 31, 60

STRINGS: dict[str, dict[str, str]] = {
    "q_step": {"en": "_Question {i} of {n}_"},
    # overtime
    "q_ot_intro": {"en": (
        "⏱️ *Overtime calculator*\nThe law: overtime pays your hourly wage *+25%*, or *+50%* between 10pm and 4am; "
        "a rest day worked pays the day's wage *+50%* (or another day off).\n\n"
        "I'll ask {n} quick questions about *one month* and work it out for you.")},
    "q_ot_basic": {"en": "What is your *basic* monthly salary in AED?\nIt's on your contract or payslip, without allowances like housing or transport, so it's usually lower than your total pay."},
    "q_ot_basic_saved": {"en": "Is *AED {v}* your *basic* salary (without allowances)?\nTap yes, or type your basic salary."},
    "q_ot_hours": {"en": "How many *extra hours* did you work that month, *outside* 10pm–4am?\nTap an answer or type a number. Not sure? Type it per day, e.g. *2 x 22* (2 hours a day on 22 days)."},
    "q_ot_night": {"en": "How many extra hours were *between 10pm and 4am*? These pay more."},
    "q_ot_rest": {"en": "Did you work on your *rest day* without getting another day off instead? How many days?"},
    # wage check
    "q_wc_intro": {"en": "🔎 *Wage check*\nTwo quick questions and I'll show you if anything may be owed."},
    "q_wc_agreed": {"en": "How much salary does your *contract* say you should get each month (AED)?"},
    "q_wc_agreed_saved": {"en": "Your saved contract salary is *AED {v}* a month. Is that right?\nTap yes, or type the correct amount."},
    "q_wc_got": {"en": "How much did you *actually receive* for {month} (AED)? Type the amount, or tap if you got nothing."},
    # gratuity
    "q_gr_intro": {"en": (
        "🧾 *End-of-service pay (gratuity)*\nAfter at least *1 year* with the same employer: *21 days'* basic salary for each "
        "of the first 5 years, *30 days'* for each year after that (part years count; total capped at 2 years' pay).\n\n"
        "🧮 Let's estimate yours: {n} quick questions.")},
    "q_gr_basic": {"en": "What is your *basic* monthly salary in AED (without allowances)?"},
    "q_gr_basic_saved": {"en": "Is *AED {v}* your *basic* salary (without allowances)?\nTap yes, or type your basic salary."},
    "q_gr_years": {"en": "How long have you worked for this employer? e.g. *3*, *3.5* or *3 years 6 months*."},
    "q_gr_years_saved": {"en": "From the start date you gave me, you've worked there about *{v} years*. Is that right?\nTap yes, or type the years."},
    "btn_q_yes_years": {"en": "Yes, {v} years"},
    # answers and errors
    "q_bad_amount": {"en": "Please type just the amount in AED, for example *1500*."},
    "q_bad_hours": {"en": "Please type a number of hours, like *20*, or per day like *2 x 22*. Tap *None* if there weren't any."},
    "q_bad_days": {"en": "Please type a number of days from 0 to 31, or tap an answer."},
    "q_bad_years": {"en": "Please type the years, like *3* or *3 years 6 months*."},
    "q_nothing_to_calc": {"en": "You didn't work any overtime or rest days that month, so there's nothing extra to calculate. 👍"},
    "btn_q_yes_v": {"en": "Yes, AED {v}"},
    "btn_q_none": {"en": "None"},
    "btn_q_nothing": {"en": "Nothing at all"},
    "btn_q_about_h": {"en": "About {v} hours"},
    "btn_q_days": {"en": "{v} day"},
    "btn_q_days_pl": {"en": "{v} days"},
    "btn_q_years": {"en": "{v} years"},
    "btn_q_year": {"en": "{v} year"},
}
S.update(STRINGS)

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_NONE = re.compile(r"^\s*(none|no|nothing|zero|nil|not any|didn'?t|did not|0)\b", re.I)
_PER_DAY = re.compile(r"(\d+(?:\.\d+)?)\s*(?:h(?:ou)?rs?)?\s*(?:x|×|\*|a day|per day|each day|daily|every day)\D{0,25}?(\d+(?:\.\d+)?)", re.I)
_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:years?|yrs?)", re.I)
_MONTHS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:months?|mths?)", re.I)


# ---------------------------------------------------------------- parsing everyday answers

def parse_hours(text: str) -> float | None:
    s = text or ""
    if _NONE.search(s):
        return 0.0
    m = _PER_DAY.search(s)
    if m:
        v = float(m.group(1)) * float(m.group(2))
    else:
        nums = [float(n.replace(",", "")) for n in _NUM.findall(s)]
        if len(nums) != 1:
            return None
        v = nums[0]
    return v if 0 <= v <= MAX_HOURS else None


def parse_days(text: str) -> float | None:
    s = text or ""
    if _NONE.search(s):
        return 0.0
    nums = [float(n) for n in _NUM.findall(s)]
    return nums[0] if len(nums) == 1 and 0 <= nums[0] <= MAX_REST else None


def parse_years(text: str) -> float | None:
    s = text or ""
    y, mo = _YEARS.search(s), _MONTHS.search(s)
    if y or mo:
        v = (float(y.group(1)) if y else 0) + (float(mo.group(1)) / 12 if mo else 0)
    else:
        nums = [float(n) for n in _NUM.findall(s)]
        if len(nums) != 1:
            return None
        v = nums[0]
    return round(v, 2) if 0 <= v <= MAX_YEARS else None


def parse_salary(text: str) -> int | None:
    v = am.parse_amount(text)
    return v if v is not None and am.MIN_SALARY <= v <= am.MAX_SALARY else None


def parse_got(text: str) -> int | None:
    if _NONE.search(text or ""):
        return 0
    v = am.parse_amount(text)
    return v if v is not None and 0 <= v <= am.MAX_SALARY else None


# ---------------------------------------------------------------- state

def state(user: Any) -> dict:
    d = repo.toolkit(user).get(KEY)
    return d if isinstance(d, dict) and d.get("flow") in FLOWS else {}


def active(user: Any) -> bool:
    return bool(user.step.startswith(("pay:ot:", "pay:wc:", "pay:gr:")) and state(user))


def _save(user: Any, d: dict | None) -> None:
    repo.update_toolkit(user, **{KEY: d or None})


def clear(user: Any) -> None:
    _save(user, None)
    if user.step.startswith(("pay:ot:", "pay:wc:", "pay:gr:")):
        user.step = "ready"


def _y(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _years_since_start(user: Any) -> float | None:
    from datetime import date

    raw = repo.toolkit(user).get("job_start")
    try:
        start = date.fromisoformat(raw) if raw else None
    except ValueError:
        return None
    if not start:
        return None
    yrs = round((date.today() - start).days / 365.25, 1)
    return yrs if 0 <= yrs <= MAX_YEARS else None


def _saved_basic(user: Any) -> int | None:
    tk = repo.toolkit(user)
    v = tk.get("basic_salary") or am.contract_salary(user)
    return int(v) if v else None


# ---------------------------------------------------------------- questions

def _question(user: Any, flow: str, field: str, lang: str | None, extra: dict) -> Outgoing:
    fields = FLOWS[flow]
    i = fields.index(field) + 1
    head = t("q_step", lang, i=i, n=len(fields))
    buttons: list[Button] = []
    if field in ("basic", "agreed"):
        saved = _saved_basic(user) if field == "basic" else am.contract_salary(user)
        if saved:
            body = t(f"q_{flow}_{field}_saved", lang, v=f"{saved:,}")
            buttons = [Button(id=f"pay:q:{saved}", title=t("btn_q_yes_v", lang, v=f"{saved:,}")[:20])]
        else:
            body = t(f"q_{flow}_{field}", lang)
    elif field in ("hours", "night"):
        body = t(f"q_ot_{field}", lang)
        opts = (10, 20) if field == "hours" else (4, 8)
        buttons = [Button(id="pay:q:0", title=t("btn_q_none", lang)),
                   *[Button(id=f"pay:q:{v}", title=t("btn_q_about_h", lang, v=v)[:20]) for v in opts]]
    elif field == "rest":
        body = t("q_ot_rest", lang)
        buttons = [Button(id="pay:q:0", title=t("btn_q_none", lang)), Button(id="pay:q:1", title=t("btn_q_days", lang, v=1)),
                   Button(id="pay:q:2", title=t("btn_q_days_pl", lang, v=2))]
    elif field == "got":
        body = t("q_wc_got", lang, month=extra.get("month_label", ""))
        buttons = [Button(id="pay:q:0", title=t("btn_q_nothing", lang))]
    else:  # years
        body = t("q_gr_years", lang)
        buttons = [Button(id="pay:q:1", title=t("btn_q_year", lang, v=1)), Button(id="pay:q:3", title=t("btn_q_years", lang, v=3)),
                   Button(id="pay:q:5", title=t("btn_q_years", lang, v=5))]
        if (yrs := _years_since_start(user)) is not None:        # she told Rafiq her start date before
            body = t("q_gr_years_saved", lang, start=extra.get("start_label") or "", v=_y(yrs))
            buttons = [Button(id=f"pay:q:{_y(yrs)}", title=t("btn_q_yes_years", lang, v=_y(yrs))[:20])]
    return Outgoing(text=f"{head}\n{body}", buttons=buttons)


def start(user: Any, flow: str, lang: str | None, extra: dict | None = None,
          known: dict | None = None) -> list[Outgoing]:
    extra = extra or {}
    first = FLOWS[flow][0]
    _save(user, {"flow": flow, "answers": dict(known or {}), "extra": extra})
    user.step = f"pay:{flow}:{first}"
    q = _question(user, flow, first, lang, extra)
    return [Outgoing(text=t(f"q_{flow}_intro", lang, n=len(FLOWS[flow])) + "\n\n" + q.text, buttons=q.buttons)]


def answer(user: Any, raw: str, lang: str | None) -> tuple[list[Outgoing], dict | None]:
    """Take one answer. Returns (messages, None) to keep asking, or ([], finished state) when done."""
    d = state(user)
    flow = d["flow"]
    field = user.step.rsplit(":", 1)[-1]
    if field not in FLOWS[flow]:
        field = FLOWS[flow][0]
    parser, err = {
        "basic": (parse_salary, "q_bad_amount"), "agreed": (parse_salary, "q_bad_amount"), "got": (parse_got, "q_bad_amount"),
        "hours": (parse_hours, "q_bad_hours"), "night": (parse_hours, "q_bad_hours"), "rest": (parse_days, "q_bad_days"),
        "years": (parse_years, "q_bad_years"),
    }[field]
    v = parser(raw)
    if v is None:
        q = _question(user, flow, field, lang, d.get("extra", {}))
        return [Outgoing(text=t(err, lang), buttons=q.buttons)], None
    d["answers"][field] = v
    if field == "basic":
        repo.update_toolkit(user, basic_salary=int(v))       # reuse next time (overtime, gratuity)
    fields = FLOWS[flow]
    nxt = fields.index(field) + 1
    while nxt < len(fields) and fields[nxt] in d["answers"]:   # already told us (e.g. "I worked 3 years")
        nxt += 1
    if nxt < len(fields):
        _save(user, d)
        user.step = f"pay:{flow}:{fields[nxt]}"
        return [_question(user, flow, fields[nxt], lang, d.get("extra", {}))], None
    clear(user)
    return [], d
