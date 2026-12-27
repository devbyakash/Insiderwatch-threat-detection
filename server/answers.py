"""Answers the admin's questions with facts from the database.

The language model never sees these facts and writes no part of the answer. It only helps to
understand the question (questions.py), so it can't invent a number or a name.
"""

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from .config import OFFICE_TZ
from .database import Database
from .explain import EVERYONE, Unavailable, facts_of, template
from .questions import SCHEMA, Period, Question, Unclear, by_keywords, by_model, understand
from .risk import ALMOST_NOTHING, trend_of
from .rules import RULES, in_office_time, megabytes, summarise, summarise_days, usual_day

log = logging.getLogger("uvicorn.error")

MODEL_SECONDS = 90                 # Loading the model can take a while. After this, keywords are used
MAX_ROWS = 10
LEVELS = ("High", "Medium", "Low")
TRENDS = {"rising": "rising", "falling": "falling", "steady": "steady", "none": "close to nothing"}
NOT_GUILT = "Unusual doesn't mean guilty."

# For "who did ...": the title, the kinds of event that count, and the rules that belong to it
USB, SENT = "connected or copied to a USB drive", "sent data"
SUBJECTS = {
    "usb": (USB, ("usb_connected", "usb_copy"), ("new_usb", "big_usb_copy", "usb_odd_hours", "rare_usb", "busy_usb",
                                                 "packed_copy", "copied_in_parts", "slow_theft")),
    "sent": (SENT, ("network_usage",), ("much_sent", "new_program", "sent_in_parts", "slow_upload")),
    "files": ("opened files", ("file_opened",), ("many_files", "quick_files", "day_off", "outside_role")),
    "passwords": ("entered a wrong password", ("login_failed",), ("failed_logins",)),
    "hours": ("logged in or used a USB drive at an unusual time", (), ("unusual_hours", "usb_odd_hours")),
    "computer": ("used a computer they don't normally use", (), ("different_computer",)),
}


def many(n: int, one: str, more: str = "") -> str:
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def show_day(day: date) -> str:
    return f"{day.day} {day:%b}"


def show_period(period: Period) -> str:
    if period.everything:
        return "in all stored data"
    if period.start == period.end:
        return f"on {show_day(period.start)}"
    return f"from {show_day(period.start)} to {show_day(period.end)}"


def limits(period: Period) -> tuple[datetime, datetime]:
    """The moments a period starts and ends."""
    start = datetime(2000, 1, 1, tzinfo=OFFICE_TZ) if period.everything else datetime.combine(period.start, time(), OFFICE_TZ)
    return start, datetime.combine(period.end, time(), OFFICE_TZ) + timedelta(days=1)


def levels_in(alerts: list[dict]) -> str:
    counts = [f"{n} {level}" for level in LEVELS if (n := sum(a["level"] == level for a in alerts))]
    return ", ".join(counts)


def rows_shown(rows: list, top: int | None, one: str) -> tuple[list, str]:
    most = min(top or MAX_ROWS, 50)
    return rows[:most], f" Showing {most} of {len(rows):,} {'people' if one == 'person' else one + 's'}." if len(rows) > most else ""


class Asker:
    def __init__(self, database: Database, ask: Callable[..., str] | None):
        self.database = database
        self.ask = ask                 # None means the model is switched off
        self._busy = threading.Lock()  # One question at a time: a small PC can't run two

    def _choose(self, text: str) -> tuple[str, str, str]:
        if self.ask is None or not self._busy.acquire(timeout=MODEL_SECONDS):
            return *by_keywords(text), "keywords"
        try:
            return *by_model(text, lambda prompt: self.ask(prompt, 0, SCHEMA, MODEL_SECONDS)), "model"
        except Unavailable as error:
            log.warning("The local AI isn't available, so keywords were used for a question: %s", error)
            return *by_keywords(text), "keywords"
        finally:
            self._busy.release()

    def answer(self, question: str, today: date, computers: Callable[[], list[dict]]) -> dict:
        """What was understood, the answer, and the facts behind it: alerts, a table, or both."""
        reply = {"ok": True, "understood": None, "by": "code", "text": "", "note": None, "alerts": [], "table": None}
        people = [u["user"] for u in self.database.users()]
        try:
            q = understand(question, today, people, set(self.database.departments().values()), self._choose)
            part = {"alerts": self._alerts, "risk": self._risk, "activity": self._activity, "usual": self._usual}.get(q.topic)
            return {**reply, "by": q.by, **(part(q, today) if part else self._computers(computers()))}
        except Unclear as problem:
            return {**reply, "ok": False, "text": str(problem)}

    # --- Alerts, and why someone was flagged ---

    def _alerts(self, q: Question, today: date) -> dict:
        everything = self.database.alert_list(user=q.user, alert_id=q.alert_id)
        if q.alert_id is not None:
            if not everything:
                raise Unclear(f"There is no alert #{q.alert_id}.")
            return {"understood": f"Why alert #{q.alert_id} was raised", "alerts": everything, "note": NOT_GUILT,
                    **self._reasons(everything[0])}
        chosen = everything
        # Without any other limit, only what still needs a look is worth listing
        waiting = q.state == "open" or not (q.state or q.period or q.user)
        if q.state == "false":
            chosen = [a for a in chosen if a["verdict"] == "false" and not a["open"]]
        elif waiting:
            chosen = [a for a in chosen if a["open"]]
        if q.department:
            chosen = [a for a in chosen if a["department"] == q.department]
        if q.period:
            start, end = limits(q.period)
            chosen = [a for a in chosen if datetime.fromisoformat(a["start"]) < end and datetime.fromisoformat(a["end"]) >= start]
        if q.level:
            chosen = [a for a in chosen if a["level"] == q.level]
        # The most serious first, and the newest first within a level (they already are)
        chosen.sort(key=lambda a: LEVELS.index(a["level"]))

        level = f"{q.level} alerts" if q.level else "Alerts"
        understood = level + (" marked as a false alarm" if q.state == "false" else " that need a look" if waiting else "") + (
            f" about {q.user}" if q.user else f" in {q.department}" if q.department else "") + (
            f", {show_period(q.period)}" if q.period else "")
        if not chosen:
            return {"understood": understood, "text": "There are none."}
        shown, more = rows_shown(chosen, q.top, "alert")
        text = f"{many(len(chosen), 'alert')}: {levels_in(chosen)}."
        if q.user:
            first = self._reasons(chosen[0])
            which = "It" if len(chosen) == 1 else f"The {'newest' if chosen[0]['level'] == chosen[-1]['level'] else 'most serious'} one"
            text += f" {which} is #{chosen[0]['id']}: {first['text']}"
            return {"understood": understood, "text": text + more, "alerts": shown, "table": first["table"], "note": NOT_GUILT}
        return {"understood": understood, "text": text + more, "alerts": shown}

    def _reasons(self, listed: dict) -> dict:
        alert = self.database.alert(listed["id"])
        if alert is None:
            raise Unclear("This alert doesn't exist any more.")
        found = alert["findings"]
        text = (" ".join(dict.fromkeys(f.reason for f in found)) if alert["user"] == EVERYONE
                else template(facts_of(found, set(self.database.departments().values())), alert["user"]))
        return {"text": text, "table": {
            "title": f"Signs in alert #{alert['id']}", "columns": ["When", "Sign", "Points", "Reason"],
            "rows": [[f"{show_day(f.time)}, {f.time:%H:%M}", RULES[f.rule].title, f.points, f.reason] for f in found]}}

    # --- Risk ---

    def _risk(self, q: Question, today: date) -> dict:
        day = q.period.end if q.period else today
        when = f" on {show_day(day)}" if q.period else " now"
        findings = self.database.findings_that_count(q.user)
        if q.user:
            own = findings.get(q.user, [])
            risk = trend_of(own, day)
            recent = sorted((f for f in own if day - timedelta(days=14) < f.end.date() and f.time.date() <= day),
                            key=lambda f: f.time, reverse=True)
            text = (f"{q.user}'s risk is close to nothing{when}." if risk["trend"] == "none" else
                    f"{q.user}'s risk is {risk['now']} points{when} and {TRENDS[risk['trend']]}. 7 days before, it was {risk['before']}.")
            return {"understood": f"Risk of {q.user}{when}", "text": text, "note": NOT_GUILT, "table": {
                "title": "Signs in the 14 days up to then", "columns": ["When", "Sign", "Points", "Reason"],
                "rows": [[show_day(f.time), RULES[f.rule].title, f.points, f.reason] for f in recent[:MAX_ROWS]]} if recent else None}
        departments = self.database.departments()
        ranked = [(user, trend_of(own, day)) for user, own in findings.items()
                  if user != EVERYONE and (not q.department or departments.get(user) == q.department)]
        ranked = sorted((r for r in ranked if r[1]["now"] >= ALMOST_NOTHING), key=lambda r: (-r[1]["now"], r[0]))
        understood = f"Employees{f' in {q.department}' if q.department else ''} with the highest risk{when}"
        if not ranked:
            return {"understood": understood, "text": "Nobody has a risk worth mentioning."}
        shown = ranked[:min(q.top or 5, 50)]
        user, risk = shown[0]
        return {"understood": understood, "note": NOT_GUILT, "text": f"{user} has the highest risk{when}: {risk['now']} points, {TRENDS[risk['trend']]}.",
                "table": {"title": "Highest risk first", "columns": ["Employee", "Department", "Risk", "7 days before", "Trend"],
                          "rows": [[{"user": u}, departments.get(u, "Unknown"), r["now"], r["before"], r["trend"].capitalize()] for u, r in shown]}}

    # --- What people did ---

    def _activity(self, q: Question, today: date) -> dict:
        return self._one_person(q) if q.user else self._who(q, today)

    def _one_person(self, q: Question) -> dict:
        events = in_office_time(self.database.events_of(q.user))
        last = events[-1]["time"].date()
        # "Did they use USB?" is about more than one day
        period = q.period or Period(last - timedelta(days=0 if q.subject == "none" else 29), last)
        by_day = defaultdict(list)
        for e in events:
            if period.start <= e["time"].date() <= period.end:
                by_day[e["time"].date()].append(e)
        understood = f"What {q.user} did {show_period(period)}" + (
            "" if q.period else ", their last active day" if q.subject == "none" else " (30 days, because you gave no time)")
        if not by_day:
            return {"understood": understood, "text": f"{q.user} has no activity {show_period(period)}."}
        signs = defaultdict(list)
        for f in self.database.findings_of(q.user):
            signs[f.time.date()].append(RULES[f.rule].title)
        rows, total = [], defaultdict(int)
        for day, own in sorted(by_day.items(), reverse=True):
            s = summarise(own)
            wrong = sum(e["type"] == "login_failed" for e in own)
            copied = sum(e["details"]["size_bytes"] for e in own if e["type"] == "usb_copy")
            for key, value in (("files", s.files), ("sensitive", s.sensitive), ("sent", s.sent), ("copies", s.copies),
                               ("copied", copied), ("plugged", s.plugged), ("wrong", wrong)):
                total[key] += value
            rows.append([{"user": q.user, "day": str(day)}, f"{own[0]['time']:%H:%M} to {own[-1]['time']:%H:%M}", s.files, megabytes(s.sent),
                         s.copies, wrong, ", ".join(dict.fromkeys(signs[day])) or "None"])
        text = (f"{q.user} opened {many(total['files'], 'file')} ({total['sensitive']:,} sensitive) and sent {megabytes(total['sent'])}"
                + (f" on {many(len(rows), 'active day')}" if len(rows) > 1 else "") + ". "
                + (f"They copied {many(total['copies'], 'file')} to USB ({megabytes(total['copied'])})." if total["copies"]
                   else "They connected a USB drive but copied nothing." if total["plugged"] else "They didn't use a USB drive."))
        if total["wrong"]:
            text += f" {many(total['wrong'], 'wrong password')} {'was' if total['wrong'] == 1 else 'were'} entered."
        shown, more = rows_shown(rows, None, "active day")
        return {"understood": understood, "text": text + more, "table": {
            "title": "Day by day", "columns": ["Day", "Active", "Files", "Sent", "Copied to USB", "Wrong passwords", "Unusual signs"], "rows": shown}}

    def _who(self, q: Question, today: date) -> dict:
        title, types, rules = SUBJECTS[q.subject]
        period = q.period or Period(today - timedelta(days=6), today)
        start, end = limits(period)
        departments = self.database.departments()
        allowed = lambda user: user != EVERYONE and (not q.department or departments.get(user) == q.department)
        signs: dict[str, list[str]] = defaultdict(list)
        for f in self.database.findings_between(start, end):
            if f["rule"] in rules:
                signs[f["user"]].append(RULES[f["rule"]].title)
        totals: dict[str, dict[str, dict]] = defaultdict(dict)
        for row in self.database.totals_by_user(start, end):
            if row["type"] in types:
                totals[row["user"]][row["type"]] = row
        people = sorted(user for user in {*totals, *signs} if allowed(user))
        amount = lambda user, kind, what: totals[user][kind][what] if user in totals and kind in totals[user] else 0

        if q.subject == "usb":
            columns = ["Files copied", "Size", "Times connected"]
            cells = lambda u: [amount(u, "usb_copy", "count"), megabytes(amount(u, "usb_copy", "copied")), amount(u, "usb_connected", "count")]
            order = lambda u: (amount(u, "usb_copy", "count"), amount(u, "usb_connected", "count"))
            best = lambda u: f"{many(amount(u, 'usb_copy', 'count'), 'file')} copied ({megabytes(amount(u, 'usb_copy', 'copied'))})"
        elif q.subject == "sent":
            columns, cells = ["Sent"], lambda u: [megabytes(amount(u, "network_usage", "sent"))]
            order = lambda u: amount(u, "network_usage", "sent")
            best = lambda u: cells(u)[0]
        elif q.subject == "files":
            columns, cells = ["Files opened", "Sensitive"], lambda u: [amount(u, "file_opened", "count"), amount(u, "file_opened", "sensitive")]
            order = lambda u: amount(u, "file_opened", "count")
            best = lambda u: many(order(u), "file")
        elif q.subject == "passwords":
            columns, cells = ["Wrong passwords"], lambda u: [amount(u, "login_failed", "count")]
            order = lambda u: amount(u, "login_failed", "count")
            best = lambda u: str(order(u))
        else:                          # Only the checks know what is unusual for someone
            columns, cells = ["Times"], lambda u: [len(signs[u])]
            order, best = lambda u: len(signs[u]), None
        people.sort(key=lambda u: (order(u), u in signs), reverse=True)

        understood = f"Who {title} {show_period(period)}" + (f", in {q.department}" if q.department else "") + (
            "" if q.period else " (the last 7 days, because you gave no time)")
        if not people:
            return {"understood": understood, "text": "Nobody did."}
        shown, more = rows_shown(people, q.top, "person")
        text = f"{many(len(people), 'person', 'people')}: {', '.join(people)}." if best is None else (
            f"{many(len(people), 'person', 'people')}. The most: {people[0]}, {best(people[0])}.")
        return {"understood": understood, "text": text + more, "table": {
            "title": "The most first", "columns": ["Employee", "Department", *columns, "Unusual signs"],
            "rows": [[{"user": u}, departments.get(u, "Unknown"), *cells(u), ", ".join(dict.fromkeys(signs.get(u, []))) or "None"] for u in shown]}}

    # --- What is usual, and the computers ---

    def _usual(self, q: Question, today: date) -> dict:
        usual = usual_day(summarise_days(self.database.events_of(q.user)))
        understood = f"What is usual for {q.user}"
        if usual is None:
            return {"understood": understood, "text": f"InsiderWatch is still learning what is usual for {q.user}."}
        return {"understood": understood,
                "text": f"{q.user} is usually active {usual['hours']}. On a usual day they open about {many(round(usual['files']), 'file')} and send {megabytes(usual['sent'])}.",
                "table": {"title": "A usual day", "columns": ["Active", "Files opened", "Sent", "Computers"],
                          "rows": [[usual["hours"], round(usual["files"]), megabytes(usual["sent"]), ", ".join(usual["computers"])]]}}

    @staticmethod
    def _computers(computers: list[dict]) -> dict:
        names = {"silent": "gone silent", "reporting": "reporting", "unused": "not in use", "cancelled": "cancelled"}
        parts = [f"{n} {name}" for state, name in names.items() if (n := sum(c["state"] == state for c in computers))]
        ordered = sorted(computers, key=lambda c: (list(names).index(c["state"]), c["name"]))
        return {"understood": "The state of the computers right now", "text": f"{many(len(computers), 'computer')}: {', '.join(parts)}." if parts else "No computers are registered yet.",
                "table": {"title": "Computers", "columns": ["Computer", "State", "Logged in"],
                          "rows": [[c["name"], names[c["state"]].capitalize(), ", ".join(c["people"]) or "Nobody"] for c in ordered]} if computers else None}
