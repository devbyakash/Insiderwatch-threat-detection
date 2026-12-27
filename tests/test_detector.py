"""The background checker, its storage and the silent-computer rule."""

import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from conftest import Computer
from server.app import create_app
from server.config import OFFICE_TZ
from server.database import Database
from server.detector import EVERYONE, Detector
from server.events import check_event
from test_rules import TODAY, ev, file, ordinary


def store(db, events, computer="PC-01"):
    for i in range(0, len(events), 500):
        good = [check_event(e, e["computer"]) for e in events[i:i + 500]]
        assert not [reason for _, reason in good if reason]
        db.save_events(computer, [e for e, _ in good])


@pytest.fixture
def ready(db):
    db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary())
    detector = Detector(db)
    detector.check_new_events()
    assert db.alerts() == []
    return db, detector


def test_alert_grows_and_keeps_its_number(ready):
    db, detector = ready
    store(db, [ev(TODAY, 23, "login")])
    detector.check_new_events()
    [first] = db.alerts()
    assert (first["score"], first["level"]) == (30, "Medium")
    store(db, [ev(TODAY, 23.1, "usb_connected", device_id="N", device_name="New drive"),
               *[file(TODAY, 23.2 + n / 200, "Finance", True) for n in range(5)]])
    detector.check_new_events()
    [grown] = db.alerts()
    assert grown["id"] == first["id"] and grown["created_at"] == first["created_at"]
    assert (grown["score"], grown["level"]) == (85, "High")
    assert [f.rule for f in db.alert(grown["id"])["findings"]] == ["unusual_hours", "new_usb", "outside_role"]


def test_checking_again_or_restarting_changes_nothing(ready):
    db, detector = ready
    store(db, [ev(TODAY, 23, "login")])
    detector.check_new_events()
    before = db.alerts()
    detector.check_new_events()
    Detector(db).check_new_events()
    assert db.alerts() == before


def test_late_events_correct_earlier_alerts(db):
    """If the past arrives after the present, the result is the same as in order."""
    db.add_computer("PC-01")
    detector = Detector(db)
    late, rest = ordinary()[:400], ordinary(TODAY + 1)[400:] + [ev(TODAY, 23, "login")]
    store(db, rest)
    detector.check_new_events()
    store(db, late)
    detector.check_new_events()
    [alert] = db.alerts()
    assert [f.rule for f in db.alert(alert["id"])["findings"]] == ["unusual_hours"]


def test_changing_a_department_checks_past_events_again(ready):
    db, detector = ready
    store(db, [file(TODAY, 10 + n / 9, "Finance", True) for n in range(4)])
    detector.check_new_events()
    assert len(db.alerts()) == 1
    db.set_employee("EMP001", "Finance")
    detector.check_new_events()
    assert db.alerts() == []


def test_one_broken_person_does_not_stop_the_others(ready, monkeypatch):
    db, detector = ready
    store(db, [ev(TODAY, 23, "login"), {**ev(TODAY, 23, "login"), "user": "AAA"}])
    real = db.events_of
    monkeypatch.setattr(db, "events_of", lambda user, *since: 1 / 0 if user == "AAA" else real(user, *since))
    detector.check_new_events()
    assert len(db.alerts()) == 1 and detector.to_check == {"AAA"}
    monkeypatch.undo()
    detector.check_new_events()
    assert detector.to_check == set()


def test_database_from_step_2_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.execute("CREATE TABLE computers (name TEXT PRIMARY KEY, key_hash TEXT NOT NULL UNIQUE, "
                    "created_at TEXT NOT NULL, last_seen TEXT, active INTEGER NOT NULL DEFAULT 1)")
        old.execute("INSERT INTO computers VALUES ('PC-01', 'x', 'y', NULL, 1)")
    old.close()
    Database(path).mark_seen("PC-01")
    assert len(Database(path).computers_with_heartbeat()) == 1


def test_running_server_raises_the_alert_by_itself(db):
    key = db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary())
    with TestClient(create_app(db.path)) as client:
        sender = Computer(client, key)
        assert sender.send(*[file(TODAY, 10 + n / 9, "Finance", True) for n in range(4)]).json()["saved"] == 4
        deadline = time.time() + 15
        while not db.alerts() and time.time() < deadline:
            time.sleep(0.1)
    assert [a["level"] for a in db.alerts()] == ["Medium"]


# --- Silent computers ---

NOW = datetime.now(timezone.utc)


def office(db, number, logged_in=True):
    """Computers with someone at work, all reporting right now."""
    detector = Detector(db)
    detector.started = NOW - timedelta(days=1)
    for n in range(1, number + 1):
        name, user = f"PC-{n:02}", f"EMP{n:03}"
        db.add_computer(name)
        event = lambda type_, back: {
            "event_id": f"{name}{type_}", "computer": name, "user": user, "type": type_, "details": {},
            "time": (NOW - timedelta(minutes=back)).astimezone(OFFICE_TZ).isoformat()}
        store(db, [event("login", 60)] + ([] if logged_in else [event("logout", 30)]), name)
        db.mark_seen(name)
    return detector


def seen(db, name, ago):
    with sqlite3.connect(db.path) as raw:
        raw.execute("UPDATE computers SET last_seen = ? WHERE name = ?", ((NOW - ago).isoformat(), name))
    raw.close()


@pytest.mark.parametrize("seconds,hit", [(299, False), (300, True)])
def test_silent_after_five_minutes(db, seconds, hit):
    detector = office(db, 4)
    seen(db, "PC-02", timedelta(seconds=seconds))
    for _ in range(2):  # Reported once, however often it's checked
        detector.check_silent_computers(NOW)
    assert [(a["user"], a["score"]) for a in db.alerts()] == ([("EMP002", 15)] if hit else [])


def test_silence_is_ignored_after_logout_and_without_heartbeats(db):
    detector = office(db, 2, logged_in=False)
    seen(db, "PC-01", timedelta(hours=1))
    db.add_computer("PC-99")
    detector.check_silent_computers(NOW)
    assert db.alerts() == []


def test_whole_office_going_silent_is_one_network_alert(db):
    detector = office(db, 6)
    for n in range(1, 6):
        seen(db, f"PC-{n:02}", timedelta(seconds=250 + 15 * n))  # They stop reporting at slightly different moments
    for later in range(0, 200, 5):
        detector.check_silent_computers(NOW + timedelta(seconds=later))
        db.mark_seen("PC-06")
    assert [(a["user"], a["level"]) for a in db.alerts()] == [(EVERYONE, "Low")]


def test_server_restart_does_not_blame_the_computers(db):
    detector = office(db, 1)
    seen(db, "PC-01", timedelta(hours=1))
    detector.started = NOW - timedelta(minutes=1)
    detector.check_silent_computers(NOW)
    assert db.alerts() == []


def test_silence_joins_the_persons_alert_and_survives_new_checks(db):
    detector = office(db, 1)
    tries = [{"event_id": f"f{n}", "computer": "PC-01", "user": "EMP001", "type": "login_failed", "details": {},
              "time": (NOW - timedelta(minutes=20, seconds=n)).isoformat()} for n in range(5)]
    store(db, tries)
    seen(db, "PC-01", timedelta(minutes=6))
    detector.check_silent_computers(NOW)
    detector.check_new_events()
    assert [a["score"] for a in db.alerts()] == [40]
