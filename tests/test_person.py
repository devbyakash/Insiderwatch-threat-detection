"""Checking only the changed days must always give the same result as checking everything."""

import random
from collections import defaultdict
from datetime import datetime, timedelta

import pytest

from server import person as person_module
from server.config import OFFICE_TZ
from server.detector import Detector
from server.model import Model, person_days
from server.person import Person
from server.slow_theft import analyse_all
from simulator.activity import Company
from simulator.history import build_history
from simulator.score import LAST_DAY
from test_detector import store
from test_rules import DAY0, TODAY, ev, file, ordinary


def day_of(event):
    return datetime.fromisoformat(event["time"]).astimezone(OFFICE_TZ).date()


def assert_same(person, events):
    assert person.findings() == sum(analyse_all(events, person.department), [])
    assert person.days() == person_days(person.user, events, person.department)


def feed(person, steps):
    """Give the events step by step, as the detector does, and compare after each step."""
    stored = []
    for step in steps:
        stored += step
        since = min(map(day_of, step))
        person.check([e for e in stored if day_of(e) >= since], since)
        assert_same(person, stored)


@pytest.fixture(scope="module")
def company():
    events = defaultdict(list)
    history = build_history(300, LAST_DAY, practice=True, fresh=True, lifelike=True, packing=True, weekends=True, splits=True, visits=True, copying=True, syncing=True)
    for event in history.events:
        events[event["user"]].append(event)
    attacked = sorted({i["user"] for i in history.incidents if i["is_attack"]})
    return events, {p.name: p.department for p in Company(300).people}, attacked


@pytest.mark.parametrize("order", ["in order", "late", "shuffled", "backwards"])
def test_same_result_in_any_order(company, order):
    events, departments, attacked = company
    for user in attacked[:4]:
        own, rng = events[user][:], random.Random(user + order)
        if order == "late":            # One event in 20 arrives up to weeks later
            own.sort(key=lambda e: (e["time"] if rng.random() > 0.05 else "9") + e["event_id"])
        elif order == "shuffled":
            rng.shuffle(own)
        elif order == "backwards":
            own.reverse()
        size = len(own) // 12 + 1
        feed(Person(user, departments[user]), [own[n:n + size] for n in range(0, len(own), size)])


def test_wrong_passwords_across_midnight():
    start = DAY0 + timedelta(days=TODAY, hours=23, minutes=58)
    tries = [{**ev(0, 0, "login_failed"), "time": (start + timedelta(minutes=n)).isoformat()} for n in range(6)]
    person = Person("EMP001", "HR")
    feed(person, [ordinary(), *[[t] for t in tries]])
    assert [f.rule for f in person.findings()] == ["failed_logins"]


def test_a_drive_known_from_long_ago_stays_known():
    usb = lambda day: [ev(day, 12, "usb_connected", device_id="OLD", device_name="Old drive")]
    person = Person("EMP001", "HR")
    feed(person, [ordinary(60), usb(61)])
    assert "new_usb" in {f.rule for f in person.findings()}
    feed(person := Person("EMP001", "HR"), [ordinary(60) + usb(61), usb(1)])   # The older use arrives last
    assert "new_usb" not in {f.rule for f in person.findings()}


def test_an_error_changes_nothing(monkeypatch):
    person, before = Person("EMP001", "HR"), ordinary()
    person.check(before)
    today = [ev(TODAY, 23, "login"), ev(TODAY + 1, 23, "login")]
    real = person_module.describe_day
    monkeypatch.setattr(person_module, "describe_day", lambda known, user, day, *rest:
                        1 / 0 if day == day_of(today[1]) else real(known, user, day, *rest))
    with pytest.raises(ZeroDivisionError):
        person.check(today, day_of(today[0]))
    assert_same(person, before)
    monkeypatch.undo()
    person.check(today, day_of(today[0]))
    assert_same(person, before + today)


def test_detector_loads_only_the_changed_days(db, monkeypatch):
    db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary())
    detector = Detector(db)
    detector.check_new_events()
    loaded, real = [], db.events_of
    monkeypatch.setattr(db, "events_of", lambda user, *since: loaded.append(real(user, *since)) or loaded[-1])
    store(db, [ev(TODAY, 23, "login")])
    detector.check_new_events()
    store(db, [file(TODAY - 1, 12.5)])   # Late, so yesterday and today are checked again
    detector.check_new_events()
    db.set_employee("EMP001", "Finance")
    detector.check_new_events()          # A new department needs everything
    assert [len({day_of(e) for e in events}) for events in loaded] == [1, 2, TODAY + 1]
    assert len(db.alerts()) == 1


def test_model_answers_stay_the_same_after_its_memory_is_freed(company):
    events, departments, _ = company
    days = [d for user, own in events.items() for d in person_days(user, own, departments[user])]
    model = Model()
    first = model.find(days)
    kept = [week for week in model._weeks.values() if week.forest is not None]
    assert len(model._weeks) > 3 and len(kept) <= 1
    assert model.find(days) == first != {}
    # A late change in an old week makes that week's forest and the later ones train again
    fewer = [d for n, d in enumerate(days) if n != len(days) // 3]
    assert model.find(fewer) == Model().find(fewer)


def test_the_company_uses_every_new_check(company):
    """Otherwise the comparisons above would prove little about them."""
    events, departments, _ = company
    fired = {f.rule for user, own in events.items() for f in sum(analyse_all(own, departments[user]), [])}
    assert {"day_off", "quick_files", "new_program", "copied_in_parts", "packed_copy", "sent_in_parts"} <= fired
