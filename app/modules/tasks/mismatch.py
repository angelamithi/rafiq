"""'My offer letter says 7000 but my contract says 4000': answer the question directly.

When a worker *tells* Rafiq that the contract differs from the offer (instead of
sending both documents), Rafiq should understand the question and answer it:
show the gap, name it (contract substitution), and say what to do. It uses the
amounts in her message; if she only gives the contract amount, it uses the offer
she checked in the last 24 hours (kept briefly in the cache, never in the database).

Rules only, no AI.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.i18n import S, t

_OFFER = re.compile(r"\b(offer(?:\s+letter)?|offered|promised|advert\w*|job\s+ad|recruiter\s+said|agent\s+said)\b", re.I)
_CONTRACT = re.compile(r"\b(contract|mohre\s+contract|labou?r\s+contract)\b", re.I)
_AMOUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{3,6})(?:\.\d+)?(?!\d)")
_FIRST_PERSON = re.compile(r"\b(i|i'm|im|my|me|mine)\b", re.I)
_COMPARE = re.compile(r"\b(but|while|whereas|however|different|differs|less|lower|lesser|reduced|changed|only|"
                      r"instead|not the same|doesn'?t match|does not match|why|what (?:can|should|do) i|is (?:this|that|it) (?:ok|legal|allowed))\b|\?",
                      re.I)
LAST_OFFER_KEY = "lastoffer:{uid}"
MIN_SALARY, MAX_SALARY = 300, 200_000

STRINGS: dict[str, dict[str, str]] = {
    "gap_worse": {"en": (
        "⛔ *Your contract pays less than your offer*\n"
        "• Offer: AED {offer} a month\n"
        "• Contract: AED {contract} a month\n"
        "• Difference: *AED {diff} a month* (AED {year} a year)\n\n"
        "This is called *contract substitution*: being promised one salary, then given a contract with less. "
        "It's against UAE law. The contract registered with MOHRE should match the offer you accepted.")},
    "gap_steps": {"en": (
        "*What to do*\n"
        "1. *Don't sign* the lower contract under pressure. You can ask for time, and ask for a contract that matches the offer.\n"
        "2. *Keep both*: the signed offer letter and the contract (photos are fine).\n"
        "3. *Not in the UAE yet?* Don't travel until it's fixed. Tell the agency, and report it to your country's labour office{home}.\n"
        "4. *In the UAE?* File a *written complaint* with MOHRE: in the MOHRE app or website, or at a Tawseel centre. "
        "Choose \"contract different from the job offer\" and *attach both documents*. A phone call alone isn't a complaint. "
        "For free advice first, call *80084*.\n\n"
        "I can draft the complaint with these numbers for you to copy into the form.")},
    "gap_file": {"en": (
        "*Next step:* file a *written complaint* with MOHRE (app, website or a Tawseel centre) and *attach both the offer "
        "and the contract*. I can draft the complaint text for you, with these numbers. For free advice first, call *80084*.")},
    "job_switch": {"en": (
        "🔍 Being hired for one job and then made to do a different one is a form of *contract substitution*. "
        "Your job title is written in your MOHRE job offer, your contract and your work permit. Your employer shouldn't "
        "move you to a very different job without your agreement.\n\n"
        "*What to do*\n"
        "1. *Check your job title* in the MOHRE app (your work permit and contract). Does it say driver or cleaner?\n"
        "2. *Keep proof*: the offer or messages that promised the driver job, and anything showing what you do now.\n"
        "3. *Don't sign* a new contract with a different job or lower pay under pressure.\n"
        "4. *File a written complaint* with MOHRE (app, website or a Tawseel centre). Choose \"contract different from the job offer\" "
        "and attach your proof. For free advice first, call *80084*.\n\n"
        "If your salary is also lower than promised, tell me both amounts (for example *offer 3000, now 1500*) and I'll work out what you're owed.\n\n"
        "This is guidance, not legal advice.")},
    "gap_what_is": {"en": (
        "🔍 *Contract substitution* is when you're promised one job or salary (in the offer you signed), then asked to "
        "sign a contract with worse terms. In the UAE the contract must match the job offer you signed, so this is not allowed.")},
    "gap_same": {"en": (
        "✅ The contract pays the same as or more than the offer (offer AED {offer}, contract AED {contract} a month). "
        "Still check the other terms: job title, hours, days off, leave and contract length. "
        "I can compare the two documents line by line for you.")},
    "gap_need": {"en": (
        "I can check that for you. What *monthly salary* does each one say? For example: "
        "*offer 7000, contract 4000*. Or send me both documents and I'll compare them line by line.")},
    "gap_home_ke": {"en": " (in Kenya: the National Employment Authority, NEA)"},
    "btn_gap_compare": {"en": "Compare documents"},
    "btn_gap_complaint": {"en": "Draft complaint"},
    "btn_gap_legal": {"en": "Free legal help"},
}
S.update(STRINGS)


_RECEIVED = re.compile(r"\b(got|get|received?|paid|pays? me|was given|gave me|sent me|salary came|in my account)\b", re.I)


def looks_like_mismatch(text: str) -> bool:
    """Her own words about an offer and a contract that don't match (not a pasted document).
    Without the word "offer" ("but my contract only says 4000") it still counts, as long as it isn't
    about pay she received (that's a wage check); the offer then comes from the one she checked today."""
    s = text or ""
    if len(s) > 400 or not _CONTRACT.search(s) or not _FIRST_PERSON.search(s):
        return False
    if _OFFER.search(s):
        return bool(_COMPARE.search(s) or len(_amounts_after(s)) >= 2)
    return bool(_amounts_after(s)) and bool(_COMPARE.search(s)) and not _RECEIVED.search(s)


def _amounts_after(s: str) -> list[tuple[int, int]]:
    out = []
    for m in _AMOUNT.finditer(s):
        v = int(m.group(1).replace(",", ""))
        is_year = 1990 <= v <= 2100 and re.search(r"\b(in|since|year|of|from|until|till)\s*$", s[max(0, m.start() - 12):m.start()], re.I)
        if MIN_SALARY <= v <= MAX_SALARY and not is_year:
            out.append((m.start(), v))
    return out


def amounts(text: str) -> tuple[int | None, int | None]:
    """(offer, contract): each amount goes to the nearest preceding mention of offer or contract."""
    s = text or ""
    marks = sorted([(m.start(), "offer") for m in _OFFER.finditer(s)] + [(m.start(), "contract") for m in _CONTRACT.finditer(s)])
    offer = contract = None
    for pos, v in _amounts_after(s):
        before = [k for p, k in marks if p < pos]
        kind = before[-1] if before else (marks[0][1] if marks else None)
        if kind == "offer" and offer is None:
            offer = v
        elif kind == "contract" and contract is None:
            contract = v
    return offer, contract


async def remember_offer(kv: Any, user_id: str, salary: int | None, job: str | None) -> None:
    if kv is not None and salary:
        await kv.set(LAST_OFFER_KEY.format(uid=user_id), json.dumps({"salary": salary, "job": job}), ex=86400)


async def last_offer(kv: Any, user_id: str) -> dict | None:
    if kv is None:
        return None
    raw = await kv.get(LAST_OFFER_KEY.format(uid=user_id))
    try:
        d = json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("salary") else None


def gap_messages(user: Any, offer: int, contract: int, lang: str | None) -> list:
    """The answer to 'my offer says X but my contract says Y' (also used for a captioned photo)."""
    from app.channels.base import Button, Outgoing
    from app.db import repo

    compare = Button(id="task:contract", title=t("btn_gap_compare", lang))
    if contract >= offer:
        return [Outgoing(text=t("gap_same", lang, offer=f"{offer:,}", contract=f"{contract:,}"),
                         buttons=[compare, Button(id="menu:main", title=t("btn_menu", lang))])]
    repo.update_toolkit(user, contract_gap={"offer": offer, "contract": contract})    # pre-fills the complaint
    home = t("gap_home_ke", lang) if (user.home_country or "").lower() in ("kenya", "ke") else ""
    return [Outgoing(text=t("gap_worse", lang, offer=f"{offer:,}", contract=f"{contract:,}", diff=f"{offer - contract:,}",
                            year=f"{(offer - contract) * 12:,}")),
            Outgoing(text=t("gap_steps", lang, home=home),
                     buttons=[compare, Button(id="pay:c:contract", title=t("btn_gap_complaint", lang)),
                              Button(id="case:legal", title=t("btn_gap_legal", lang))])]
