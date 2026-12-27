"""Simulations the user builds, with a pretend clock and the real server code."""

import json
from collections import Counter
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from server.detector import Detector
from simulator.activity import Company
from simulator.config import OFFICE_TZ
from simulator.control import create_control
from simulator.custom import Custom
from simulator.live import SILENT_MINUTES
from test_live_mode import World

OWN_USB = next(p.name for p in Company(42).people if p.usb and p.department != "IT")
NO_USB = next(p.name for p in Company(42).people if not p.usb)


@pytest.fixture
def world(client, db, tmp_path):
    world = World(client, db, tmp_path / "sim", hour=15)
    world.live.next_day = date(2026, 12, 15)  # No ordinary activity, so only the custom events count
    return world


def run(world, **settings):
    reply = world.live.start_custom(Custom(**{"user": "EMP001", **settings}))
    world.clock.forward(minutes=settings.get("minutes", 1) if "day" not in settings else 0, seconds=1)
    world.live.tick()
    assert world.sender.rejected == [] and world.live.problem is None
    return reply, world.stored()


def test_exact_amounts_arrive(world):
    reply, events = run(world, wrong_passwords=6, login=True, files=40, department="HR", sensitive=25, usb="new",
                        copies=8, upload_mb=500, outside=80, computer="SAL-PC1", title="All of it")
    assert Counter(e["type"] for e in events) == {
        "login_failed": 6, "login": 1, "file_opened": 40, "usb_connected": 1, "usb_copy": 8, "network_usage": 1, "logout": 1}
    assert reply["events"] == len(events) == 58
    assert {e["computer"] for e in events} == {"SAL-PC1"} and {e["user"] for e in events} == {"EMP001"}
    files = [e["details"] for e in events if e["type"] == "file_opened"]
    assert sum(f["sensitive"] for f in files) == 10 and all(f["path"].startswith("S:/HR/") for f in files)
    [sent] = [e["details"] for e in events if e["type"] == "network_usage"]
    assert sent == {"bytes_sent": 500_000_000, "outside_bytes": 400_000_000}


def test_real_time_starts_now_and_takes_the_chosen_time(world):
    before = world.clock.now
    world.live.start_custom(Custom(user="EMP001", files=100, minutes=10))
    world.clock.forward(minutes=5)
    world.live.tick()
    assert 45 <= len(world.stored()) <= 55
    world.clock.forward(minutes=5)
    world.live.tick()
    times = [datetime.fromisoformat(e["time"]) for e in world.stored()]
    assert len(times) == 100 and before <= min(times) and max(times) <= world.clock.now


def test_a_past_day_uses_the_chosen_time(world):
    reply, events = run(world, day="2026-12-10", at="02:15", minutes=20, login=True, files=5)
    times = [datetime.fromisoformat(e["time"]).astimezone(OFFICE_TZ) for e in events]
    assert reply["days"] == ["2026-12-10"] and len(events) == 7
    assert min(times) == datetime(2026, 12, 10, 2, 15, tzinfo=OFFICE_TZ) and max(times) - min(times) == timedelta(minutes=20)
    assert world.live.computers_in_use() == []  # Past logins say nothing about today


@pytest.mark.parametrize("per_week", [1, 2, 3, 4, 5])
def test_repeating_on_working_days(world, per_week):
    reply, events = run(world, user=OWN_USB, day="2026-12-11", times=8, per_week=per_week, usb="own", copies=3)
    days = [date.fromisoformat(d) for d in reply["days"]]
    assert len(days) == 8 and days == sorted(days) and days[-1] <= date(2026, 12, 11)
    person = world.company.by_name[OWN_USB]
    assert all(d.weekday() < 5 and world.company.works_on(person, d) for d in days)
    assert max(Counter(d.isocalendar()[:2] for d in days).values()) <= per_week
    assert {e["details"]["device_id"] for e in events} == {person.usb.device_id}


def test_a_new_usb_drive_stays_the_same_one(world):
    _, events = run(world, day="2026-12-11", times=5, usb="new", copies=2)
    assert len({e["details"]["device_id"] for e in events}) == 1


def test_answer_key_says_what_was_chosen(world):
    reply, events = run(world, files=3, attack=False, title="Just reading")
    [entry] = json.loads((world.store.folder / "answer_key_live.json").read_text())
    assert (entry["title"], entry["is_attack"], entry["story"]) == ("Just reading", False, "custom")
    assert set(entry["event_ids"]) == {e["event_id"] for e in events} and entry["settings"]["files"] == 3


@pytest.mark.parametrize("settings,words", [
    ({}, "at least one thing"),
    ({"user": "nobody", "files": 1}, "employee"),
    ({"computer": "PC-99", "files": 1}, "computer"),
    ({"department": "Moon", "files": 1}, "department"),
    ({"copies": 5}, "USB drive to copy"),
    ({"user": NO_USB, "usb": "own"}, "no USB drive"),
    ({"files": 1, "times": 3}, "day in the past"),
    ({"silent": True, "day": "2026-12-10"}, "real time"),
    ({"files": 1, "day": "2026-12-14", "at": "15:00"}, "hasn't come"),
    ({"files": 1, "day": "2026-12-20"}, "hasn't come"),
    ({"files": 1, "day": "2026-01-01"}, "Choose a day from"),
    ({"files": 1, "day": "2026-12-11", "times": 60, "per_week": 1}, "suitable working days"),
    ({"files": 1000, "day": "2026-12-11", "times": 20}, "too much"),
])
def test_impossible_settings_are_explained_and_store_nothing(world, settings, words):
    with pytest.raises(ValueError, match=words):
        world.live.start_custom(Custom(**{"user": "EMP001", **settings}))
    world.live.tick()
    assert world.stored() == [] and not (world.store.folder / "answer_key_live.json").exists()


def test_a_cut_off_computer_sends_later_what_happened_meanwhile(world):
    world.live.tick()  # The last regular report was just before
    world.live.start_custom(Custom(user="EMP001", silent=True, files=5))
    for _ in range(2):
        world.clock.forward(seconds=31)
        world.live.tick()
    assert world.live.status()["silent"] == ["DEV-PC1"]
    before = len(world.stored())
    seen = {c["name"]: c["last_seen"] for c in world.db.computers_with_heartbeat()}["DEV-PC1"]
    meanwhile = world.clock.now + timedelta(minutes=2)
    world.live._schedule(meanwhile, {"event_id": "m", "computer": "DEV-PC1", "user": "EMP001", "type": "logout",
                                     "time": meanwhile.isoformat(), "details": {}})
    world.clock.forward(minutes=6)
    world.live.tick()
    assert len(world.stored()) == before
    assert {c["name"]: c["last_seen"] for c in world.db.computers_with_heartbeat()}["DEV-PC1"] == seen
    with pytest.raises(ValueError, match="cut off"):
        world.live.start_custom(Custom(user="EMP001", files=1))
    world.clock.forward(minutes=SILENT_MINUTES)
    world.live.tick()
    assert world.live.status()["silent"] == [] and len(world.stored()) == before + 1


def test_the_detection_notices_a_custom_slow_theft(world):
    """Ordinary days first, then a theft built with the form."""
    person = world.company.by_name[OWN_USB]
    for n in range(60, 0, -1):
        day = world.clock.now.date() - timedelta(days=n)
        for event in world.company.normal_day(day):
            if event["user"] == person.name:
                world.sender.add(event)
    run(world, user=person.name, day="2026-12-11", times=15, usb="own", copies=5, sensitive=80)
    Detector(world.db).check_new_events()
    rules = {f.rule for a in world.db.alert_list(user=person.name) for f in world.db.alert(a["id"])["findings"]}
    assert "slow_theft" in rules


def test_the_page_accepts_and_refuses(world):
    with TestClient(create_control(world.live)) as page:
        html = page.get("/").text
        for name in set(Custom.model_fields) - {"user"}:  # Chosen above the form
            assert f'name="{name}"' in html, name
        options = page.get("/api/options").json()
        assert len(options["departments"]) == 5 and options["today"] == "2026-12-14"
        assert {p["name"] for p in options["people"] if not p["own_usb"]} >= {NO_USB}
        assert page.post("/api/custom", json={"user": "EMP001", "files": 5}).json()["events"] == 5
        refused = page.post("/api/custom", json={"user": "EMP001"})
        assert refused.status_code == 400 and "at least one" in refused.json()["detail"]
        for wrong in ({"files": 5000}, {"minutes": 0}, {"usb": "stolen"}, {"extra": 1}):
            assert page.post("/api/custom", json={"user": "EMP001", **wrong}).status_code == 422
