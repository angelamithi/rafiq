"""Step 1 before a complaint: a polite letter to the employer asking for unpaid salary.

MOHRE's advice is to raise it with the employer in writing first (if it is safe) and
keep a copy. Rafiq fills the letter from her own records: name, employer, contract
salary, each month that was short or unpaid and the amount, and a reply-by date
7 days ahead. The tone is calm and factual: no threats, nothing that could put her
at risk. Nothing is sent: she copies it, opens it in Word, or prints the PDF.

Rules only, no AI. Stays in English (the employer's working language), like every
letter Rafiq drafts.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.db import repo
from app.i18n import S, fmt_date, t
from app.modules.pay import amounts as am

REPLY_DAYS = 7

STRINGS: dict[str, dict[str, str]] = {
    "emp_head": {"en": (
        "✉️ *Letter to your employer*\nMOHRE suggests asking your employer *in writing* first. Here's a polite letter "
        "filled in from what you've told me. Check it and change anything that isn't right. Nothing is sent.")},
    "emp_body": {"en": (
        "Date: {date}\n"
        "To: {to}\n"
        "{employer}\n\n"
        "Subject: Request for my unpaid salary\n\n"
        "Dear {dear},\n\n"
        "I am writing about my salary. {situation}\n\n"
        "{rule}\n\n"
        "I kindly ask you to pay {amount} by *{deadline}*. If there is a reason for the difference, please explain it to me in writing.\n\n"
        "I would like to solve this with you directly. Please reply to this letter in writing.\n\n"
        "Thank you.\n\n"
        "Yours sincerely,\n"
        "{name}\n"
        "Job: [your job title]\n"
        "Signature: ____________")},
    "emp_one_short": {"en": "My contract salary is AED {salary} a month. For {month} I received AED {got}, so AED {owed} is still unpaid."},
    "emp_one_unpaid": {"en": "My contract salary is AED {salary} a month. I have not received my salary for {month} (AED {owed})."},
    "emp_many": {"en": "My contract salary is AED {salary} a month. My salary has not been paid in full for these months:\n{lines}\nIn total, AED {total} is still unpaid."},
    "emp_line": {"en": "• {month}: AED {owed} unpaid"},
    "emp_line_unknown": {"en": "• {month}: amount to confirm"},
    "emp_none": {"en": "My contract salary is AED {salary} a month. My salary for [month] has not been paid in full: AED [amount] is still unpaid."},
    "emp_rule_private": {"en": "Under the UAE Labour Law, salary must be paid in full and on time through the Wage Protection System."},
    "emp_rule_domestic": {"en": "Under the UAE law on domestic workers, salary must be paid in full and on time, as agreed in my contract."},
    "emp_amount": {"en": "the full amount of AED {total}"},
    "emp_amount_unknown": {"en": "all the salary that is owed"},
    "emp_tips": {"en": (
        "*Before you send it*\n"
        "• Only send it if it feels safe. If you're afraid of your employer, skip this and go straight to MOHRE (*80084*).\n"
        "• Keep a copy: send it by WhatsApp or email, or hand it over and ask them to sign your copy with the date.\n"
        "• If they don't pay by *{deadline}*, file a complaint with MOHRE. Your letter helps show you tried.\n\n"
        "Tap *I sent it* and I'll note it in your case and remind you on {remind}.")},
    "emp_sent": {"en": "✅ Noted in your wages case: letter sent to your employer on {today}. I'll check with you on {remind}. If they pay before then, tell me and I'll update your record."},
    "emp_remind": {"en": "Did your employer pay the salary you asked for in your letter? If not, you can file a complaint with MOHRE (app or 80084). Type *wage check* to see what's owed or *complaint* for a draft."},
    "btn_emp_letter": {"en": "Letter to employer"},
    "btn_case_view": {"en": "See my case"},
    "btn_emp_sent": {"en": "I sent it"},
    "btn_emp_mohre": {"en": "MOHRE complaint"},
}
S.update(STRINGS)


def deadline(today: date) -> date:
    return today + timedelta(days=REPLY_DAYS)


def employer_letter(user: Any, today: date, lang: str | None, *, domestic: bool, month_label: Any) -> str:
    tk = repo.toolkit(user)
    salary = am.contract_salary(user)
    owed_by_month, total = am.gaps(user)
    received = am.received(user)
    name = repo.get_display_name(user) or "[your full name]"
    s = f"{salary:,}" if salary else "[amount]"
    months = list(owed_by_month)
    if len(months) == 1:
        m, o = months[0]
        got = received.get(m)
        if o is None:
            situation = t("emp_many", lang, salary=s, lines=t("emp_line_unknown", lang, month=month_label(m, lang)), total="[amount]")
        elif got:
            situation = t("emp_one_short", lang, salary=s, month=month_label(m, lang), got=f"{got:,}", owed=f"{o:,}")
        else:
            situation = t("emp_one_unpaid", lang, salary=s, month=month_label(m, lang), owed=f"{o:,}")
    elif months:
        lines = "\n".join(t("emp_line", lang, month=month_label(m, lang), owed=f"{o:,}") if o is not None
                          else t("emp_line_unknown", lang, month=month_label(m, lang)) for m, o in months)
        situation = t("emp_many", lang, salary=s, lines=lines, total=f"{total:,}" if total else "[amount]")
    else:
        situation = t("emp_none", lang, salary=s)
    return t("emp_body", lang, date=fmt_date(today, lang), to=tk.get("manager") or "The Manager / HR Department",
             employer=tk.get("employer") or "[company or employer name]", dear=tk.get("manager") or "Sir or Madam",
             situation=situation, rule=t("emp_rule_domestic" if domestic else "emp_rule_private", lang),
             amount=t("emp_amount", lang, total=f"{total:,}") if total else t("emp_amount_unknown", lang),
             deadline=fmt_date(deadline(today), lang), name=name).replace("*", "")
