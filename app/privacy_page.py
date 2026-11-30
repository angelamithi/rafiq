"""Public privacy policy at /privacy (Meta needs a public link before the WhatsApp app can go Live).

Same facts as the in-chat notice (i18n "consent" / "consent_more"), written out in full.
Data deletion instructions are at /privacy#delete (Meta's "data deletion instructions URL").
Static text from settings only: no user data, no scripts, no tracking.
"""

from __future__ import annotations

import html

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, RedirectResponse

from app.config import get_settings

router = APIRouter()


def _contact() -> str:
    s = get_settings()
    chat = "send <b>privacy</b> to Rafiq on WhatsApp or Telegram"
    if s.privacy_contact_email:
        e = html.escape(s.privacy_contact_email)
        return f'email <a href="mailto:{e}">{e}</a>, or {chat}'
    return chat


def render() -> str:
    s = get_settings()
    months = max(1, round(s.data_retention_days_inactive / 30))
    op = html.escape(s.privacy_operator)
    sections = [
        ("Who we are", f"""
<p>Rafiq is an AI employment protection agent for workers in the United Arab Emirates, on WhatsApp, Telegram and the web.
It is run by {op}. Rafiq gives guidance and helps you prepare documents. It is <b>not legal advice</b> and it is not a
government service. For official decisions, contact MOHRE (80084) or the other official services Rafiq points you to.</p>"""),
        ("What we save", """
<p>Only what you choose to tell Rafiq, to help you:</p>
<ul>
<li>Your first name or nickname (optional), home country, the kind of work you do, and your contract salary (optional).</li>
<li>If you add them: visa type and expiry date, journey stage, travel or arrival dates, checklist ticks.</li>
<li>If you use these tools: salary and pay records, employer name, job start date, savings goals, budget, career plan,
reminders, documents you choose to save, case notes and complaint drafts, and a trusted contact (who agrees first).</li>
<li>Your settings: language, reminders and check-ins on or off. For check-ins we save only that they are on, never your answers.</li>
</ul>"""),
        ("Our conversation (24 hours)", """
<p>So Rafiq can follow what you mean ("the offer above", "what I told you earlier"), your last messages and
Rafiq's replies are kept <b>encrypted for 24 hours</b>, then deleted automatically. Phone numbers, emails and ID,
passport and card numbers are hidden before they are kept. They are never stored in the database and are only used
to understand your next message. Send <b>forget this chat</b> to delete them at once.</p>"""),
        ("What we don't save", """
<ul>
<li>Your messages after 24 hours, voice notes, and photos or PDFs you don't ask Rafiq to save.</li>
<li>Your phone number in readable form: we keep a one-way code (hash) to recognise you and an encrypted copy to reply to you.</li>
</ul>"""),
        ("When AI is used", """
<p>Most answers come from fixed, checked rules and official information. Some things are sent to our AI provider,
<b>Google Gemini</b>, to help you, and are not kept by Rafiq afterwards:</p>
<ul>
<li>job offers and contracts you ask Rafiq to check, voice notes, messages Rafiq doesn't understand, and messages in languages other than English (for translation);</li>
<li>replies Rafiq translates into your language.</li>
</ul>
<p>Phone numbers and email addresses are removed from text before it is sent. Photos, PDFs and voice notes are sent as they are,
so please cover ID and passport numbers. Documents and letters meant for officials stay in English and are not translated by AI.</p>"""),
        ("Who sees your data", """
<p>Only you and Rafiq. We never sell your data, never use it for advertising, and never share it with your employer,
your agency or anyone else. A trusted contact only receives an alert if you send one.</p>
<p>Our service providers handle data only to run Rafiq: <b>Meta</b> (WhatsApp) and <b>Telegram</b> carry the messages
under their own privacy policies, <b>Google</b> runs the AI model, and a cloud server hosts Rafiq. We may disclose data only
if UAE or Kenyan law requires it.</p>"""),
        ("How we protect it", """
<ul>
<li>Names, dates, salary records and other personal details are encrypted in our database.</li>
<li>All connections use HTTPS. The database has no internet access.</li>
<li>Every reply is checked before it is sent so it can't reveal anyone else's details or our secret keys.</li>
<li>Logs never contain your messages. Usage and cost records are anonymous and can't be linked to you.</li>
</ul>"""),
        ("How long we keep it", f"""
<ul>
<li>Our recent conversation: <b>24 hours</b>, or until you send <b>forget this chat</b>.</li>
<li>Your saved details: until you delete them, or after <b>{months} months</b> without using Rafiq, when they are deleted automatically.</li>
<li>If you start but don't finish agreeing to this notice, anything saved is deleted after 7 days.</li>
<li>Anonymous security and usage records (no message text, no personal details) are deleted after 180 days.</li>
</ul>"""),
        ("Your choices and rights", f"""
<ul>
<li><b>See your data:</b> send <b>my data</b> to Rafiq. You get everything saved about you.</li>
<li><b>Correct it:</b> send <b>profile</b> to change your details.</li>
<li><b>Forget the conversation:</b> send <b>forget this chat</b>.</li>
<li><b>Stop:</b> turn reminders and check-ins off at any time, or stop using Rafiq.</li>
<li><b>Questions or complaints:</b> {_contact()}.</li>
</ul>"""),
        ("How to delete your data", f"""
<p id="delete">Send <b>delete</b> (or <b>delete my data</b>) to Rafiq on WhatsApp or Telegram and confirm.
Everything saved about you (profile, records, documents, cases, reminders, trusted contacts and our recent conversation) is deleted straight away
and can't be recovered. If you can't use the chat, {_contact()} and we will delete it within 30 days.</p>"""),
        ("Children", "<p>Rafiq is for adults (18 and over). If you think a child has used Rafiq, contact us and we will delete their data.</p>"),
        ("Laws", """<p>We follow the UAE Personal Data Protection Law (Federal Decree-Law No. 45 of 2021) and Kenya's Data Protection Act, 2019.</p>"""),
        ("Changes", f"""<p>When this notice changes in a way that matters, Rafiq asks you to agree again before continuing.
Version {html.escape(s.privacy_policy_version)}, last updated {html.escape(s.privacy_updated)}.</p>"""),
    ]
    body = "".join(f"<h2>{html.escape(h)}</h2>{c}" for h, c in sections)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Rafiq – Privacy policy</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,sans-serif;line-height:1.6;color:#1d2433;background:#fafaf8;margin:0}}
main{{max-width:720px;margin:0 auto;padding:32px 20px 60px}}
h1{{font-size:26px;margin:0 0 4px}} h2{{font-size:18px;margin:30px 0 6px}}
.sub{{color:#6b7280;margin:0 0 20px}} a{{color:#0f766e}} ul{{padding-left:20px}} li{{margin:4px 0}}
.box{{background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:14px 16px}}
</style></head><body><main>
<h1>Rafiq privacy policy</h1>
<p class="sub">Your AI employment protection agent for working in the UAE</p>
<div class="box"><b>In short:</b> Rafiq saves only what you tell it, encrypts it, never sells or shares it, and you can
see or delete it at any time by sending <b>my data</b> or <b>delete</b>.</div>
{body}
</main></body></html>"""


@router.get("/privacy", response_class=HTMLResponse)
async def privacy() -> HTMLResponse:
    return HTMLResponse(render(), headers={"Cache-Control": "public, max-age=3600",
                                           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@router.get("/data-deletion")
async def data_deletion() -> RedirectResponse:
    return RedirectResponse("/privacy#delete", status_code=302)
