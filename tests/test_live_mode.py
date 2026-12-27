"""Live mode, attack buttons and sending, with a pretend clock and the real server code."""

import json
from datetime import date, datetime, timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from simulator.__main__ import office_clock
from simulator.activity import Company
from simulator.config import OFFICE_TZ
from simulator.control import create_control
from simulator.live import STORY_SECONDS, Live
from simulator.sender import Sender, ServerRefused
from simulator.store import SimError, Store
from simulator.stories import STORIES

MONDAY = date(2026, 12, 14)


class Clock:
    def __init__(self, hour):
        self.now = datetime(2026, 12, 14, hour, tzinfo=OFFICE_TZ)

    def __call__(self):
        return self.now

    def forward(self, **amount):
        self.now += timedelta(**amount)


class World:
    def __init__(self, client, db, folder, hour=8):
        self.company, self.store, self.db = Company(42), Store(folder), db
        self.keys = self.store.register_computers(self.company, db)
        self.clock = Clock(hour)
        self.sender = Sender(client, self.keys)
        self.live = Live(self.company, self.sender, self.store, MONDAY, self.clock)

    def stored(self):
        return self.db.recent_events(100_000)


@pytest.fixture
def world(client, db, tmp_path):
    return World(client, db, tmp_path / "sim")


def test_events_arrive_when_due_and_not_before(world):
    world.live.tick()
    early = len(world.stored())
    world.clock.forward(hours=4)
    world.live.tick()
    assert len(world.stored()) > early
    assert all(datetime.fromisoformat(e["time"]) <= world.clock.now for e in world.stored())
    world.clock.forward(hours=30)
    world.live.tick()
    assert world.live.next_day == date(2026, 12, 16)
    assert world.sender.rejected == [] and world.live.problem is None


def test_visitor_logging_out_does_not_make_a_computer_look_unused(world):
    world.live.next_day = date(2026, 12, 15)  # No ordinary activity
    for user, type_ in (("EMP006", "login"), ("EMP018", "login"), ("EMP018", "logout")):
        world.live._schedule(world.clock.now, {
            "event_id": user + type_, "computer": "HR-PC1", "user": user, "type": type_,
            "time": world.clock.now.isoformat(), "details": {}})
    world.live.tick()
    assert world.live.computers_in_use() == ["HR-PC1"]


def test_restarting_live_mode_stores_nothing_twice(world, client, db, tmp_path):
    world.clock.forward(hours=6)
    world.live.tick()
    before = len(world.stored())
    again = World(client, db, tmp_path / "sim", hour=14)
    again.live.tick()
    assert again.keys == world.keys
    assert again.sender.saved == 0 and again.sender.duplicates == before


@pytest.mark.parametrize("key", [s.key for s in STORIES.values() if s.live])
def test_every_button_works(world, key):
    world.live.tick()
    person = next(p for p in world.company.people if STORIES[key].can_be(p))
    started = world.live.start_story(key, person.name)
    incident = json.loads((world.store.folder / "answer_key_live.json").read_text())[0]
    assert incident["story"] == key and incident["is_attack"] == STORIES[key].attack

    world.clock.forward(seconds=STORY_SECONDS + 1)
    world.live.tick()
    stored = {e["event_id"] for e in world.stored()}
    assert len(incident["event_ids"]) == started["events"]
    assert set(incident["event_ids"]) <= stored


def test_live_answer_key_keeps_every_incident(world):
    for name in ("EMP001", "EMP006"):
        world.live.start_story("stolen_account", name)
    assert len(json.loads((world.store.folder / "answer_key_live.json").read_text())) == 2


@pytest.mark.parametrize("story,user", [
    ("nonsense", "EMP001"), ("stolen_account", "nobody"), ("slow_theft", "EMP001"), ("usb_theft_at_night", "EMP019"),
])
def test_impossible_stories_are_refused(world, story, user):
    with pytest.raises(ValueError):
        world.live.start_story(story, user)
    assert not (world.store.folder / "answer_key_live.json").exists()


def test_ten_minutes_without_a_server_loses_nothing(db, client, tmp_path):
    down = False

    def handler(request):
        if down:
            raise httpx2.ConnectError("down")
        reply = client.request(request.method, request.url.path, content=request.read(), headers=dict(request.headers))
        return httpx2.Response(reply.status_code, content=reply.content)

    flaky = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://test")
    world = World(flaky, db, tmp_path / "sim", hour=14)
    world.live.tick()
    before = len(world.stored())
    down = True
    world.live.start_story("stolen_account", "EMP001")
    for _ in range(10):
        world.clock.forward(minutes=1)
        world.live.tick()
    assert world.live.problem and world.sender.waiting > 0 and len(world.stored()) == before
    waiting = world.sender.waiting
    down = False
    world.live.tick()
    assert world.live.problem is None and world.sender.waiting == 0
    assert len(world.stored()) == before + waiting


def test_lost_reply_does_not_store_twice(db, client, tmp_path):
    lose = True

    def handler(request):
        reply = client.request(request.method, request.url.path, content=request.read(), headers=dict(request.headers))
        if lose:
            raise httpx2.ReadTimeout("reply lost")
        return httpx2.Response(reply.status_code, content=reply.content)

    flaky = httpx2.Client(transport=httpx2.MockTransport(handler), base_url="http://test")
    world = World(flaky, db, tmp_path / "sim", hour=14)
    world.live.tick()
    lose = False
    world.live.tick()
    ids = [(e["computer"], e["event_id"]) for e in world.stored()]
    assert ids and len(ids) == len(set(ids)) and world.sender.duplicates > 0


def test_cancelled_key_is_reported(world, db):
    world.clock.forward(hours=6)
    for name in world.keys:
        db.revoke_computer(name)
    world.live.tick()
    assert "refused" in world.live.problem


def test_mismatched_folder_gives_a_clear_error(world, db, tmp_path):
    with pytest.raises(SimError, match="already knows"):
        Store(tmp_path / "another").register_computers(world.company, db)


def test_control_page(world):
    with TestClient(create_control(world.live)) as page:
        assert "Simulator control" in page.get("/").text
        options = page.get("/api/options").json()
        assert len(options["people"]) == 20
        assert sum(s["attack"] for s in options["stories"]) == 5
        assert all(s["about"] for s in options["stories"])
        reply = page.post("/api/stories", json={"story": "stolen_account", "user": "EMP001"})
        assert reply.status_code == 200 and reply.json()["events"] > 0
        assert page.post("/api/stories", json={"story": "slow_theft", "user": "EMP001"}).status_code == 400
        assert page.get("/api/status").json()["clock"]


@pytest.mark.parametrize("now", [
    datetime(2026, 12, 26, 1, 36, tzinfo=OFFICE_TZ),   # Saturday, before the wanted time
    datetime(2026, 12, 25, 20, 0, tzinfo=OFFICE_TZ),   # Holiday, after it
])
def test_start_at_gives_a_busy_office_today_even_on_a_day_off(client, db, tmp_path, now):
    world = World(client, db, tmp_path / "sim")
    world.live.next_day = now.date() - timedelta(days=1)
    world.clock.now = now + office_clock("15:00", now)
    assert world.clock.now.date() == now.date() and world.clock.now.hour == 15
    world.company.open_days.add(now.date())
    world.live.tick()
    assert world.live.status()["in_use"] >= 15
    assert world.sender.rejected == []


def test_start_at_needs_a_real_time():
    with pytest.raises(SimError):
        office_clock("2pm", datetime.now(OFFICE_TZ))
