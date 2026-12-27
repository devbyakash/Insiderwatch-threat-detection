"""Explains an alert in a few plain sentences.

A fixed template always works. A small language model on this PC may rewrite it to read
better, but its text is shown only if every number and claim matches the template's facts.
Text that employees can choose, such as USB names, is never given to the model.
"""

import hashlib
import json
import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from .rules import RULES, Finding, megabytes

log = logging.getLogger("uvicorn.error")

EVERYONE = "All computers"
SOMEONE = "The employee"           # The model never sees who it is
MAIN_SIGNS = 3                     # More would not fit in 2 or 3 sentences
MAX_WORDS, MAX_SENTENCES = 90, 4
TRIES = 2
VERSION = 1                        # Raise this after changing the prompt or the checks
STILL_OPEN = 20                    # Seconds. The page asks every 5, so after this it was closed
SETTLED = 10                       # An alert that is still growing must be quiet this long first
RETRY = 30                         # Seconds to wait when the model can't be reached

PROMPT = """You help a security admin. Rewrite the facts below as 2 or 3 short, plain sentences.

Rules:
- Mention every fact. Copy every number, time and unit exactly.
- Keep clear which number is from this time and which is the usual one.
- Do not add anything: no reasons, guesses, advice or judgement. Unusual does not mean guilty.
- Call the person "The employee" or "they".
- Write only the sentences.

Example facts:
- The employee printed 75 pages, while a usual day is about 9.
- There were 4 paper jams on the printer.
Example answer:
The employee printed 75 pages, while a usual day is about 9. There were also 4 paper jams on the printer.

Facts:
{facts}
Answer:"""


# --- Facts and template ---

@dataclass(frozen=True)
class Fact:
    rule: str
    text: str                      # Starts with SOMEONE where a person is meant
    days: int = 1                  # On how many days it was found


def _fact(f: Finding, alone: bool, departments: set[str]) -> str:
    """One finding as a full sentence, without any text an employee could have chosen."""
    lower = f.reason[:1].lower() + f.reason[1:]
    if f.rule == "failed_logins":
        return f"There were {lower}"
    if f.rule == "weak_signs":
        return f"There were {lower}"
    if f.rule == "unusual_day":
        first, _, signs = f.reason.partition(" Mainly: ")
        first = f"The day as a whole was {first[:1].lower()}{first[1:]}"
        return f"{first} Mainly: {signs}" if alone and signs else first
    if f.rule == "computer_silent":
        return f"{f.computer} stopped reporting while {SOMEONE.lower()} was logged in."
    if f.rule == "new_usb":
        copied = f.facts.get("copied", 0)
        return f"{SOMEONE} connected a USB device never seen for them and " + (
            f"copied {copied} file{'s' * (copied != 1)} to it ({megabytes(f.facts.get('bytes', 0))})." if copied else "copied nothing to it yet.")
    if f.rule == "new_program":        # A program's file can be renamed, so its name is left out
        return (f"{SOMEONE} started a program for the first time, then sent {megabytes(f.facts.get('outside', 0))} to sites "
                f"outside the company, while a usual day is about {megabytes(f.facts.get('usual_outside', 0))}.")
    if f.rule == "outside_role":
        # A department here is a folder name, so only real departments are repeated
        owners = [o for o in f.facts.get("owners", []) if o in departments]
        whose = " and ".join(owners) if owners and len(owners) == len(f.facts["owners"]) else "another department"
        return (f"{SOMEONE} opened {f.facts.get('count', 'several')} sensitive files belonging to {whose}, "
                f"but works in {f.facts.get('department', 'a different one')}.")
    if f.rule == "slow_theft":
        lower = re.sub(r" \d+ or more sensitive files on .*", "", lower)  # Too much detail for a summary
    lower = lower.replace(". A usual day is", ", while a usual day is").replace(". Usually active", ", but is usually active")
    return f"{SOMEONE} {lower}"


def facts_of(findings: list[Finding], departments: set[str]) -> list[Fact]:
    """One fact per rule, strongest first. The newest finding stands for its rule."""
    by_rule: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        by_rule[f.rule].append(f)
    chosen = [(max(own, key=lambda f: (f.points, f.time)), len({f.time.date() for f in own})) for own in by_rule.values()]
    # What someone did says more than how unusual the whole day was, so that comes last
    chosen.sort(key=lambda c: (c[0].rule == "unusual_day", -c[0].points, c[0].time))
    return [Fact(f.rule, _fact(f, len(chosen) == 1, departments), days) for f, days in chosen]


def main_facts(facts: list[Fact]) -> list[Fact]:
    """The ones worth describing. The model sees only these; the rest is added by finish()."""
    return [f for f in facts if f.rule != "unusual_day" or len(facts) == 1][:MAIN_SIGNS]


def title(rule: str) -> str:
    return RULES[rule].title.lower().replace("usb", "USB")


def finish(text: str, facts: list[Fact], user: str) -> str:
    """Add what main_facts() left out, and say who it is."""
    described = main_facts(facts)
    rest = [f for f in facts if f not in described]
    if small := [title(f.rule) for f in rest if f.rule != "unusual_day"]:
        text += f" Also found: {', '.join(small)}."
    if repeated := [f"{title(f.rule)} ({f.days} days)" for f in facts if f.days > 1]:
        text += f" Seen on several days: {', '.join(repeated)}."
    text += "".join(f" {f.text}" for f in rest if f.rule == "unusual_day")
    return re.sub(rf"\b{SOMEONE}\b", lambda _: user, text, count=1, flags=re.IGNORECASE)


def template(facts: list[Fact], user: str) -> str:
    texts = [f.text for f in main_facts(facts)]
    # Say who it is once, then "They"
    said = False
    for n, text in enumerate(texts):
        if text.startswith(SOMEONE) and said:
            texts[n] = "They" + text[len(SOMEONE):].replace("but is ", "but are ").replace("but works ", "but work ")
        said = said or SOMEONE.lower() in text.lower()
    return finish(" ".join(texts), facts, user)


# --- Checking the model's text ---

WORDS = {w: n for n, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), 2)}
WORDS |= dict.fromkeys(("dozen", "dozens", "hundred", "hundreds", "thousand", "thousands", "million", "half", "twice",
                        "double", "doubled", "triple", "tripled", "thirty", "forty", "fifty", "sixty", "seventy",
                        "eighty", "ninety"), -1)  # Never written this way in the facts
TOKEN = re.compile(r"(?P<pc>\b(?=[\w-]*[A-Za-z])[A-Za-z][\w-]*\d[\w-]*)"
                   r"|(?P<h>\d{1,2}):(?P<m>\d\d)(?::\d\d)?\s*(?P<ap>[ap]\.?m\b\.?)?"
                   r"|(?P<h2>\b\d{1,2})\s*(?P<ap2>[ap]\.?m\b\.?)"
                   r"|(?P<n>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>%|percent\b|[KMGT]B\b|(?:kilo|mega|giga|tera)bytes?\b)?"
                   r"|(?P<w>\b(?:" + "|".join(WORDS) + r")\b)", re.IGNORECASE)
NOUN = re.compile(r"[ (]*(?:[a-z]+\s+){0,2}?(files?|passwords?|days?|computers?|signs?|hours?|devices?|times|"
                  r"sensitive(?=[,.)])|(?:out )?of (?:the )?(?:last |past )?(?=\d))", re.IGNORECASE)
USUAL = re.compile(r"\b(?:usual|usually|normal|normally|typical|typically|average|before that|previously|than|compared)\b",
                   re.IGNORECASE)
NO_AMOUNT = re.compile(r"\bmore than usual\b|\boutside (?:of )?(?:their |the )?(?:usual|normal|typical) (?:\w+ )?hours\b", re.IGNORECASE)
CALLED_USUAL = re.compile(r"\b(?:which|that|this|it) (?:is|was|are|were) (?:an? |the |their |about |quite )*"
                          r"(?:usual|normal|typical|average)\b", re.IGNORECASE)
VERB = re.compile(r"\b(opened|copied|sent|used|logged|connected|left)\b", re.IGNORECASE)
LEFT = re.compile(r"[ ,(]*(?:of (?:it|this|that|which|the data|them) )?(?:has |had |actually )*(?:left|leaving)\b", re.IGNORECASE)
NEGATIVE = re.compile(r"\b(?:not|no|never|none|nothing|nobody|without|neither|nor|cannot|\w+n['’]t)\b", re.IGNORECASE)
FIRST_TIME = re.compile(r"\b(?:new|first time|unknown|unfamiliar)\b", re.IGNORECASE)
JUDGEMENT = re.compile(
    r"\b(?:st[eo]al\w*|stole\w*|thef\w*|thie\w*|malicious\w*|crim\w*|guilt\w*|innocen\w*|attack\w*|hack\w*|breach\w*|"
    r"suspicio\w*|suspect\w*|unauthori[sz]\w*|authori[sz]\w*|illegal\w*|legitimate\w*|harmless\w*|safe|safely|danger\w*|"
    r"risk\w*|threat\w*|compromis\w*|leak\w*|exfiltrat\w*|insider\w*|violat\w*|policy|intent\w*|deliberate\w*|"
    r"accident\w*|attempt\w* to|tr(?:y|ied|ying) to|suggest\w*|indicat\w*|impl(?:y|ies|ied|ying)|likely|probabl\w*|"
    r"possibl\w*|perhaps|maybe|may|might|could|should|must|because|due to|in order to|concern\w*|alarming\w*|"
    r"investigat\w*|recommend\w*|ignor\w*|he|she|his|her|him)\b", re.IGNORECASE)
MENTIONS = {
    "unusual_hours": r"\blog(?:ged|s|ging)?[ -]?(?:in|on)\b|\blogin\b", "failed_logins": r"password|log ?in",
    "different_computer": r"computer|used", "new_usb": r"\bUSB\b", "big_usb_copy": r"\bUSB\b", "usb_odd_hours": r"\bUSB\b", "rare_usb": r"\bUSB\b", "busy_usb": r"\bUSB\b", "many_files": r"\bfiles?\b",
    "day_off": r"\b(?:rarely|seldom)\b", "quick_files": r"\bfiles?\b", "new_program": r"\bprogram\b", "copied_in_parts": r"\bUSB\b", "packed_copy": r"\bpack\w*.*\bUSB\b|\bUSB\b.*\bpack",
    "outside_role": r"\bsensitive\b", "much_sent": r"\bsen[dt]|\bdata\b", "computer_silent": r"\breport",
    "slow_theft": r"\bUSB\b", "slow_upload": r"\bsen[dt]", "sent_in_parts": r"\bsen[dt]", "weak_signs": r"\bsigns?\b", "unusual_day": r"\bday\b.*unusual|unusual.*\bday\b",
}


@dataclass(frozen=True)
class Number:
    value: str                     # "450 MB", "02:05", "15" or a computer's name
    noun: str                      # What is counted: "sensitive file", "day" or ""
    verb: str                      # What was done: "opened", "sent" or ""
    at: int


def numbers_in(text: str) -> list[Number]:
    found = []
    for t in TOKEN.finditer(text):
        noun = ""
        hour, afternoon = t["h"] or t["h2"], (t["ap"] or t["ap2"] or "").lower()
        if t["pc"]:
            value = t["pc"].upper()
        elif hour:
            clock = int(hour) % 12 + 12 * afternoon.startswith("p") if afternoon else int(hour)
            value = f"{clock:02}:{t['m'] or '00'}"
        elif t["w"]:
            value = str(WORDS[t["w"].lower()])
        else:
            plain = f"{float(t['n'].replace(',', '')):g}" if len(t["n"]) < 7 else t["n"].replace(",", "")
            unit = (t["unit"] or "").lower()
            unit = "%" if unit == "percent" else unit[0].upper() + "B" if len(unit) > 2 else unit.upper()
            value = f"{plain} {unit}".strip()
        if not (t["pc"] or hour or t["unit"]):
            following = NOUN.match(text, t.end())
            if following and not re.search(r"\b(?:a|per|each) \w+$", following[0]):  # "7 a day" doesn't count days
                word = following[1].lower().rstrip("s")
                noun = ("of" if word.endswith(" ") else "sensitive file" if "sensitive" in following[0].lower() else word)
        verbs = VERB.findall(text, text.rfind(". ", 0, t.start()) + 1, t.start())
        verb = "left" if LEFT.match(text, t.end()) else verbs[-1].lower() if verbs else ""
        found.append(Number(value, noun, verb, t.start()))
    return found


def _sort_numbers(text: str) -> tuple[set[str], set[str]]:
    """Values of this time, and values that describe what's usual."""
    now, usual = set(), set()
    for part in re.split(r"\.\s|[;()]", text):
        cue = USUAL.search(NO_AMOUNT.sub(lambda m: "-" * len(m[0]), part))
        for n in numbers_in(part):
            (usual if cue and n.at > cue.start() else now).add(n.value)
    return now, usual


def problem_with(text: str, facts: list[Fact]) -> str | None:
    """Why the model's text can't be shown, or None if it can."""
    told = " ".join(f.text for f in facts)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s]
    if not text or not text.endswith("."):
        return "not finished"
    if len(text.split()) > MAX_WORDS or len(sentences) > MAX_SENTENCES:
        return "too long"
    if re.search(r"[\n*#<>{}\[\]`|?!]|https?:|www\.|\bfacts?\b|\banswer\b", text, re.IGNORECASE):
        return "not plain sentences"
    if word := JUDGEMENT.search(text):
        return f"adds a judgement: {word[0]}"

    # Every number must be in the facts, and count the same thing
    known = numbers_in(told)
    values, nouns, verbs = {n.value for n in known}, defaultdict(set), defaultdict(set)
    for n in known:
        nouns[n.value] |= {n.noun, n.noun.removeprefix("sensitive ")}  # "Sensitive" may be dropped, never added
        verbs[n.value].add(n.verb)
    for n in numbers_in(text):
        if n.value not in values:
            return f"number not in the facts: {n.value}"
        if n.noun not in nouns[n.value] and "" not in nouns[n.value]:
            return f"counts the wrong thing: {n.value} {n.noun or 'of nothing'}"

    # "12 files, usually 140" must not pass when it was the other way round
    now, usual = _sort_numbers(told)
    if CALLED_USUAL.search(text):
        return "says something is usual"
    for n in numbers_in(text):
        if n.value in now - usual and n.verb not in verbs[n.value] and "" not in verbs[n.value]:
            return f"wrong action for {n.value}: {n.verb or 'none'}"
    # A usual amount must follow the sign it belongs to
    owners = defaultdict(set)
    for i, f in enumerate(facts):
        for n in numbers_in(f.text):
            owners[n.value].add(i)
    latest = None
    for n in numbers_in(text):
        if n.value in now:
            latest = n
        elif latest and owners[n.value].isdisjoint(owners[latest.value]):
            return f"usual amount of another sign: {n.value}"
    for sentence in sentences:
        used = numbers_in(sentence)
        cues = list(USUAL.finditer(NO_AMOUNT.sub(lambda m: "-" * len(m[0]), sentence)))
        for cue in cues:
            after = next((n for n in used if n.at > cue.start()), None)
            before = next((n for n in reversed(used) if n.at < cue.start()), None)
            near = after or before
            if near is None or near.value not in usual:
                return f"mixes up what's usual: {near.value if near else sentence}"
        for n in used:
            # "Logged in at 18:00, usually active 09:00 to 02:05" has a "usually", but not at the 18:00
            early = cues and n.at < cues[0].start() and any(m.at > cues[0].start() for m in used)
            if n.value in usual - now and (early or not cues and not NO_AMOUNT.search(sentence)):
                return f"doesn't say this is the usual amount: {n.value}"

    # "Not", "never" and "nothing" change the meaning, so they can't appear or disappear
    if NEGATIVE.search(text) and not NEGATIVE.search(told):
        return "adds a 'not'"
    if NEGATIVE.search(told) and not (NEGATIVE.search(text) or FIRST_TIME.search(text)):
        return "leaves out a 'not'"

    present = {n.value for n in numbers_in(text)}
    for f in facts:
        if not re.search(MENTIONS[f.rule], text, re.IGNORECASE):
            return f"leaves out: {title(f.rule)}"
        now, usual = _sort_numbers(f.text)
        needed = now | usual if f.rule in ("much_sent", "slow_upload", "slow_theft", "sent_in_parts") else now
        if missing := needed - present:
            return f"leaves out a number: {sorted(missing)[0]}"
    return None


def tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text.replace("’", "'")).strip().strip('"').strip()
    return re.sub(r"^(?:Answer|Here (?:is|are)[^:.]*):\s*", "", text, flags=re.IGNORECASE)


# --- Doing it in the background ---

class Unavailable(Exception):
    """The model can't be reached or didn't answer in time."""


class Explainer:
    """Writes explanations one at a time, only for alerts that are open on the admin's screen."""

    def __init__(self, database, ask: Callable[[str, int], str] | None, model: str = ""):
        self.database = database
        self.ask = ask                             # None means the model is switched off
        self.model = model
        self._asked: dict[int, tuple[float, str, float]] = {}   # Alert: last asked, its facts, facts since
        self._down_until = 0.0
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.ask:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="explainer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=2)           # It may be waiting for the model; that is safe to abandon

    def _facts(self, alert: dict) -> tuple[list[Fact], str]:
        facts = facts_of(alert["findings"], set(self.database.departments().values()))
        mark = json.dumps([VERSION, self.model, [[f.text, f.days] for f in facts]])
        return facts, hashlib.sha256(mark.encode()).hexdigest()

    def explain(self, alert: dict) -> dict:
        """What to show now. If the model hasn't written about this alert yet, it is asked to."""
        if alert["user"] == EVERYONE:
            return {"text": " ".join(dict.fromkeys(f.reason for f in alert["findings"])), "state": "template"}
        facts, mark = self._facts(alert)
        plain = {"text": template(facts, alert["user"])}
        stored = self.database.explanation(alert["id"], mark)
        if stored:
            if stored["text"]:
                return {"text": finish(stored["text"], facts, alert["user"]), "state": "model"}
            return {**plain, "state": "refused"}
        if self.ask is None:
            return {**plain, "state": "template"}
        now = time.monotonic()
        with self._lock:
            last = self._asked.get(alert["id"])
            since = now - SETTLED if last is None else last[2] if last[1] == mark else now
            self._asked[alert["id"]] = (now, mark, since)
        self._wake.set()
        return {**plain, "state": "unavailable" if now < self._down_until else "writing"}

    def _next(self) -> int | None:
        now = time.monotonic()
        with self._lock:
            self._asked = {k: v for k, v in self._asked.items() if now - v[0] <= STILL_OPEN}
            ready = {k: v for k, v in self._asked.items() if now - v[2] >= SETTLED}
        return max(ready, key=lambda k: ready[k][0], default=None)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(1)
            self._wake.clear()
            if time.monotonic() < self._down_until:
                self._stop.wait(1)
                continue
            alert_id = self._next()
            if alert_id is None:
                continue
            try:
                self.write(alert_id)
                self._down_until = 0.0
            except Unavailable as error:
                if not self._down_until:           # Say it once, not every 30 seconds
                    log.warning("The local AI isn't available, so alerts use the template: %s", error)
                self._down_until = time.monotonic() + RETRY
            except Exception:
                log.exception("Explaining alert %s failed", alert_id)
                self._down_until = time.monotonic() + RETRY
                continue
            with self._lock:
                self._asked.pop(alert_id, None)

    def write(self, alert_id: int) -> str | None:
        """Ask the model about one alert and store the answer, or that it failed the checks."""
        alert = self.database.alert(alert_id)
        if alert is None or alert["user"] == EVERYONE:
            return None
        facts, mark = self._facts(alert)
        if self.database.explanation(alert_id, mark):
            return None
        main = main_facts(facts)
        prompt = PROMPT.format(facts="\n".join(f"- {f.text}" for f in main))
        text = None
        for attempt in range(TRIES):
            answer = tidy(self.ask(prompt, attempt))
            problem = problem_with(answer, main)
            if problem is None:
                text = answer
                break
            log.info("Alert %s: the local AI's text was refused (%s)", alert_id, problem)
        self.database.save_explanation(alert_id, mark, text)
        return text
