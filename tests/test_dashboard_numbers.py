"""Every number on the dashboard, compared with the raw database of a whole simulated company."""

import sqlite3
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import hash_password
from server.config import OFFICE_TZ
from server.database import Database
from server.detector import Detector
from server.rules import RULES
from simulator.activity import Company
from simulator.history import build_history
from simulator.score import LAST_DAY
from test_dashboard import API, PASSWORD
from test_detector import store


@pytest.fixture(scope="module")
def company(tmp_path_factory):
    """A whole simulated company, already checked, with the admin logged in."""
    db = Database(tmp_path_factory.mktemp("company") / "test.db")
    history = build_history(42, LAST_DAY)
    for p in Company(42).people:
        db.add_computer(p.computer)
        db.set_employee(p.name, p.department)
        store(db, [e for e in history.events if e["computer"] == p.computer], p.computer)
    detector = Detector(db)
    detector.check_new_events()
    detector.busy = False
    detector.check_unusual_days()
    db.set_password_hash(hash_password(PASSWORD))
    web = TestClient(create_app(db.path))
    web.post(f"{API}/login", json={"password": PASSWORD})
    raw = sqlite3.connect(db.path)
    yield (lambda path: web.get(API + path).json()), (lambda sql, *a: raw.execute(sql, a).fetchall())
    raw.close()


def local_day(text):
    return str(datetime.fromisoformat(text).astimezone(OFFICE_TZ).date())


def test_overview_numbers(company):
    get, sql = company
    shown = get("/overview")
    assert shown["open"] == {level: sql("SELECT COUNT(*) FROM alerts WHERE level = ?", level)[0][0]
                             for level in ("High", "Medium", "Low")}
    assert shown["events_today"] == sum(local_day(t) == shown["today"] for t, in sql("SELECT time FROM events"))
    alerts = sql("SELECT start, level FROM alerts")
    assert len(shown["per_day"]) == 14 and shown["per_day"][-1]["day"] == shown["today"]
    for d in shown["per_day"]:
        for level in ("High", "Medium", "Low"):
            assert d[level] == sum(local_day(s) == d["day"] and l == level for s, l in alerts)
    assert sum(shown["computers"].values()) == 20


def test_alert_pages(company):
    get, sql = company
    listed = get("/alerts?level=all&state=all&sort=newest")
    assert {(a["id"], a["score"], a["level"], a["user"]) for a in listed} == set(sql("SELECT id, score, level, user FROM alerts"))
    assert {a["level"] for a in get("/alerts")} <= {"High", "Medium"}
    assert [a["end"] for a in listed] == sorted((a["end"] for a in listed), reverse=True)
    for a in listed:
        detail = get(f"/alerts/{a['id']}")
        assert len(detail["findings"]) == sql("SELECT COUNT(*) FROM findings WHERE alert_id = ?", a["id"])[0][0]
        assert {f["title"] for f in detail["findings"]} == set(a["rules"]) <= {r.title for r in RULES.values()}
        assert detail["activity"]["events"] and all(e["signs"] for e in detail["activity"]["events"])


def test_alert_order(company):
    get, _ = company
    newest, oldest, serious = (get(f"/alerts?level=all&state=all&sort={s}") for s in ("newest", "oldest", "serious"))
    assert oldest == newest[::-1] and get("/alerts?level=all&state=all") == serious
    assert sorted(a["id"] for a in serious) == sorted(a["id"] for a in newest)
    levels = [("High", "Medium", "Low").index(a["level"]) for a in serious]
    assert len(set(levels)) == 3 and levels == sorted(levels)
    keys = [(a["score"], a["end"]) for a in serious]
    assert keys == sorted(keys, reverse=True)


def test_overview_shows_what_to_check_first(company):
    get, sql = company
    shown = get("/overview")
    assert [a["score"] for a in shown["strongest"]] == [s for s, in sql("SELECT score FROM alerts ORDER BY score DESC LIMIT 5")]
    assert shown["strongest"] == get("/alerts")[:5] and shown["newest"] == get("/alerts?sort=newest")[:5]
    assert shown["people"] == [p for p in get("/users") if p["risk"]["now"] > 0][:5] != []


def test_user_pages(company):
    get, sql = company
    people = get("/users")
    assert sorted(p["user"] for p in people) == [f"EMP{n:03}" for n in range(1, 21)]
    assert [(-p["risk"]["now"], p["user"]) for p in people] == sorted((-p["risk"]["now"], p["user"]) for p in people)
    for p in people:
        assert p["open_alerts"] == sql("SELECT COUNT(*) FROM alerts WHERE user = ?", p["user"])[0][0]
    for name in ("EMP001", "EMP019"):
        shown, raw = get(f"/user?name={name}"), sql("SELECT time, type, details FROM events WHERE user = ?", name)
        assert len(shown["days"]) == 30
        assert next(p for p in people if p["user"] == name)["risk"] == {k: v for k, v in shown["risk"].items() if k != "days"}
        for d in shown["days"]:
            assert d["files"] == sum(t == "file_opened" and local_day(w) == d["day"] for w, t, _ in raw)
        last = shown["days"][-1]["day"]
        day = get(f"/user/day?name={name}&day={last}")
        assert day["total"] == sum(local_day(w) == last for w, _, _ in raw)
        assert [e["time"] for e in day["events"]] == sorted(e["time"] for e in day["events"])
    assert get("/user?name=EMP019")["usual"]["hours"].startswith(("21:00", "22:00"))


def test_computer_page(company):
    get, sql = company
    assert {c["name"]: c["events"] for c in get("/computers")} == dict(sql("SELECT computer, COUNT(*) FROM events GROUP BY 1"))
