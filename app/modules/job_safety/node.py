"""LangGraph node for Module 2: Job Safety.

Offers can arrive as pasted text, a photo or a PDF. All three end up as text
that goes through the same checks: rules -> injection scan -> (optional) AI
extraction with grounding -> fixed-wording report.
"""

from __future__ import annotations

import re

from typing import Any

from langchain_core.runnables import RunnableConfig

from app.agent.state import AgentState, ctx
from app.channels.base import Button, Outgoing
from app.i18n import t
from app.media.flow import read_media_from_message
from app.modules.job_safety import report
from app.modules.job_safety.extract import OfferFields, make_llm_extractor
from app.modules.job_safety.rules import HIGH, MEDIUM, Flag, check_offer, looks_like_offer
from app.security.injection import scan
from app.security.tool_policy import authorize

AWAITING = "job:await_offer"
MIN_OFFER_CHARS = 60
INJECTION_SCORE = 6
READABLE_MEDIA = ("image", "document")


def _settings(config: RunnableConfig) -> Any:
    from app.config import get_settings

    return ctx(config).get("settings") or get_settings()


def _default_extractor(config: RunnableConfig):  # type: ignore[no-untyped-def]
    from app.agent.llm import get_main_model

    model = get_main_model()
    if model is None:
        return None
    return make_llm_extractor(model, timeout=float(_settings(config).llm_timeout_seconds))


def _out(state: AgentState, *msgs: Outgoing, **extra: Any) -> dict[str, Any]:
    return {"replies": [*state.get("replies", []), *msgs], **extra}


def _events(state: AgentState, *new: tuple[str, str]) -> list[tuple[str, str]]:
    return [*state.get("events", []), *new]


def _missing_from_pending(pending: str | None) -> list[str]:
    if pending and pending.startswith("jobq:"):
        return [m for m in pending.removeprefix("jobq:").split(",") if m]
    return []


async def _check(state: AgentState, config: RunnableConfig, text: str, guard: Any, *,
                 auto: bool = False, prefix: str | None = None, extra_events: tuple[tuple[str, str], ...] = ()) -> dict[str, Any]:
    user = state["user"]
    lang = user.language
    authorize("job_safety", "check_job_offer")   # read-only tool, current user only
    rules = check_offer(text)
    flags = list(rules.flags)

    suspicious = bool(guard and guard.score >= INJECTION_SCORE)
    if suspicious:
        flags.append(Flag("hidden_instructions", MEDIUM, t("flag_hidden_title", lang), t("flag_hidden_detail", lang)))

    fields: OfferFields | None = None
    extractor = ctx(config).get("extractor", "default")
    if extractor == "default":
        extractor = _default_extractor(config)
    if extractor and not suspicious:  # never hand a booby-trapped text to the AI
        fields = await extractor(text)

    # The AI can only ADD a flag by quoting a sentence that really is in the offer.
    if fields:
        codes = {f.code for f in flags}
        if fields.worker_payment_quote and "fees" not in codes:
            flags.append(Flag("fees", HIGH, "They ask you to pay fees",
                              "In the UAE, the employer must pay recruitment costs such as the visa, permit and medical. "
                              f"The offer says: \"{fields.worker_payment_quote}\"", report.MOHRE))
        if fields.visit_visa_quote and "visit_visa" not in codes:
            flags.append(Flag("visit_visa", HIGH, "Working on a visit visa",
                              "Working on a visit or tourist visa is illegal in the UAE. "
                              f"The offer says: \"{fields.visit_visa_quote}\"", report.MOHRE))

    if user.consent_status == "granted":                        # so "but my contract says 4000" can be answered
        from app.modules.tasks import contract as ct
        from app.modules.tasks.mismatch import remember_offer

        terms = ct.extract(text)
        await remember_offer(ctx(config).get("kv"), user.id, terms.best_salary(), terms.job)
        from app.modules.job_safety import verdict

        risk_now = HIGH if any(f.severity == HIGH for f in flags) else MEDIUM if flags else "low"
        await verdict.remember(ctx(config).get("kv"), user.id, risk=risk_now, flags=[f.title for f in flags],
                               employer=getattr(fields, "employer", None) if fields else None,
                               job=(getattr(fields, "job_title", None) if fields else None) or terms.job,
                               salary=terms.best_salary())
    missing = report.effective_missing(rules, fields)
    user.step = "ready"
    user.pending_action = "jobq:" + ",".join(missing)
    replies = report.build_report(rules, flags, fields, missing, user.home_country, lang, auto=auto, prefix=prefix)
    risk = HIGH if any(f.severity == HIGH for f in flags) else MEDIUM if flags else "low"
    detail = f"risk={risk};flags={','.join(sorted({f.code for f in flags}))};ai={'yes' if fields else 'no'}"
    return _out(state, *replies, events=_events(state, *extra_events, ("offer_checked", detail)))


_CONTRACT_DOC = re.compile(r"\b(employment contract|labou?r contract|contract of employment|service contract)\b|عقد عمل", re.I)
_THIS_CONTRACT = re.compile(r"\b(this|the|my|attached|here)\b[^.?!]{0,20}\bcontract\b", re.I)


async def _caption_answer(state: AgentState, config: RunnableConfig, result: dict[str, Any], doc_text: str) -> dict[str, Any]:
    """A photo/PDF sent WITH a question as its caption: check the document, then answer the question too."""
    from app.modules.job_safety import verdict
    from app.modules.tasks import contract as ct
    from app.modules.tasks import mismatch as mm

    caption = (state["incoming"].text or "").strip()
    user, lang = state["user"], state["user"].language
    if not caption or user.consent_status != "granted":
        return result
    extra: list[Outgoing] = []
    if mm.looks_like_mismatch(caption) or ("contract" in caption.lower() and any(ch.isdigit() for ch in caption)):
        offer, contract = mm.amounts(caption)
        offer = offer or ct.extract(doc_text).best_salary()
        if offer and contract:
            extra = mm.gap_messages(user, offer, contract, lang)
    elif verdict.asks_about_previous_offer(caption) or verdict._ASK.search(caption):
        if (d := await verdict.recall(ctx(config).get("kv"), user.id)) is not None:
            extra = verdict.answer(d, user.home_country, lang)
    if extra:
        result["replies"] = [*result.get("replies", [])[:-1], *extra]     # the answer replaces the generic "what next"
    return result


async def job_safety(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    user = state["user"]
    lang = user.language
    msg = state["incoming"]
    bid = msg.button_id or ""
    cmd = state.get("command")
    text = state.get("text", "")
    waiting = user.step == AWAITING

    # "Is the above offer genuine or a scam?": answer about the offer she just sent, don't ask for it again.
    if not bid and msg.kind == "text" and text and (cmd in ("job", "offer_followup")) and not looks_like_offer(text):
        from app.modules.job_safety import verdict

        if (d := await verdict.recall(ctx(config).get("kv"), user.id)) is not None:
            user.step = "ready"
            return _out(state, *verdict.answer(d, user.home_country, lang), events=_events(state, ("offer_followup", d["risk"])))
        if cmd == "offer_followup":
            user.step = AWAITING
            return _out(state, Outgoing(text=t("vd_none", lang)))

    if bid in ("menu:job", "job:check") or cmd == "job":
        user.step = AWAITING
        return _out(state, report.intro_message(lang))

    if cmd == "job_fee":
        user.step = "ready"
        return _out(state, Outgoing(text=t("job_fee", lang), buttons=[
            Button(id="job:agency", title=t("btn_check_agency", lang)),
            Button(id="job:check", title=t("btn_check_offer", lang)),
            Button(id="menu:main", title=t("btn_menu", lang))]), events=_events(state, ("fee_warning", "")))

    if cmd == "offer_vague":
        user.step = AWAITING
        return _out(state, Outgoing(text=t("job_vague", lang)), events=_events(state, ("offer_too_short", "")))

    if bid == "job:agency" or cmd == "agency":
        user.step = "ready"
        return _out(state, report.agency_message(user.home_country, lang))

    if bid == "job:questions":
        user.step = "ready"
        return _out(state, report.questions_message(_missing_from_pending(user.pending_action), lang))

    # ---- photo or PDF
    if msg.kind == "media":
        if msg.media_type not in READABLE_MEDIA:
            return _out(state, Outgoing(text=t("job_media", lang)))
        read, kind = await read_media_from_message(state, config)
        if read.error:
            user.step = AWAITING  # let them simply send it again or paste the text
            mb = round(_settings(config).media_max_bytes / 1_000_000)
            return _out(state, Outgoing(text=t(f"doc_err_{read.error}", lang, mb=mb)),
                        events=_events(state, ("document_unreadable", read.error)))
        kind_word = t(f"doc_kind_{kind}", lang)
        doc_text = read.text or ""
        caption = (msg.text or "").strip()
        if caption and "contract" in caption.lower() and user.consent_status == "granted":
            # A photo of her CONTRACT with "my offer said 7000, is this ok?": compare with what she says, or with
            # the offer she checked today.
            from app.modules.tasks import contract as ct
            from app.modules.tasks import mismatch as mm

            said_offer, said_contract = mm.amounts(caption)
            last = await mm.last_offer(ctx(config).get("kv"), user.id)
            offer = said_offer or (int(last["salary"]) if last else None)
            is_contract = bool(_CONTRACT_DOC.search(doc_text) or _THIS_CONTRACT.search(caption))
            contract = ct.extract(doc_text).best_salary() if is_contract else None
            if offer and contract and is_contract:
                return _out(state, Outgoing(text=t("doc_read_note", lang, kind=kind_word)),
                            *mm.gap_messages(user, offer, contract, lang),
                            events=_events(state, ("contract_gap", "photo")))
        if not waiting and not looks_like_offer(doc_text):
            return _out(state, Outgoing(text=t("doc_not_offer", lang, kind=kind_word)),
                        events=_events(state, ("document_read", f"source={read.source};offer=no")))
        note = t("doc_read_note", lang, kind=kind_word)
        if read.pages_skipped:
            note += " " + t("doc_pages_skipped", lang, n=_settings(config).pdf_max_pages)
        guard = scan(doc_text, block_threshold=99)   # the document is evidence, never held against the user
        extra = [("document_read", f"source={read.source};offer=yes")]
        if guard.score >= INJECTION_SCORE:
            extra.append(("offer_injection_detected", ",".join(guard.categories)))
        result = await _check(state, config, doc_text, guard, prefix=note, extra_events=tuple(extra))
        return await _caption_answer(state, config, result, doc_text)

    # ---- pasted text
    if not text or (len(text) < MIN_OFFER_CHARS and not looks_like_offer(text)):
        user.step = AWAITING
        return _out(state, Outgoing(text=t("job_too_short", lang)))

    return await _check(state, config, text, state.get("content_guard"), auto=bool(state.get("auto_offer")))
