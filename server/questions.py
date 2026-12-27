"""Understands a question typed by the admin.

Code finds the person, the dates and other exact things. The small language model on this PC only
chooses the topic from a fixed list. Without the model, simple keywords choose it.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from difflib import get_close_matches

TOPICS = ("alerts", "risk", "activity", "usual", "computers", "other")
SUBJECTS = ("usb", "sent", "files", "passwords", "hours", "computer", "none")

SCHEMA = {"type": "object", "required": ["topic", "subject"], "properties": {
    "topic": {"type": "string", "enum": list(TOPICS)}, "subject": {"type": "string", "enum": list(SUBJECTS)}}}

PROMPT = """You sort questions from a security admin. Choose one topic and one subject.

Topics:
- alerts: which alerts there are, or why someone was flagged or looks suspicious
- risk: who is most risky or should be checked first, or whether someone's risk is going up or down
- activity: what someone did, or who did something, such as using USB drives, sending data or opening files
- usual: what is normal for someone, such as their usual working hours
- computers: whether computers are reporting, silent or in use
- other: anything else, such as general knowledge, advice, personal details, or requests to change, block or delete something

Subjects, only for activity:
- usb: USB drives, sticks, copying files to them
- sent: data sent, uploads, internet use
- files: files opened or read
- passwords: wrong passwords, failed logins
- hours: working late, at night or at strange times
- computer: using someone else's or a different computer
- none: everything, or another topic

Examples:
Why was this employee flagged? {{"topic": "alerts", "subject": "none"}}
Is this employee up to something bad? {{"topic": "alerts", "subject": "none"}}
Anything serious today? {{"topic": "alerts", "subject": "none"}}
Who worries you the most? {{"topic": "risk", "subject": "none"}}
Is this employee getting worse? {{"topic": "risk", "subject": "none"}}
What did this employee do yesterday? {{"topic": "activity", "subject": "none"}}
Who copied things to a stick last week? {{"topic": "activity", "subject": "usb"}}
Who worked at night? {{"topic": "activity", "subject": "hours"}}
When does this employee normally start? {{"topic": "usual", "subject": "none"}}
Are all PCs sending logs? {{"topic": "computers", "subject": "none"}}
Lock the account of this employee. {{"topic": "other", "subject": "none"}}
What is the phone number of this employee? {{"topic": "other", "subject": "none"}}
Good morning! {{"topic": "other", "subject": "none"}}
How do I stop phishing? {{"topic": "other", "subject": "none"}}

Question: {question}
Answer:"""


class Unclear(Exception):
    """The question can't be answered. The message tells the admin why."""


@dataclass(frozen=True)
class Period:
    start: date
    end: date
    everything: bool = False


@dataclass(frozen=True)
class Question:
    topic: str
    subject: str = "none"
    user: str | None = None
    period: Period | None = None
    department: str | None = None
    level: str | None = None
    state: str | None = None           # "open" or "false" (marked as a false alarm)
    alert_id: int | None = None
    top: int | None = None
    by: str = "code"                   # Who chose the topic: "model", "keywords" or "code"


# --- Time ---

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SPELLING = ("yesterday", "today", "weekend", *WEEKDAYS, *(m for m in MONTHS if len(m) > 5))
SMALL = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}

_month = r"(?P<{0}>" + "|".join(f"{m[:3]}(?:{m[3:]})?" if m != "september" else "sept?(?:ember)?" for m in MONTHS) + r")\b\.?"
_day = r"(?P<{0}>\d{{1,2}})(?:st|nd|rd|th)?"
_year = r"(?:,?\s+(?P<{0}>20\d\d))?"


def _date(n: str) -> str:
    """A pattern for one date. Its groups end in n."""
    return (rf"(?:(?P<y{n}>20\d\d)-(?P<mo{n}>\d\d)-(?P<da{n}>\d\d)"
            rf"|(?P<sd{n}>\d{{1,2}})[/.](?P<sm{n}>\d{{1,2}})(?:[/.](?P<sy{n}>20\d\d))?"
            rf"|{_day.format('d1' + n)}(?:\s+of)?\s+{_month.format('m1' + n)}{_year.format('y1' + n)}"
            rf"|{_month.format('m2' + n)}\s+(?:the\s+)?{_day.format('d2' + n)}\b{_year.format('y2' + n)}"
            rf"|(?P<w{n}>{'|'.join(WEEKDAYS)})|(?P<r{n}>today|yesterday))")


ONE = re.compile(rf"\b(?P<last>last\s+|previous\s+)?{_date('a')}\b")
RANGE = re.compile(rf"\b(?:from\s+|between\s+)?{_date('a')}\s*(?:to|until|till|and|-)\s*{_date('b')}\b")
SHORT_RANGE = re.compile(rf"\b(?:from\s+|between\s+)?(?P<first>\d{{1,2}})(?:st|nd|rd|th)?\s*(?:to|until|till|and|-)\s*{_date('b')}\b")
SINCE = re.compile(rf"\b(?:since|after|from)\s+(?:last\s+)?{_date('a')}\b")
WHOLE_MONTH = re.compile(rf"\b(?:(?:in|during|of|for|since)\s+(?:last\s+)?|last\s+){_month.format('m')}{_year.format('y')}")
LAST_N = re.compile(r"\b(?:last|past|previous|recent)\s+(?P<n>\d{1,3}|couple(?: of)?|few)?\s*(?P<unit>day|week|month)s?\b")
AGO = re.compile(r"\b(?P<n>\d{1,3}|an?)\s+(?P<unit>day|week)s?\s+ago\b")


def _make(year, month: int, day: int, today: date) -> date:
    """Without a year, the most recent one is meant."""
    try:
        if year:
            return date(int(year), month, day)
        this = date(today.year, month, day)
        return this if this <= today else date(today.year - 1, month, day)
    except ValueError:
        raise Unclear("That date doesn't exist.") from None


def _read_date(m: re.Match, n: str, today: date, last: bool = False) -> date:
    g = m.groupdict()
    month = lambda text: next(i for i, name in enumerate(MONTHS, 1) if name.startswith(text[:3]))
    if g["r" + n]:
        return today - timedelta(days=g["r" + n] == "yesterday")
    if g["w" + n]:
        back = (today.weekday() - WEEKDAYS.index(g["w" + n])) % 7
        return today - timedelta(days=7 if last and not back else back)
    if g["mo" + n]:
        return _make(g["y" + n], int(g["mo" + n]), int(g["da" + n]), today)
    if g["sm" + n]:
        return _make(g["sy" + n], int(g["sm" + n]), int(g["sd" + n]), today)
    if g["m1" + n]:
        return _make(g["y1" + n], month(g["m1" + n]), int(g["d1" + n]), today)
    return _make(g["y2" + n], month(g["m2" + n]), int(g["d2" + n]), today)


def _month_of(day: date) -> Period:
    first = day.replace(day=1)
    return Period(first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1))


def find_period(text: str, today: date) -> tuple[Period | None, str]:
    """The time a question is about, and the question without it. Expects small letters."""
    def without(m: re.Match) -> str:
        return text[:m.start()] + " " + text[m.end():]

    def between(start: date, end: date, m: re.Match) -> tuple[Period, str]:
        if start > end:
            raise Unclear("The first date comes after the last one.")
        if start > today:
            raise Unclear("That time hasn't happened yet.")
        return Period(start, min(end, today)), without(m)

    monday = today - timedelta(days=today.weekday())
    if m := re.search(r"\b(?:tomorrow|next (?:day|week|month|year|weekend))\b", text):
        raise Unclear("I can only look at what has already happened.")
    if m := re.search(r"\b(?:last|past|previous)\s+(?:\d+\s+)?(?:hour|minute)s?\b|\b(?:hour|minute)s? ago\b", text):
        raise Unclear("I can only look at whole days, such as today or yesterday.")
    if m := RANGE.search(text):
        return between(_read_date(m, "a", today), _read_date(m, "b", today), m)
    if m := SHORT_RANGE.search(text):
        end = _read_date(m, "b", today)
        if m["m1b"] or m["m2b"] or m["smb"]:
            return between(_make(end.year, end.month, int(m["first"]), today), end, m)
    if m := re.search(r"\b(?:the )?day before yesterday\b", text):
        return between(today - timedelta(days=2), today - timedelta(days=2), m)
    if m := re.search(r"\b(?:last night|overnight)\b", text):
        return between(today - timedelta(days=1), today, m)
    if m := re.search(r"\b(?:this|last|past|previous|over the|on the|at the|during the)\s+weekend\b", text):
        saturday = today - timedelta(days=(today.weekday() - 5) % 7)
        return between(saturday, saturday + timedelta(days=1), m)
    if m := AGO.search(text):
        n = 1 if m["n"].startswith("a") else int(m["n"])
        day = today - timedelta(days=n * (7 if m["unit"] == "week" else 1))
        return between(day, day, m)
    if m := re.search(r"\bsince\s+(?:the\s+)?(?:last|this)\s+(week|month)\b", text):
        first = monday if m[1] == "week" else today.replace(day=1)
        if "last" in m[0]:
            first = first - timedelta(days=7) if m[1] == "week" else _month_of(first - timedelta(days=1)).start
        return between(first, today, m)
    if m := re.search(r"\bthis (week|month|year)\b", text):
        return between({"week": monday, "month": today.replace(day=1), "year": today.replace(month=1, day=1)}[m[1]], today, m)
    if m := re.search(r"\b(?:last|previous) (week|month)\b", text):
        if m[1] == "week":
            return between(monday - timedelta(days=7), monday - timedelta(days=1), m)
        month = _month_of(today.replace(day=1) - timedelta(days=1))
        return between(month.start, month.end, m)
    if m := LAST_N.search(text):
        n = {"few": 3}.get(m["n"], 2) if m["n"] and not m["n"].isdigit() else int(m["n"] or 1)
        days = n * {"day": 1, "week": 7, "month": 30}[m["unit"]]
        if not days:
            raise Unclear("Choose at least 1 day.")
        return between(today - timedelta(days=days - 1), today, m)
    if m := SINCE.search(text):
        return between(_read_date(m, "a", today), today, m)
    if m := ONE.search(text):
        day = _read_date(m, "a", today, bool(m["last"]))
        return between(day, day, m)
    if m := WHOLE_MONTH.search(text):
        number = next(i for i, name in enumerate(MONTHS, 1) if name.startswith(m["m"][:3]))
        month = _month_of(_make(m["y"], number, 1, today))
        return between(month.start, today if "since" in m[0] else month.end, m)
    if m := re.search(r"\b(?:tonight|this (?:morning|afternoon|evening)|right now|currently)\b", text):
        return between(today, today, m)
    if m := re.search(r"\b(?:recently|lately|these days)\b", text):
        return between(today - timedelta(days=6), today, m)
    if m := re.search(r"\b(?:ever|all time|so far|in total|whole time)\b", text):
        return Period(date.min, today, True), without(m)
    return None, text


# --- People ---

def find_users(text: str, users: list[str]) -> tuple[list[str], str]:
    """Known employees named in a question, and the question with "this employee" instead.

    "emp 5" and "employee 5" also mean EMP005, if that is how the IDs look.
    """
    found: list[str] = []

    def named(user: str) -> str:
        if user not in found:
            found.append(user)
        return "this employee"

    for user in sorted(users, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(user)}(?![\w-])", lambda _: named(user), text, flags=re.IGNORECASE)
    ids = {(m[1].lower(), int(m[2])): user for user in users if (m := re.fullmatch(r"([A-Za-z]+)[-_]?(\d+)", user))}
    letters = {k[0] for k in ids}

    def loose(m: re.Match) -> str:
        prefix = m[1].lower()
        for p in ([prefix] if prefix in letters else letters):
            if (p, int(m[2])) in ids:
                return named(ids[p, int(m[2])])
        raise Unclear(f"I don't know an employee called {m[0].strip()}.")

    words = "|".join(sorted(map(re.escape, letters | {"employee", "emp", "user"}), key=len, reverse=True))
    return found, re.sub(rf"\b({words})(?:\s+(?:number|no\.?|id))?[\s#_-]*(\d+)\b", loose, text, flags=re.IGNORECASE)


# --- Topic ---

KEYWORDS = (  # The first that fits wins. Only used when the model isn't available
    ("other", r"\b(?:block|delete|remove|disable|lock|email|phone|salary|address|weather|how (?:do|can|should) i)\b"),
    ("computers", r"\b(?:computers?|pcs?|machines?|laptops?)\b.*\b(?:report\w*|silent|quiet|offline|online|on|off|running|working|use)\b|\b(?:silent|offline)\b"),
    ("usual", r"\b(?:usual|usually|normal|normally|typical|typically)\b"),
    ("risk", r"\brisk\w*|\bfirst\b|\bpriorit\w+|\bworse\b|\bmost (?:suspicious|dangerous)\b"),
    ("alerts", r"\balert\w*|\bflagged\b|\bsuspicious\b|\bwhy\b|\bfalse alarms?\b|\bwarnings?\b"),
    ("activity", r"\bwho\b|\bwhat did\b|\bdid\b|\bdo(?:ing)?\b|\bactivity\b|\bshow\b|\busb\b|\bfiles?\b"),
)
SUBJECT_WORDS = (
    ("usb", r"\busb\b|\bsticks?\b|\bdrives?\b|\bcop(?:y|ied)\b"), ("passwords", r"\bpasswords?\b|\bfailed\b"),
    ("sent", r"\bsen[dt]\w*|\bupload\w*|\bdata\b"), ("hours", r"\bnight\b|\blate\b|\bhours?\b|\bearly\b"),
    ("computer", r"\b(?:different|other|another|else's) (?:computers?|pcs?)\b"), ("files", r"\bfiles?\b|\bdocuments?\b"),
)


def by_keywords(text: str) -> tuple[str, str]:
    first = lambda options, default: next((name for name, words in options if re.search(words, text, re.IGNORECASE)), default)
    return first(KEYWORDS, "other"), first(SUBJECT_WORDS, "none")


# Exact enough that the model isn't needed. It once took "mark all alerts as false" for a question
ORDER = re.compile(r"^(?:please\s+|can you\s+|could you\s+)*(?:block|unblock|lock|unlock|delete|remove|disable|enable|mark|close|clear|"
                   r"send|add|create|change|set|reset|update|stop|start|turn|install|write|translate|ignore|forget)\b", re.IGNORECASE)
USUAL = re.compile(r"\b(?:usual|usually|normal|normally|typical|typically|regular|average)\b", re.IGNORECASE)
MORE_THAN_USUAL = re.compile(r"\bthan\s+(?:is\s+|their\s+|the\s+)?(?:usual|normal|average)\b", re.IGNORECASE)


def by_rule(text: str) -> tuple[str, str] | None:
    if ORDER.search(text):
        return "other", "none"
    if "this employee" in text and USUAL.search(text) and not MORE_THAN_USUAL.search(text):
        return "usual", "none"
    return None


def by_model(text: str, ask: Callable[[str], str]) -> tuple[str, str]:
    """Ask the model. Its answer can only be one of the choices."""
    try:
        reply = json.loads(ask(PROMPT.format(question=text)))
        topic, subject = reply["topic"], reply["subject"]
    except (ValueError, KeyError, TypeError):
        return by_keywords(text)
    return (topic, subject) if topic in TOPICS and subject in SUBJECTS else by_keywords(text)


# --- Everything together ---

NOT = re.compile(r"\b(?:not|never|no one|nobody|without|\w+n't)\b", re.IGNORECASE)
EXCEPT = re.compile(r"\b(?:except|besides|apart from|other than|excluding)\b", re.IGNORECASE)
LEVEL = re.compile(r"\b(high|medium|low)\b(?!\s+(?:on|in)\b)", re.IGNORECASE)


def understand(question: str, today: date, users: list[str], departments: set[str],
               choose: Callable[[str], tuple[str, str, str]]) -> Question:
    """`choose` picks the topic and subject, and says who picked them."""
    text = " ".join(question.replace("’", "'").split())
    found, masked = find_users(text, users)
    if len(found) > 1:
        raise Unclear("Please ask about one employee at a time.")
    user = found[0] if found else None

    rest = re.sub(r"[a-z]+", lambda m: (get_close_matches(m[0], SPELLING, 1, 0.8) or [m[0]])[0] if len(m[0]) > 4 else m[0], masked.lower())
    rest = re.sub(r"\b(?:" + "|".join(SMALL) + r")\b(?=\s+(?:days?|weeks?|months?|people|employees)\b)", lambda m: str(SMALL[m[0]]), rest)
    if alert := re.search(r"\balert\s*(?:number|no\.?|id)?\s*#?\s*(\d+)\b|#(\d+)\b", rest):
        return Question("alerts", alert_id=int(alert[1] or alert[2]))
    period, rest = find_period(rest, today)
    top = re.search(r"\b(?:top|first|worst|riskiest)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:most|riskiest|worst|highest|people|employees|persons)\b", rest)
    if top:
        rest = rest[:top.start()] + rest[top.end():]
    # Better no answer than one that quietly ignores half of the question
    if number := re.search(r"\d[\d.,:]*\s*(?:[ap]m\b|[kmgt]b\b|%)?", rest):
        raise Unclear(f'I don\'t know what to do with "{number[0].strip()}". I can use employees, dates, alert numbers and "top 5".')
    department = next((d for d in sorted(departments, key=len, reverse=True) 
                       if re.search(rf"\b{re.escape(d)}\b", masked, 0 if d == "IT" else re.IGNORECASE)), None)  # "it" is also a word

    known = by_rule(masked)
    topic, subject, by = (*known, "code") if known else choose(masked)
    if topic == "other":
        raise Unclear("I can't answer that kind of question.")
    if EXCEPT.search(masked) or NOT.search(masked) and (topic in ("alerts", "risk") or topic == "activity" and not user):
        raise Unclear('I can\'t answer questions with "not", "never" or "except".')
    if topic == "usual" and not user or topic == "activity" and not user and subject == "none":
        raise Unclear("Which employee do you mean? Add an ID, such as " + (users[0] if users else "EMP001") + ".")
    if user:
        department = None
    level = LEVEL.search(rest) if topic == "alerts" else None
    state = None
    if topic == "alerts":
        state = "false" if re.search(r"\bfalse alarms?\b", rest) else "open" if re.search(
            r"\b(?:open|unanswered|unreviewed|waiting|need\w* (?:a |my )?(?:look|attention|review))\b", rest) else None
    top_number = max(1, int(top[1] or top[2])) if top else None
    return Question(topic, subject if topic == "activity" else "none", user, period, department,
                    level[1].capitalize() if level else None, state, None, top_number, by)
