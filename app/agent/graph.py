"""The LangGraph agent.

    START -> route -> onboarding | menu | privacy | fallback | job_safety | stay_legal | departure | arrival | pay | social | money | help | tasks | cases | protection | life | growth | housing | health | career | services | renewals -> END

Input and output guards run in app/service.py, *outside* the graph, so no
node (and no future AI node) can skip them. Later modules add their own nodes
and routes here.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.agent import nodes
from app.modules.arrival.content import TOPICS as ARRIVAL_TOPICS
from app.modules.arrival.node import arrival
from app.modules.departure.node import departure
from app.modules.help.node import help_node, unsafe_intent
from app.modules.job_safety.node import job_safety
from app.modules.money.node import money, money_intent
from app.modules.pay.node import pay
from app.modules.social.node import crisis_intent, social
from app.modules.job_safety.rules import looks_like_offer, vague_offer
from app.modules.tasks.mismatch import looks_like_mismatch
from app.modules.job_safety.verdict import asks_about_previous_offer
from app.modules.stay_legal.node import legal_intent, stay_legal
from app.modules.career.node import career
from app.modules.cases.node import cases
from app.modules.growth.node import growth
from app.modules.health.node import health
from app.modules.housing.node import housing
from app.modules.pay.wagecheck import looks_like_shortfall
from app.modules.renewals.node import looks_official, renewals
from app.modules.services.node import services
from app.modules.life.node import life
from app.modules.protection.node import needs_protection, protection, single_sign
from app.modules.tasks.node import JOIN_RE, tasks
from app.agent.parsing import simplify
from app.agent.state import AgentState, ctx

COMMANDS: dict[str, set[str]] = {
    "menu": {"menu", "main menu", "home", "options", "0"},
    "help": {"help", "emergency", "help me"},
    "employer_letter": {"letter to employer", "letter to my employer", "write to my employer", "write to employer",
                        "letter to boss", "letter to my boss", "ask employer for salary", "ask my employer for my salary",
                        "employer letter"},
    "profile": {"profile", "my profile", "my details", "my info", "my information", "my settings", "settings",
                "account", "my account", "personal details", "my personal details"},
    "privacy": {"privacy"},
    "forget_chat": {"forget this chat", "forget our chat", "forget the chat", "forget this conversation",
                    "forget our conversation", "clear chat", "clear the chat", "clear history", "clear my history",
                    "delete chat", "delete this chat", "delete chat history", "forget what i said", "forget everything i said"},
    "export": {"my data", "see my data", "export", "show my data"},
    "delete": {"delete", "delete my data", "delete account", "erase my data", "delete me"},
    "job": {"check offer", "check an offer", "check job", "check a job", "job offer", "check job offer", "check a job offer",
            "is this job real", "is this offer real", "scam", "is this a scam", "check scam", "job check"},
    "agency": {"check agency", "check an agency", "check recruitment agency", "is this agency real", "agency"},
    "legal": {"stay legal", "legal", "laws", "law", "is it legal"},
    "visa": {"my visa", "visa", "visa status", "visa expiry", "when does my visa expire", "check my visa"},
    "medicine_prompt": {"medicine", "medicines", "medicine check", "check medicine", "check my medicine", "medication"},
    "work": {"can i work", "work rules", "work permit", "part time", "part-time", "second job"},
    "post": {"can i post this", "can i post", "posting rules", "social media rules"},
    "rules": {"rules", "everyday rules", "uae rules", "uae laws"},
    "plan": {"checklist", "my checklist", "before you fly", "before i fly", "before i travel", "departure",
             "departure checklist", "departure planner", "travel checklist", "pre departure", "pre departure checklist",
             "packing", "packing list", "what to pack", "what should i pack", "plan", "my plan", "travel plan"},
    "plan_date": {"travel date", "my travel date", "flight date", "my flight date", "set travel date", "change travel date"},
    "arrive": {"arrival", "arrival guide", "first weeks", "my first weeks", "your first weeks", "just arrived",
               "i just arrived", "i have arrived", "i arrived", "i ve arrived", "new arrival", "settling in", "after arrival"},
    "arrive_date": {"arrival date", "my arrival date", "set arrival date", "change arrival date"},
    "pay": {"pay", "pay and rights", "pay rights", "my pay", "my salary", "salary", "rights", "my rights",
            "workers rights", "work rights", "labour rights", "labor rights"},
    "salary_watch": {"salary watch", "salary record", "my salary record", "salary check", "salary check in"},
    "salary_late": {"salary late", "late salary", "my salary is late", "salary is late", "salary delayed",
                    "delayed salary", "late pay"},
    "pay_paid": {"paid", "salary paid", "i got paid", "got paid", "got my salary", "salary received",
                 "received my salary", "yes paid", "paid in full"},
    "pay_part": {"part", "part paid", "partly paid", "partial", "partial salary", "only part", "half salary",
                 "half paid", "paid part"},
    "pay_unpaid": {"not paid", "not paid yet", "no salary", "salary not paid", "i was not paid", "unpaid",
                   "unpaid salary", "salary not received", "not received"},
    "complaint": {"complaint", "make a complaint", "write a complaint", "file a complaint", "complain",
                  "report my employer", "report employer", "labour complaint", "labor complaint"},
    "gratuity": {"gratuity", "end of service", "end of service pay", "final settlement", "gratuity calculator",
                 "end of service gratuity"},
    "overtime_calc": {"overtime calculator", "calculate overtime", "calculate my overtime", "overtime pay",
                      "how much overtime", "overtime calculation", "my overtime pay", "overtime owed"},
    "work_hours": {"working hours", "overtime", "annual leave", "leave", "sick leave", "day off", "days off",
                   "rest day", "holidays", "hours"},
    "social": {"friends and wellbeing", "wellbeing", "social", "social circle"},
    "lonely": {"lonely", "i feel lonely", "i am lonely", "im lonely", "i m lonely", "feeling lonely", "so lonely",
               "homesick", "i am homesick", "i m homesick", "i miss home", "i miss my family", "sad", "i feel sad",
               "i am sad", "i m sad", "feeling sad", "depressed", "i feel depressed", "i am depressed", "alone",
               "i feel alone", "i am alone"},
    "free_things": {"free things to do", "things to do", "what to do", "weekend", "free events", "events",
                    "whats on", "what s on", "this weekend"},
    "meet": {"meet people", "make friends", "meet people safely", "friends", "find friends", "community",
             "new friends"},
    "talk": {"talk to someone", "counsellor", "counselor", "mental health", "helpline", "need to talk",
             "i need to talk", "therapist", "someone to talk to"},
    "wellbeing_checkin": {"weekly check in", "wellbeing check in", "check in"},
    "mood_good": {"good", "good week", "great", "great week", "fine", "it was good", "very good"},
    "mood_ok": {"ok", "okay", "ok week", "okay week", "so so", "not bad", "average"},
    "mood_hard": {"hard", "hard week", "bad", "bad week", "not good", "terrible", "awful", "difficult week",
                  "tough week", "very hard", "it was hard"},
    "money": {"money", "money home", "send money home", "remittance", "remittances", "sending money"},
    "send_money": {"send money", "transfer money", "how to send money", "hawala", "exchange house", "send money safely"},
    "compare_costs": {"compare", "compare rates", "exchange rate", "exchange rates", "best rate", "compare transfer",
                      "transfer cost", "transfer costs", "cheapest way to send money"},
    "budget": {"budget", "money plan", "monthly plan", "my budget", "save money", "saving", "savings"},
    "loans": {"loan", "loans", "debt", "debts", "credit card", "borrow money", "i need a loan", "need a loan", "loan app"},
    "money_scams": {"money scam", "money scams", "bank scam", "otp", "fake bank", "bank called me"},
    "rent_account": {"money mule", "rent my account", "rent my bank account", "lend my account"},
    "embassy": {"embassy", "my embassy", "consulate", "my consulate", "embassy contact", "embassy number"},
    "lost_passport": {"lost passport", "i lost my passport", "passport lost", "lost my passport", "stolen passport",
                      "passport stolen", "lost emirates id", "lost my emirates id", "lost id", "lost my id"},
    "report_crime": {"report crime", "report a crime", "al ameen", "report to police"},
    "police_trouble": {"arrested", "i was arrested", "police case", "court case", "jail", "in jail", "detained",
                       "travel ban", "police stopped me"},
    "numbers": {"numbers", "useful numbers", "emergency numbers", "important numbers", "phone numbers"},
    "unsafe": {"not safe", "i am not safe", "i m not safe", "unsafe", "abuse", "i am abused", "human trafficking",
               "trafficking", "help me please", "domestic violence"},
    # "Do it for me"
    "tasks": {"do it for me", "tasks", "do this for me", "toolkit"},
    "pack": {"evidence pack", "unpaid wages pack", "wages pack", "wage pack", "unpaid wages", "evidence",
             "wage theft", "wage record", "unpaid salary record", "proof of unpaid salary"},
    "vault": {"my documents", "documents", "document vault", "vault", "save document", "save a document",
              "save my passport", "my papers", "document safe", "save my documents", "passport copy", "copy of my passport"},
    "sos_menu": {"trusted contact", "sos contact", "emergency contact", "my trusted contact", "set up sos"},
    "sos": {"sos", "send sos", "alert my contact", "send an sos"},
    "sos_leave": {"stop sos"},
    "rate": {"rate alert", "exchange rate alert", "rate alerts", "alert me about the rate", "tell me when the rate goes up"},
    "forms": {"letters", "letter", "forms", "write a letter", "letters and forms", "passport letter",
              "leave letter", "resignation letter", "salary certificate", "resign", "resignation"},
    "contract": {"contract check", "contract switch", "compare contract", "check my contract", "contract substitution",
                 "contract switch check", "compare my contract"},
    "task_status": {"what are you doing for me", "my reminders", "my alerts", "what i m doing for you",
                    "what are you doing for you", "status"},
    "salary_gaps": {"what am i owed", "what i m owed", "money owed", "owed", "salary gap", "promised vs received",
                    "how much am i owed", "how much does my employer owe me"},
    "payslip": {"payslip", "read my payslip", "check my payslip", "pay slip", "my payslip"},
    "cases": {"my cases", "cases", "case", "my case", "my complaint", "complaint status", "track my complaint",
              "dispute", "my complaints", "case manager"},
    "brief": {"brief", "my brief", "life manager", "what needs my attention", "what should i do today", "today",
              "what do i need to do", "my week", "weekly brief", "what s next", "what is next"},
    "brief_on": {"brief on", "turn on weekly brief", "send me a weekly brief"},
    "brief_off": {"brief off", "stop brief", "stop weekly brief", "no more brief"},
    # Lead task: renewals
    "renewals": {"my renewals", "renewals", "renew", "renewal", "renewal reminders", "deadlines", "my deadlines",
                 "what expires", "expiry dates", "my documents expiry"},
    "renew_visa": {"visa renewal", "renew my visa", "renew visa", "residence renewal", "renew residence visa", "renew my residence"},
    "renew_eid": {"emirates id renewal", "renew emirates id", "renew my emirates id", "renew eid", "eid renewal"},
    "renew_passport": {"passport renewal", "renew passport", "renew my passport"},
    "legal_aid": {"free lawyer", "legal aid", "legal help", "need a lawyer", "i need a lawyer", "free legal advice",
                  "find a lawyer", "lawyer", "free legal help"},
    "status_check": {"am i ok", "am i ok?", "status check", "check my status", "am i legal", "am i legal?", "check me",
                     "is everything ok", "is my status ok", "my status"},
    # Growth areas
    "grow": {"grow my money", "savings", "savings goal", "save money", "saving", "how to save", "grow money"},
    "goals": {"my goals", "savings goals", "my savings"},
    "family_budget": {"family budget", "budget check", "check my budget", "i never save", "i cant save"},
    "loan_cost": {"loan cost", "loan calculator", "cost of a loan"},
    "housing": {"housing", "accommodation", "find a room", "room for rent", "landlord", "tenant", "my room",
                "flat", "apartment"},
    "rent_increase": {"rent increase", "landlord increased rent", "rent went up", "rent hike"},
    "check_room": {"check a room", "check room", "check rental", "rental agreement", "tenancy contract"},
    "health": {"health", "doctor", "clinic", "hospital", "sick", "medical", "i am sick", "i feel sick", "pharmacy"},
    "health_insurance": {"medical insurance", "insurance card", "no insurance card", "my insurance"},
    "health_emergency": {"ambulance", "medical emergency"},
    "appointment": {"appointment", "doctor appointment", "remind me of my appointment"},
    "career": {"career", "promotion", "better job", "next job", "skills", "training", "courses", "grow my career"},
    "cv": {"cv", "my cv", "make my cv", "write my cv", "my resume"},
    "job_change": {"change job", "switch job", "change my job", "move to another company", "job transfer"},
    "interview_prep": {"interview", "interview practice", "job interview"},
    "applications": {"my applications", "job applications"},
    "services": {"find help", "services", "directory", "who can help", "trusted services", "where can i get help"},
    "stop": {"stop", "unsubscribe", "pause"},
    "start": {"start", "resume"},
    "greeting": {"hi", "hello", "hey", "hiya", "salaam", "salam", "hi rafiq", "hello rafiq",
                 "good morning", "good evening", "good afternoon"},
}
_LOOKUP = {phrase: cmd for cmd, phrases in COMMANDS.items() for phrase in phrases}
# Arrival topics ("emirates id", "ejari"...) open one step; never override a command above.
for _key, _phrases in ARRIVAL_TOPICS.items():
    for _p in _phrases:
        _LOOKUP.setdefault(_p, f"arrive_topic:{_key}")
PRIVACY_COMMANDS = {"privacy", "privacy_safe", "privacy_general", "export", "delete", "forget_chat"}
ALWAYS_AVAILABLE = {"help"} | PRIVACY_COMMANDS  # work even in the middle of setup
LEGAL_COMMANDS = {"legal", "visa", "medicine_prompt", "work", "post", "rules"}
PLAN_COMMANDS = {"plan", "plan_date"}
ARRIVE_COMMANDS = {"arrive", "arrive_date"}
SOCIAL_COMMANDS = {"social", "lonely", "free_things", "meet", "talk", "wellbeing_checkin", "mood_good", "mood_ok",
                   "mood_hard"}
CASE_COMMANDS = {"cases", "legal_aid"}
LIFE_COMMANDS = {"brief", "brief_on", "brief_off"}
GROW_ROUTES = {"grow": "growth", "goals": "growth", "family_budget": "growth", "loan_cost": "growth",
               "housing": "housing", "rent_increase": "housing", "check_room": "housing",
               "health": "health", "health_insurance": "health", "health_emergency": "health", "appointment": "health",
               "career": "career", "cv": "career", "job_change": "career", "interview_prep": "career",
               "applications": "career", "services": "services",
               "renewals": "renewals", "renew_visa": "renewals", "renew_eid": "renewals", "renew_passport": "renewals", "status_check": "renewals"}
PREFIX_ROUTES = {"rnw": "renewals", "grow": "growth", "home": "housing", "health": "health", "career": "career", "svc": "services"}
TASK_COMMANDS = {"tasks", "pack", "vault", "sos_menu", "sos", "rate", "forms", "contract", "task_status"}
HELP_COMMANDS = {"help", "embassy", "lost_passport", "report_crime", "police_trouble", "numbers", "unsafe"}
MONEY_COMMANDS = {"money", "send_money", "compare_costs", "budget", "loans", "money_scams", "rent_account"}
PAY_COMMANDS = {"pay", "letter_no_reply", "salary_watch", "salary_late", "pay_paid", "pay_part", "pay_unpaid", "complaint", "gratuity",
                "work_hours", "salary_gaps", "payslip", "overtime_calc", "employer_letter"}


def _is_arrival(command: str | None) -> bool:
    return bool(command) and (command in ARRIVE_COMMANDS or command.startswith("arrive_topic:"))


# Natural speech ("can you please check my job offer") rarely matches a command
# exactly, especially from voice notes. Fillers are removed from both sides.
_FILLERS = re.compile(
    r"\b(please|pls|plz|kindly|thanks?|thank you|rafiq|hi|hello|hey|ok|okay|so|um+|uh+|"
    r"can you|could you|would you|will you|i want to|i would like to|i d like to|i need to|i wanna|"
    r"help me|tell me|show me|let me|how do i|i want|i need|my|a|an|the|me|for|about)\b")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", _FILLERS.sub(" ", simplify(text))).strip()


_LOOKUP_NORM: dict[str, str] = {}
for _phrase, _cmd in _LOOKUP.items():
    if (_n := _norm(_phrase)) and len(_n) >= 3:
        _LOOKUP_NORM.setdefault(_n, _cmd)


_EDIT_VERB = re.compile(r"\b(change|edit|update|correct|fix|modify|amend)\b", re.I)
_EDIT_TARGET = re.compile(
    r"\b(?:my|the)?\s*(?:initial|personal|profile|saved|setup|set-up)?\s*"
    r"(details|profile|info|information|name|salary|basic salary|contract salary|pay amount|"
    r"work type|type of work|kind of work|job type|sector|line of work|country|home country|nationality|"
    r"visa type|visa expiry|visa date|expiry date|journey stage|stage)\b", re.I)
_EDIT_NOT = re.compile(r"\b(employer|boss|company|agency|agent|sponsor|they|he|she|paid|deduct\w*|cut|reduced?)\b", re.I)
_EDIT_FIELD = {"name": "name", "salary": "salary", "basic salary": "salary", "contract salary": "salary", "pay amount": "salary",
               "work type": "sector", "type of work": "sector", "kind of work": "sector", "job type": "sector", "sector": "sector",
               "line of work": "sector", "country": "country", "home country": "country", "nationality": "country",
               "visa type": "visa", "visa expiry": "expiry", "visa date": "expiry", "expiry date": "expiry",
               "journey stage": "stage", "stage": "stage"}


_ASK_MINE = re.compile(
    r"^\W*(?:what(?:'s| is| are)|whats|show(?: me)?|tell me|how much is|when does)\s+my\s+"
    r"(?:saved\s+|current\s+)?(name|salary|basic salary|basic|contract salary|pay|details|profile|info|information|"
    r"job|work|type of work|sector|country|home country|visa|visa expiry|visa type)\b", re.I)


_CONTRACT_HELP = re.compile(
    r"\b(what|how|where|who)\b.{0,40}\b(do|should|can|to)\b.{0,60}\b(substit\w*|subst\w*|contract switch\w*|"
    r"switched contract|contract (?:is )?(?:different|worse|changed|lower|less))\b"
    r"|\b(substit\w*|contract switch\w*)\b.{0,40}\b(what (?:do|should|can) i|how (?:do|can) i|report|complain)\b", re.I)
_QUESTION = re.compile(r"\?\s*$|^\W*(what|how|why|can|could|is|are|should|where|when|do|does|will|who|which)\b", re.I)


def asks_own_details(text: str) -> bool:
    """'what is my basic salary?' / 'what's my name' -> show her saved details."""
    return len(text or "") <= 80 and bool(_ASK_MINE.search(text or ""))


def edit_request(text: str) -> str | None:
    """'I want to change my name' -> 'name'; 'change my details' -> '' (whole profile); else None."""
    s = text or ""
    if len(s) > 100 or not _EDIT_VERB.search(s) or _EDIT_NOT.search(s):
        return None
    m = _EDIT_TARGET.search(s)
    if not m:
        return None
    return _EDIT_FIELD.get(m.group(1).lower(), "")


# "go to main menu", "take me back", "cancel", "never mind", "I changed my mind": leave whatever she's in.
_LEAVE = re.compile(
    r"^(?:(?:please|pls|ok|okay|no|just|can you|can i|i want to|i wanna|i d like to|i would like to|let me|let s|lets|let us|we can|now)\s+)*"
    r"(?:go\s+|take\s+me\s+|bring\s+me\s+|get\s+me\s+|show\s+me\s+|open\s+)?"
    r"(?:back(?:\s+to)?(?:\s+the)?(?:\s+main)?(?:\s+menu)?|to(?:\s+the)?(?:\s+main)?\s+menu|(?:the\s+)?main\s+menu|"
    r"(?:the\s+)?menu|home|start\s+over|cancel(?:\s+(?:that|this|it))?|never\s*mind|forget\s+(?:it|that|this)|"
    r"(?:i\s+)?changed\s+my\s+mind|stop\s+editing|exit|quit|leave\s+(?:it|this))"
    r"(?:\s+(?:please|pls|now|instead|thanks|thank you))*$")


# "Will my employer know I'm talking to you?", "is this private?", "who can see my messages?"
_PRIVACY_Q = re.compile(
    r"\b(will|would|can|could|does|do|might|may|is there)\b.{0,25}"
    r"\b(employer|boss|sponsor|company|kafeel|agency|agent|manager|supervisor|police|government)\b.{0,30}"
    r"\b(know|find out|found out|see (?:this|it|that|our|my (?:chat|messages?))|read (?:this|it|our|my)|"
    r"be told|be informed|get told|notif\w*|aware|track|spy|monitor)\b"
    r"|\b(is|are)\s+(this chat|this app|rafiq|you|our chat|talking to you|my (?:chat|messages?|data|details))\s+(private|safe|secret|confidential|secure)\b"
    r"|\bwho\s+(can|will|else)\s+(see|read)\b"
    r"|\b(get|be)\s+(in\s+)?trouble\s+for\s+(using|talking|messaging|writing)\b", re.I)
# "I sent my employer a letter 7 days ago and no reply", "boss ignored my letter"
_NO_REPLY = re.compile(
    r"\b(letter|message|email|request)\b.{0,60}\b(no (?:reply|response|answer)|not (?:replied|responded|answered|paid)|"
    r"(?:didn\W?t|did not|hasn\W?t|has not|haven\W?t|never) (?:reply|replied|respond\w*|answer\w*|pay|paid)|ignor\w*)\b"
    r"|\b(employer|boss|company|sponsor)\b.{0,40}\b(ignor\w*|no (?:reply|response|answer)|not (?:replied|responded|answered))\b.{0,40}\bletter\b", re.I)


# "An agent wants AED 3000 for a Dubai work visa": a question about a fee, not an offer to paste.
_FEE_ASK = re.compile(
    r"\b(agent|agency|recruit\w*|broker|office|sponsor|employer|company|boss|they|he|she|someone|manpower)\b.{0,40}"
    r"\b(wants?|wanted|ask\w*|charg\w*|demand\w*|told me to pay|requir\w*|need\w*|says? i (?:must|should|have to) pay)\b"
    r".{0,40}(\d|\b(money|fee|fees|payment)\b).{0,50}\b(visa|work permit|job|placement|processing|medical|ticket|flight)\b"
    r"|\b(pay|paying|paid)\b.{0,30}(\d).{0,30}\b(for|to get)\b.{0,20}\b(visa|work permit|job|placement)\b", re.I)
# "I have worked for 3 years and want to resign, calculate my gratuity"
_GRATUITY = re.compile(r"\b(gratuity|gratuty|graduity|end[- ]of[- ]service|final settlement|eosb)\b", re.I)


# "I came for a driver job, now I'm doing cleaning": a different job from the one she was hired for.
_JOB_SWITCH = re.compile(
    r"\b(came|come|hired|recruited|brought|promised|offered|applied|employed|contracted|signed)\b.{0,25}\b(as|for|to be)\b.{1,40}"
    r"\b(now|but|instead|they|here)\b.{0,30}\b(doing|do|working|work as|making me|made me|forc\w*|told me to|"
    r"put me|clean\w*|cook\w*|labou?r\w*|housemaid|maid|security|construction)\b"
    r"|\b(different|another|other|wrong)\s+(job|work|position)\b.{0,40}\b(promised|offered|hired|came for|contract|agreed)\b"
    r"|\bnot the (?:job|work) (?:i|we) (?:was |were )?(?:promised|offered|hired|came|applied)\b", re.I)
# Common questions outside Rafiq's work ("what is the weather in Dubai?"): a polite redirect, not "I didn't understand".
_OFF_TOPIC = re.compile(
    r"\b(weather|temperature|forecast|rain(?:ing)?|humid\w*|football|soccer|cricket|match score|premier league|"
    r"world cup|movie|movies|film|netflix|song|music|recipe|cook (?:rice|chicken)|joke|horoscope|lottery numbers|"
    r"bitcoin price|stock price|who won|news today|election|president of|prime minister|homework|"
    r"capital of|tell me a story|write (?:a|me a) poem)\b", re.I)
_WORK_WORDS = re.compile(r"\b(employer|boss|salary|pay|paid|work(?:ing)?|job|visa|contract|room|accommodation|"
                         r"camp|site|heat|outside|overtime|sick|hurt|injur\w*|agent|company|sponsor|passport)\b", re.I)
# ---- Plain, short words (most workers don't write full sentences) -------------------------------
_SENT_HOME = re.compile(
    r"\b(say|says|said|saying|told|tell)\b.{0,15}\b(go home|go back home|go back|get out|don'?t come|dont come|no more job|finish(ed)? job)\b"
    r"|\b(fired|terminated|sacked|kicked (?:me )?out|chased (?:me )?away|sent (?:me )?home|lost my job|finish(?:ed)? my contract)\b", re.I)
_LEAVE_JOB = re.compile(
    r"\b(want|wanna|need|like|would like|planning)\s+(to\s+)?(leave|quit|resign|stop|go from|run from|change)\b.{0,15}"
    r"\b(this |my |the |from )?(job|work|company|employer|boss|madam|here|place)\b"
    r"|\btired (of|with) (this |my |the )?(job|work|company|boss|employer|madam|place)\b"
    r"|\b(can i|how (?:do|can) i|how to|i want to|i wanna)\s+(leave|quit|resign)\b", re.I)
_SIGN_PAPER = re.compile(
    r"\b(sign|signing|signature)\b.{0,40}\b(don'?t|dont|do not|cannot|can'?t|not)\s+(understand|read|know)\b"
    r"|\b(sign|signing)\b.{0,30}\b(arabic|forc\w*|pressure|must|or else|quickly)\b"
    r"|\b(forc\w*|pressur\w*|making me|want me to|saying)\s+(me\s+)?(to\s+)?sign\b", re.I)
_OVERTIME_PLAIN = re.compile(
    r"\b(\d{1,2}|many|long|extra)\s*(hours?|hrs?)\b.{0,30}\b(no|not|without|never)\b.{0,12}\b(extra|overtime|more|ot|pay|paid|money)\b"
    r"|\bno (overtime|ot|extra) (money|pay|salary)\b|\b(overtime|ot)\b.{0,15}\b(not|no|never)\s+(paid|pay|given|give)\b", re.I)
_UNPAID_PLAIN = re.compile(
    r"\b(boss|employer|company|madam|sponsor|kafeel|they|he|she|manager)\b.{0,20}\b(not|no|never|don'?t|dont|didn'?t|didnt|refus\w*|stop(?:ped)?)\s+"
    r"(pay|paying|paid|give|giving)\b(?!.{0,15}(passport|phone))"
    r"|\b(salary|money|pay|payment|wages?)\b.{0,15}\b(gone|missing|where|late|delay\w*|not (?:come|came|coming|reach\w*|arrive\w*)|no come|never came)\b"
    r"|\b(no|without)\s+(salary|pay|wages?)\b", re.I)
_WRONG_PAY = re.compile(
    r"\b(salary|money|pay|payment|wages?)\b.{0,15}\b(not correct|incorrect|wrong|less|short|cut|reduc\w*|not (?:full|complete|right|enough))\b"
    r"|\b(cut|deduct\w*|reduc\w*)\b.{0,15}\b(my )?(salary|money|pay)\b", re.I)
# Help without saying what with: "can u help me please am suffering", "i dont no what to do", "my company is cheating me"
_NEED_HELP = re.compile(
    r"\b(suffer\w*|struggl\w*|stress\w*|cheat\w*|big problem|have a problem|got a problem|having problem|"
    r"(don'?t|dont|do not) (know|no) what to do|what (?:can|should|do) i do|help me please|please help|pls help|plz help|can u help|can you help)\b", re.I)

# "Can I use Rafiq without giving my name?", "can i stay anonymous"
_ANON = re.compile(r"\b(without|no need|don'?t|dont|not)\b.{0,20}\b(giv\w*|tell\w*|shar\w*|us\w*)?\s*(my\s+)?(real\s+)?(name|identity|id|details)\b"
                   r"|\banonymous\w*\b|\bhide my (name|identity)\b", re.I)
TOPIC_ROUTE = {"gratuity": "pay", "job_fee": "job_safety", "job_switch": "tasks", "off_topic": "menu",
               "sent_home": "menu", "leave_job": "menu", "sign_paper": "menu", "overtime_calc": "pay",
               "salary_late": "pay", "wage_check": "pay", "need_help": "menu", "privacy_general": "menu"}


def need_help(text: str) -> bool:
    return len(text or "") <= 160 and bool(_NEED_HELP.search(text or ""))


def topic_from_text(text: str) -> str | None:
    """A clear topic in her own words. Checked before treating a message as 'the offer you asked for'."""
    s = text or ""
    if len(s) > 400:
        return None
    if _GRATUITY.search(s):
        return "gratuity"
    if _FEE_ASK.search(s):
        return "job_fee"
    if _JOB_SWITCH.search(s):
        return "job_switch"
    if len(s) <= 200:
        for pattern, cmd in ((_SENT_HOME, "sent_home"), (_SIGN_PAPER, "sign_paper"), (_LEAVE_JOB, "leave_job"),
                             (_OVERTIME_PLAIN, "overtime_calc"), (_WRONG_PAY, "wage_check"), (_UNPAID_PLAIN, "salary_late")):
            if pattern.search(s):
                return cmd
    # Last: only short messages with no sign of a work problem ("rain" in "my room leaks when it rains" stays a problem).
    if len(s) <= 120 and _OFF_TOPIC.search(s) and not _WORK_WORDS.search(s):
        return "off_topic"
    return None


def detect_command(text: str) -> str | None:
    s = simplify(text)
    if s in _LOOKUP:
        return _LOOKUP[s]
    raw = text or ""
    if len(raw) <= 200 and _PRIVACY_Q.search(raw):
        return "privacy_safe"
    if len(raw) <= 200 and _ANON.search(raw) and re.search(r"\b(rafiq|you|this|use|chat|app|bot)\b", raw, re.I):
        return "privacy_general"
    if len(raw) <= 200 and _NO_REPLY.search(raw):
        return "letter_no_reply"
    if len(s) <= 50 and _LEAVE.match(s):
        return "menu"
    if len(s) > 80:          # long messages are content, not commands
        return None
    n = _norm(text)
    return _LOOKUP_NORM.get(n) if len(n) >= 3 else None


_FUZZY_KEYS = [k for k in _LOOKUP_NORM if len(k) >= 6]


def fuzzy_phrase(text: str) -> str | None:
    """Typos in a short command ("overtym calculater", "wage chek"): the closest known phrase,
    only when it's a near match. Used only when nothing else matched, so names and answers aren't touched."""
    n = _norm(text)
    if not 6 <= len(n) <= 40 or len(n.split()) > 4 or any(ch.isdigit() for ch in n):
        return None
    import difflib

    best = difflib.get_close_matches(n, _FUZZY_KEYS, n=1, cutoff=0.8)
    return best[0] if best else None


def fuzzy_command(text: str) -> str | None:
    p = fuzzy_phrase(text)
    return _LOOKUP_NORM[p] if p else None


def _rule_route(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    user = state["user"]
    msg = state["incoming"]
    settings = ctx(config).get("settings")
    command = detect_command(state.get("text", "")) if msg.kind == "text" else None
    bid = msg.button_id or ""
    prefix = bid.split(":", 1)[0] if bid else ""

    # Safety net, before anything else (even mid-setup): mentions of suicide or
    # self-harm always get support lines first. Nothing is stored about it.
    if msg.kind == "text" and crisis_intent(state.get("text", "")):
        return {"command": "crisis", "route": "social"}
    # Same for abuse, confinement, forced work or trafficking.
    # Protection early warning: several exploitation signs together (or one severe
    # sign with another) go to the Protection agent, even mid-setup.
    if msg.kind == "text" and needs_protection(state.get("text", "")):
        return {"command": "warning", "route": "protection"}
    if prefix == "pro":
        return {"command": command, "route": "protection"}
    if msg.kind == "text" and unsafe_intent(state.get("text", "")):
        return {"command": "unsafe_detected", "route": "help"}
    # One serious sign on its own ("my employer took my passport", "my boss hit me"):
    # a calm, clear answer and "are you safe?", before any other topic.
    if msg.kind == "text" and single_sign(state.get("text", "")):
        return {"command": "single", "route": "protection"}

    # "I'd like to change my details / my name / my salary": open the profile editor
    # (or the one field) instead of guessing. Only for people who finished setup.
    if msg.kind == "text" and user.consent_status == "granted" and user.step not in ("new", "consent", "name", "sector",
                                                                                     "country", "country_other", "salary", "summary"):
        field = edit_request(state.get("text", ""))
        if field is not None:
            return {"command": f"edit_field:{field}" if field else "edit", "route": "menu"}
        if user.step == "ready" and not command and asks_own_details(state.get("text", "")):
            return {"command": "profile", "route": "menu"}
        # "my offer says 7000 but my contract says 4000": answer that question, wherever she is.
        if not user.step.startswith("task:contract") and looks_like_mismatch(state.get("text", "")):
            user.step = "ready"
            return {"command": "contract_gap", "route": "tasks"}
        # "What should I do if it's contract substitution?": the steps, not the document check again.
        if _CONTRACT_HELP.search(state.get("text", "")) and len(state.get("text", "")) <= 200:
            user.step = "ready"
            return {"command": "contract_help", "route": "tasks"}
        # "Is the above offer genuine or a scam?": about the offer she just sent.
        if asks_about_previous_offer(state.get("text", "")) and not looks_like_offer(state.get("text", "")):
            user.step = "ready"
            return {"command": "offer_followup", "route": "job_safety"}

    # Someone accepting a trusted-contact invite (often new to Rafiq), or removing themselves.
    if msg.kind == "text" and JOIN_RE.match(state.get("text", "")):
        return {"command": "sos_join", "route": "tasks"}
    if command == "sos_leave":
        return {"command": "sos_leave", "route": "tasks"}
    if user.step == "new":
        return {"command": None, "route": "onboarding"}

    # Privacy notice changed since the user agreed: ask again before anything else.
    current = getattr(settings, "privacy_policy_version", None)
    if user.consent_status == "granted" and current and user.consent_version != current and user.step == "ready":
        user.step, user.return_to = "consent", "ready"
        return {"command": None, "route": "onboarding", "reconsent": True}

    if user.step.startswith("task:") and bid and prefix != "task":
        user.step = "ready"     # tapped something else: leave the task
    if prefix in ("privacy", "delete"):
        return {"command": command, "route": "privacy"}
    if bid == "menu:job" or prefix == "job":
        return {"command": command, "route": "job_safety"}
    if bid == "menu:legal" or prefix in ("legal", "work", "post"):
        return {"command": command, "route": "stay_legal"}
    if bid == "menu:plan" or prefix == "plan":
        return {"command": command, "route": "departure"}
    if bid == "menu:arrive" or prefix == "arrive":
        return {"command": command, "route": "arrival"}
    if bid == "menu:pay" or prefix == "pay":
        return {"command": command, "route": "pay"}
    if bid == "menu:social" or prefix == "social":
        return {"command": command, "route": "social"}
    if bid == "menu:money" or prefix == "money":
        return {"command": command, "route": "money"}
    if user.consent_status == "granted" and (prefix in PREFIX_ROUTES or bid == "menu:grow"):
        return {"command": "hub" if bid == "menu:grow" else command, "route": PREFIX_ROUTES.get(prefix, "services")}
    if user.step.startswith(("pay:await_wc", "pay:ot:", "pay:wc:", "pay:gr:")) and msg.kind == "text" \
            and user.consent_status == "granted":
        # An answer to a calculator question. A different request without numbers ("overtime", "menu")
        # leaves the question; numbers are always an answer ("contract 1800" is not the Contract Shield).
        has_num = any(ch.isdigit() for ch in state.get("text", ""))
        if not has_num and not command and (topic := topic_from_text(state.get("text", ""))):
            user.step = "ready"
            return {"command": topic, "route": TOPIC_ROUTE[topic]}
        if command in ("menu", "stop", "start", "greeting", "help", "privacy", "export", "delete") or (command and not has_num):
            user.step = "ready"
        else:
            return {"command": "gratuity_input", "route": "pay"}
    step_prefix = user.step.split(":", 1)[0]
    if step_prefix in PREFIX_ROUTES and ":" in user.step and user.consent_status == "granted":
        if msg.kind == "text" and command and not user.step.startswith(("rnw:sms:", "pay:await_wc", "pay:ot:", "pay:wc:", "pay:gr:")):
            user.step = "ready"
        else:
            return {"command": "step_input", "route": PREFIX_ROUTES[step_prefix]}
    if (msg.kind == "text" and user.step == "ready" and user.consent_status == "granted"
            and looks_official(state.get("text", ""))):
        return {"command": "rnw_sms", "route": "renewals"}      # a forwarded ICP/GDRFA/Amer status message
    if (msg.kind == "text" and user.step == "ready" and user.consent_status == "granted"
            and _SENT_HOME.search(state.get("text", "")) and len(state.get("text", "")) <= 200):
        return {"command": "sent_home", "route": "menu"}       # "boss say go home no salary": what she's owed first
    if (msg.kind == "text" and user.step == "ready" and user.consent_status == "granted"
            and looks_like_shortfall(state.get("text", "")) and not looks_like_offer(state.get("text", ""))):
        return {"command": "wage_check", "route": "pay"}        # "I was supposed to get 1800 but only got 1000"
    if prefix == "life" and user.consent_status == "granted":
        return {"command": command, "route": "life"}
    if prefix == "case" and user.consent_status == "granted":
        return {"command": command, "route": "cases"}
    if user.step.startswith("case:") and user.consent_status == "granted":
        if msg.kind == "text" and command:
            user.step = "ready"
        else:
            return {"command": "case_input", "route": "cases"}
    if (bid == "menu:tasks" or prefix == "task") and user.consent_status == "granted":
        return {"command": command, "route": "tasks"}
    # A shared location is only ever used for an SOS.
    if msg.kind == "location" and user.consent_status == "granted":
        return {"command": "location", "route": "tasks"}
    # Waiting for an answer to a task question: a known command leaves the task;
    # anything else (text, photo, PDF) is the answer.
    if user.step.startswith("task:"):
        if msg.kind == "text" and command:
            user.step = "ready"
        else:
            return {"command": "task_input", "route": "tasks"}
    if (bid == "menu:help" or prefix == "help") and user.step not in nodes.ONBOARDING_STEPS:
        return {"command": command, "route": "help"}
    if prefix in ("menu", "profile"):
        return {"command": command, "route": "menu"}

    # Modules 2-5: waiting for a job offer / a medicine / a date. Global
    # commands still work; anything else is the thing we're waiting for.
    if (user.step.startswith(WAITING_STEPS) and msg.kind == "text" and not command
            and not looks_like_offer(state.get("text", ""))):
        if topic := topic_from_text(state.get("text", "")):
            user.step = "ready"
            return {"command": topic, "route": TOPIC_ROUTE[topic]}
        if user.consent_status == "granted" and looks_like_shortfall(state.get("text", "")):
            user.step = "ready"
            return {"command": "wage_check", "route": "pay"}
    if user.step.startswith(("job:", "legal:", "plan:", "arrive:", "pay:", "money:")):
        if command in PRIVACY_COMMANDS:
            return {"command": command, "route": "privacy"}
        if command in PLAN_COMMANDS:
            return {"command": command, "route": "departure"}
        if _is_arrival(command):
            return {"command": command, "route": "arrival"}
        if command in PAY_COMMANDS:
            return {"command": command, "route": "pay"}
        if command in SOCIAL_COMMANDS:
            return {"command": command, "route": "social"}
        if command in MONEY_COMMANDS:
            return {"command": command, "route": "money"}
        if command in HELP_COMMANDS:
            return {"command": command, "route": "help"}
        if command in TASK_COMMANDS:
            user.step = "ready"
            return {"command": command, "route": "tasks"}
        if command in CASE_COMMANDS:
            user.step = "ready"
            return {"command": command, "route": "cases"}
        if command in LIFE_COMMANDS:
            user.step = "ready"
            return {"command": command, "route": "life"}
        if command in GROW_ROUTES:
            user.step = "ready"
            return {"command": command, "route": GROW_ROUTES[command]}
        if command in LEGAL_COMMANDS:
            user.step = "ready"
            return {"command": command, "route": "stay_legal"}
        if command in ("menu", "help", "profile", "stop", "start", "greeting", "agency", "job"):
            user.step = "ready"
            return {"command": command, "route": "job_safety" if command in ("agency", "job") else "menu"}
        if user.step.startswith("legal:"):
            return {"command": "medicine", "route": "stay_legal"}
        if user.step.startswith("plan:"):
            return {"command": "travel_date", "route": "departure"}
        if user.step.startswith("arrive:"):
            return {"command": "arrival_date", "route": "arrival"}
        if user.step.startswith("pay:"):
            return {"command": "gratuity_input", "route": "pay"}
        if user.step.startswith("money:"):
            return {"command": "money_input", "route": "money"}
        return {"command": "offer", "route": "job_safety"}

    if user.step != "ready":
        if command in ALWAYS_AVAILABLE:
            return {"command": command, "route": "privacy" if command in PRIVACY_COMMANDS else "menu"}
        if command in ("menu", "greeting", "profile", "stop", "start") and user.consent_status == "granted":
            return {"command": command, "route": "menu"}
        return {"command": command, "route": "onboarding"}

    if command in PRIVACY_COMMANDS:
        return {"command": command, "route": "privacy"}
    if command in ("job", "agency"):
        return {"command": command, "route": "job_safety"}
    if command in LEGAL_COMMANDS:
        return {"command": command, "route": "stay_legal"}
    if command in PLAN_COMMANDS:
        return {"command": command, "route": "departure"}
    if _is_arrival(command):
        return {"command": command, "route": "arrival"}
    if command in PAY_COMMANDS:
        return {"command": command, "route": "pay"}
    if command in SOCIAL_COMMANDS:
        return {"command": command, "route": "social"}
    if command in MONEY_COMMANDS:
        return {"command": command, "route": "money"}
    if command in HELP_COMMANDS:
        return {"command": command, "route": "help"}
    if command in TASK_COMMANDS:
        return {"command": command, "route": "tasks"}
    if command in CASE_COMMANDS:
        return {"command": command, "route": "cases"}
    if command in LIFE_COMMANDS and user.consent_status == "granted":
        return {"command": command, "route": "life"}
    if command in GROW_ROUTES and user.consent_status == "granted":
        return {"command": command, "route": GROW_ROUTES[command]}
    if command:
        return {"command": command, "route": "menu"}
    if msg.kind == "text" and looks_like_offer(state.get("text", "")):
        return {"command": "offer", "route": "job_safety", "auto_offer": True}
    if msg.kind == "text" and user.consent_status == "granted" and (topic := topic_from_text(state.get("text", ""))):
        return {"command": topic, "route": TOPIC_ROUTE[topic]}
    if msg.kind == "text" and vague_offer(state.get("text", "")):
        return {"command": "offer_vague", "route": "job_safety"}
    if msg.kind == "text" and (intent := legal_intent(state.get("text", ""))):
        return {"command": intent, "route": "stay_legal"}
    if msg.kind == "text" and (intent := money_intent(state.get("text", ""))):
        return {"command": intent, "route": "money"}
    if msg.kind == "media" and msg.media_type in ("image", "document"):
        return {"command": "offer", "route": "job_safety"}  # a photo/PDF is most likely an offer to check
    # Last try before "I didn't understand": a short command with a typo ("overtym calculater").
    if msg.kind == "text" and user.step == "ready" and not state.get("_fuzzy"):
        phrase = fuzzy_phrase(state.get("text", ""))
        if phrase:
            return _rule_route({**state, "text": phrase, "_fuzzy": True}, config)  # type: ignore[typeddict-item]
    return {"command": None, "route": "fallback"}


async def route(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """The orchestrator: decides the specialist, then records which agent handled it."""
    decided = await _decide(state, config)
    from app.agent.agents import agent_for

    agent = agent_for(decided.get("route", "fallback"), decided.get("command"), state["incoming"].button_id,
                      state["user"].step)
    events = decided.get("events", state.get("events", []))
    return {**decided, "agent": agent, "events": [*events, ("handled_by", agent)]}


# Steps where Rafiq waits for one thing (an offer, a medicine name, a date, an amount).
WAITING_STEPS = ("job:", "legal:", "plan:", "arrive:", "money:")
# What each waiting step does with a message it treats as the answer.
_STEP_DEFAULT = {"job:": "offer", "legal:": "medicine", "plan:": "travel_date", "arrive:": "arrival_date",
                 "money:": "money_input"}


def _in_calculator(step: str) -> bool:
    return step.startswith(("pay:await_wc", "pay:ot:", "pay:wc:", "pay:gr:"))


async def _decide(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Rules first (fast, predictable, safety nets). Only if they don't recognise
    a typed message does the AI pick a topic, from a fixed list (app/agent/intent.py)."""
    decided = _rule_route(state, config)
    user, msg = state["user"], state["incoming"]
    text = state.get("text", "")
    # A real question typed in the middle of something else ("how do I complain about my boss?" while a
    # calculator waits for a number): let the AI see if it's about another topic, instead of treating it
    # as a wrong answer. Never during first-time setup, never for safety routes, never for number answers.
    mid_question = (msg.kind == "text" and user.step != "ready" and user.consent_status == "granted"
                    and user.step not in ("new", "consent") and not user.step.startswith(("summary", "edit"))
                    and decided.get("route") not in ("social", "protection", "help", "privacy", "menu")
                    and (_QUESTION.search(text or "") or (_in_calculator(user.step) and len((text or "").split()) >= 4))
                    and not any(ch.isdigit() for ch in text or ""))
    prefix = next((p for p in WAITING_STEPS if user.step.startswith(p)), None)
    words = (text or "").split()
    waiting_other = (msg.kind == "text" and prefix is not None and decided.get("command") == _STEP_DEFAULT[prefix]
                     and user.consent_status == "granted" and not looks_like_offer(text or "")
                     # an offer can be short; a medicine name or a date is a few words, so only longer messages
                     and (prefix == "job:" or len(words) >= 4))
    if waiting_other:
        from app.agent.intent import understand
        from app.config import get_settings

        cfg = ctx(config)
        found = await understand(text, user=user, cfg=cfg, settings=cfg.get("settings") or get_settings())
        if found is not None and found.route != decided.get("route"):
            user.step = "ready"
            return {"command": found.command, "route": found.route, "inferred_topic": found.topic,
                    "events": [*state.get("events", []), ("intent_ai", found.command)]}
        return decided
    if not mid_question and (decided.get("route") != "fallback" or msg.kind != "text" or user.step != "ready"):
        return decided
    from app.agent.intent import understand
    from app.config import get_settings

    cfg = ctx(config)
    found = await understand(text, user=user, cfg=cfg, settings=cfg.get("settings") or get_settings())
    if found is None:
        if decided.get("route") == "fallback" and need_help(text):
            return {"command": "need_help", "route": "menu"}
        return decided
    if mid_question:
        user.step = "ready"                    # she moved on: leave the old question
    return {"command": found.command, "route": found.route, "inferred_topic": found.topic,
            "events": [*state.get("events", []), ("intent_ai", found.command)]}


def _pick(state: AgentState) -> str:
    return state["route"]


@lru_cache
def build_graph():  # type: ignore[no-untyped-def]
    g = StateGraph(AgentState)
    g.add_node("route", route)
    g.add_node("onboarding", nodes.onboarding)
    g.add_node("menu", nodes.menu)
    g.add_node("privacy", nodes.privacy)
    g.add_node("fallback", nodes.fallback)
    g.add_node("job_safety", job_safety)
    g.add_node("stay_legal", stay_legal)
    g.add_node("departure", departure)
    g.add_node("arrival", arrival)
    g.add_node("pay", pay)
    g.add_node("social", social)
    g.add_node("money", money)
    g.add_node("help", help_node)
    g.add_node("tasks", tasks)
    g.add_node("cases", cases)
    g.add_node("protection", protection)
    g.add_node("life", life)
    for name, fn in (("renewals", renewals), ("growth", growth), ("housing", housing), ("health", health), ("career", career), ("services", services)):
        g.add_node(name, fn)
    g.add_edge(START, "route")
    routes = ["onboarding", "menu", "privacy", "fallback", "job_safety", "stay_legal", "departure", "arrival", "pay", "social", "money", "help", "tasks", "cases", "protection", "life", "growth", "housing", "health", "career", "services", "renewals"]
    g.add_conditional_edges("route", _pick, routes)
    for n in routes:
        g.add_edge(n, END)
    return g.compile()
