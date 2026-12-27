"""The dashboard's data. Everything except logging in needs a session."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .answers import Asker
from .auth import COOKIE, MAX_PASSWORD, SESSION_LENGTH, LoginLimit, password_matches
from .chains import find_chain
from .config import OFFICE_TZ
from .database import Database
from .detector import SILENT
from .explain import Explainer
from .risk import risk_history, trend_of
from .rules import RULES, Finding, summarise_days, usual_day

LEVELS = ("High", "Medium", "Low")
CHART_DAYS = 14
SHOWN_FIRST = 5                    # Alerts and people on the overview
PROFILE_DAYS = 30
MAX_EVENTS_SHOWN = 500


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=MAX_PASSWORD)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["real", "false"] | None


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=200)


def office(text: str | None) -> str | None:
    """Office time, so the page can show it as it is."""
    return datetime.fromisoformat(text).astimezone(OFFICE_TZ).isoformat(timespec="seconds") if text else None


def show_alert(alert: dict) -> dict:
    return {
        **{k: alert[k] for k in ("id", "user", "department", "score", "level", "verdict", "open")},
        "start": office(alert["start"]), "end": office(alert["end"]),
        "rules": [RULES[r].title for r in alert["rules"]],
    }


def most_serious_first(alerts: list[dict]) -> list[dict]:
    """The level follows from the points, so High always comes before Medium. Equal points: newest first."""
    return sorted(alerts, key=lambda a: -a["score"])          # The list is already newest first


def show_finding(finding: Finding) -> dict:
    return {"title": RULES[finding.rule].title, "points": finding.points, "reason": finding.reason,
            "computer": finding.computer, "time": finding.time.isoformat(timespec="seconds")}


def show_events(events: list[dict], signs: dict[str, list[str]]) -> dict:
    return {"total": len(events), "events": [
        {**{k: e[k] for k in ("event_id", "computer", "type", "details")},
         "time": office(e["time"]), "signs": signs.get(e["event_id"], [])} for e in events[:MAX_EVENTS_SHOWN]]}


def signs_by_event(findings: list[Finding]) -> dict[str, list[str]]:
    signs: dict[str, list[str]] = {}
    for finding in findings:
        for event_id in finding.event_ids:
            signs.setdefault(event_id, []).append(RULES[finding.rule].title)
    return signs


def create_admin(database: Database, explainer: Explainer) -> APIRouter:
    router = APIRouter(prefix="/api/admin")
    limit = LoginLimit()
    asker = Asker(database, explainer.ask)

    def session(request: Request) -> str:
        token = request.cookies.get(COOKIE)
        if not token or not database.session_is_valid(token):
            raise HTTPException(401, "Please log in")
        return token

    @router.post("/login")
    def login(form: Login, request: Request, response: Response):
        stored = database.password_hash()
        if stored is None:
            raise HTTPException(409, "No password has been set yet")
        address = request.client.host if request.client else ""
        if not limit.take(address):
            raise HTTPException(429, "Too many tries. Wait 5 minutes and try again.")
        if not password_matches(form.password, stored):
            raise HTTPException(401, "Wrong password")
        limit.reset(address)
        response.set_cookie(COOKIE, database.new_session(SESSION_LENGTH), max_age=int(SESSION_LENGTH.total_seconds()),
                            httponly=True, samesite="strict", secure=request.url.scheme == "https")
        return {"ok": True}

    @router.post("/logout")
    def logout(response: Response, token: str = Depends(session)):
        database.end_session(token)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    data = APIRouter(dependencies=[Depends(session)])

    @data.get("/session")
    def check_session():
        return {"ok": True}

    def current_day() -> date:
        """Today, or the newest event's day if the computers' clocks are ahead."""
        newest = database.newest_event_time()
        return max(datetime.now(OFFICE_TZ).date(),
                   datetime.fromisoformat(newest).astimezone(OFFICE_TZ).date() if newest else date.min)

    @data.get("/overview")
    def overview():
        today = current_day()
        days = [today - timedelta(days=n) for n in reversed(range(CHART_DAYS))]
        per_day = {str(d): dict.fromkeys(LEVELS, 0) for d in days}
        alerts = database.alert_list()
        for alert in alerts:
            day = office(alert["start"])[:10]
            if day in per_day:
                per_day[day][alert["level"]] += 1
        waiting = [a for a in alerts if a["open"]]
        important = [a for a in waiting if a["level"] != "Low"]
        computers = [c["state"] for c in list_computers()]
        return {
            "today": str(today),
            "open": {level: sum(a["level"] == level for a in waiting) for level in LEVELS},
            "events_today": database.count_events(*day_limits(today)),
            "computers": {state: computers.count(state) for state in ("reporting", "silent", "unused", "cancelled")},
            "per_day": [{"day": day, **counts} for day, counts in per_day.items()],
            "strongest": [show_alert(a) for a in most_serious_first(important)[:SHOWN_FIRST]],
            "newest": [show_alert(a) for a in important[:SHOWN_FIRST]],
            "people": [p for p in list_people(alerts) if p["risk"]["now"] > 0][:SHOWN_FIRST],
        }

    @data.get("/alerts")
    def alerts(level: Literal["important", "High", "Medium", "Low", "all"] = "important",
               state: Literal["open", "reviewed", "all"] = "open",
               sort: Literal["serious", "newest", "oldest"] = "serious"):
        levels = {"important": ("High", "Medium"), "all": LEVELS}.get(level, (level,))
        found = [a for a in database.alert_list()
                 if a["level"] in levels and (state == "all" or a["open"] == (state == "open"))]
        found = most_serious_first(found) if sort == "serious" else found[::-1] if sort == "oldest" else found
        return [show_alert(a) for a in found]

    @data.get("/alerts/{alert_id}")
    def alert(alert_id: int):
        found = database.alert(alert_id)
        listed = next((a for a in database.alert_list(alert_id=alert_id)), None)
        if found is None or listed is None:
            raise HTTPException(404, "This alert doesn't exist any more")
        signs = signs_by_event(found["findings"])
        everything = database.events_of(found["user"])
        events = [e for e in everything if e["event_id"] in signs]
        return {**show_alert(listed), "reviewed_at": office(listed["reviewed_at"]),
                "explanation": explainer.explain(found), "chain": find_chain(found["findings"], everything),
                "findings": [show_finding(f) for f in found["findings"]], "activity": show_events(events, signs)}

    @data.post("/alerts/{alert_id}/review")
    def review(alert_id: int, form: Review):
        if not database.review_alert(alert_id, form.verdict):
            raise HTTPException(404, "This alert doesn't exist any more")
        return {"ok": True}

    def list_people(alerts: list[dict]) -> list[dict]:
        """Everyone, highest risk first."""
        waiting: dict[str, list[dict]] = {}
        for a in alerts:
            if a["open"]:
                waiting.setdefault(a["user"], []).append(a)
        findings, today = database.findings_that_count(), current_day()
        people = [{
            "user": u["user"], "department": u["department"], "last_active": office(u["last_active"]),
            "open_alerts": len(own := waiting.get(u["user"], [])),
            "highest": next((level for level in LEVELS if any(a["level"] == level for a in own)), None),
            "risk": trend_of(findings.get(u["user"], []), today),
        } for u in database.users()]
        return sorted(people, key=lambda p: (-p["risk"]["now"], p["user"]))

    @data.get("/users")
    def users():
        return list_people(database.alert_list())

    @data.get("/user")
    def user(name: str = Query(max_length=100)):
        events = database.events_of(name)
        if not events:
            raise HTTPException(404, "There is no activity for this person")
        days = summarise_days(events)
        findings, today = database.findings_that_count(name).get(name, []), current_day()
        return {
            "risk": {**trend_of(findings, today), "days": risk_history(findings, today, PROFILE_DAYS)},
            "user": name, "department": database.department(name), "usual": usual_day(days),
            "days": [{"day": str(d), "files": s.files, "sent": s.sent} for d, s in days[-PROFILE_DAYS:]],
            "alerts": [show_alert(a) for a in database.alert_list(user=name)],
        }

    @data.get("/user/day")
    def user_day(day: date, name: str = Query(max_length=100)):
        try:
            events = database.events_between(name, *day_limits(day))
        except OverflowError:
            raise HTTPException(400, "That date can't be used") from None
        return show_events(events, signs_by_event(database.findings_of(name)))

    def list_computers() -> list[dict]:
        now = datetime.now(timezone.utc)
        rows = []
        for c in database.computers():
            people = sorted(database.logged_in(c["name"]))
            heard = c["last_seen"] and now - datetime.fromisoformat(c["last_seen"]) < SILENT
            state = ("cancelled" if not c["active"] else "reporting" if heard
                     else "silent" if people and c["last_heartbeat"] else "unused")
            rows.append({"name": c["name"], "state": state, "people": people, "events": c["events"],
                         "last_seen": office(c["last_seen"])})
        return rows

    @data.get("/computers")
    def computers():
        return list_computers()

    @data.post("/ask")
    def ask(form: Asked):
        reply = asker.answer(form.question, current_day(), list_computers)
        return {**reply, "alerts": [show_alert(a) for a in reply["alerts"]]}

    router.include_router(data)
    return router


def day_limits(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(), OFFICE_TZ)
    return start, start + timedelta(days=1)
