from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import Computer, make_event
from server.config import MAX_EVENTS_PER_UPLOAD, MAX_UPLOAD_BYTES

VALID_DETAILS = {
    "login": {},
    "login_failed": {},
    "logout": {},
    "file_opened": {"path": "C:/HR/salaries.xlsx", "sensitive": True},
    "usb_connected": {"device_id": "USB-7", "device_name": "SanDisk 64GB"},
    "usb_copy": {"device_id": "USB-7", "path": "C:/HR/salaries.xlsx", "size_bytes": 1024},
    "program_started": {"program": "chrome.exe"},
    "network_usage": {"bytes_sent": 850_000_000},
}


# --- Saving good events ---

@pytest.mark.parametrize("type_,extra", [("usb_copy", {"sensitive": True}), ("network_usage", {"outside_bytes": 850_000_000})])
def test_optional_details_are_saved(pc1, db, type_, extra):
    assert pc1.send(make_event(type=type_, details={**VALID_DETAILS[type_], **extra})).json()["saved"] == 1
    assert db.recent_events()[0]["details"] == {**VALID_DETAILS[type_], **extra}


@pytest.mark.parametrize("type_", VALID_DETAILS)
def test_every_event_type_is_saved_exactly(pc1, db, type_):
    event = make_event(type=type_, details=VALID_DETAILS[type_])
    reply = pc1.send(event)

    assert reply.status_code == 200
    assert reply.json() == {"saved": 1, "duplicates": 0, "rejected": []}
    stored = db.recent_events()[0]
    assert {k: stored[k] for k in ("event_id", "computer", "user", "type", "details")} == {
        k: event[k] for k in ("event_id", "computer", "user", "type", "details")}


def test_times_are_stored_in_utc_and_sorted(pc1, db):
    pc1.send(
        make_event(event_id="second", time="2026-12-25T02:14:00Z"),
        make_event(event_id="first", time="2026-12-25T07:00:00+05:30"),  # 01:30 UTC
        make_event(event_id="third", time="2026-12-25T02:14:00.5Z"),
    )
    assert [e["event_id"] for e in db.recent_events()] == ["third", "second", "first"]
    assert db.recent_events()[-1]["time"] == "2026-12-25T01:30:00.000000+00:00"


def test_sql_in_text_is_stored_as_plain_text(pc1, db):
    nasty = "x'); DROP TABLE events;--"
    pc1.send(make_event(user=nasty))
    assert db.recent_events()[0]["user"] == nasty


# --- Duplicates ---

def test_sending_again_does_not_store_twice(pc1, db):
    events = [make_event(), make_event()]
    pc1.send(*events)
    reply = pc1.send(*events, make_event())

    assert reply.json() == {"saved": 1, "duplicates": 2, "rejected": []}
    assert len(db.recent_events()) == 3


def test_repeat_inside_one_upload_and_changed_repeat_are_ignored(pc1, db):
    pc1.send(make_event(event_id="a"), make_event(event_id="a", user="someone_else"))
    assert [e["user"] for e in db.recent_events()] == ["EMP001"]


def test_two_computers_may_use_the_same_event_id(pc1, pc2, db):
    pc1.send(make_event(event_id="a"))
    assert pc2.send(make_event(event_id="a", computer="PC-02")).json()["saved"] == 1
    assert len(db.recent_events()) == 2


# --- Keys ---

@pytest.mark.parametrize("headers", [
    {}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "},
    {"Authorization": "Basic abc"}, {"Authorization": b"Bearer \xff\xfe"},
])
@pytest.mark.parametrize("path", ["/events", "/heartbeat"])
def test_wrong_key_is_refused(client, pc1, db, headers, path):
    reply = client.post(path, json={"events": [make_event()]}, headers=headers)
    assert reply.status_code == 401
    assert db.recent_events() == []


def test_revoked_key_stops_working(pc1, db):
    db.revoke_computer("PC-01")
    assert pc1.send(make_event()).status_code == 401


def test_computer_cannot_pretend_to_be_another(pc1, pc2, db):
    reply = pc2.send(make_event(computer="PC-01"))
    assert "key" in reply.json()["rejected"][0]["reason"]
    assert db.recent_events() == []


def test_keys_are_not_stored_in_the_database(db):
    key = db.add_computer("PC-09")
    files = db.path.parent.glob("test.db*")
    assert not any(key.encode() in f.read_bytes() for f in files)


def test_computer_names_are_checked(db):
    db.add_computer("PC-01")
    for name in ("PC-01", "", "a\nb"):
        with pytest.raises(ValueError):
            db.add_computer(name)
    with pytest.raises(ValueError):
        db.revoke_computer("missing")


# --- Broken events ---

FUTURE = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()

@pytest.mark.parametrize("changes", [
    {"event_id": ""}, {"user": None}, {"user": "x" * 101}, {"user": "a\x00b"}, {"user": "\ud800"},
    {"time": "yesterday"}, {"time": "2026-12-25T02:14:00"}, {"time": 1766629000}, {"time": FUTURE},
    {"time": "0001-01-01T00:00:00+14:00"},
    {"type": "keystrokes"}, {"type": ["login"]}, {"details": None}, {"details": []},
    {"password": "hunter2"}, {"\ud800": 1},
    {"details": {"password": "hunter2"}},
    {"type": "file_opened", "details": {}},
    {"type": "file_opened", "details": {"path": "a", "sensitive": "yes"}},
    {"type": "network_usage", "details": {"bytes_sent": -1}},
    {"type": "network_usage", "details": {"bytes_sent": 5, "outside_bytes": 6}},
    {"type": "network_usage", "details": {"bytes_sent": 5, "site": "private.example"}},
    {"type": "usb_copy", "details": {"device_id": "U", "path": "x", "size_bytes": 1, "sensitive": "yes"}},
    {"type": "network_usage", "details": {"bytes_sent": 1.5}},
    {"type": "network_usage", "details": {"bytes_sent": 10**30}},
])
def test_broken_event_is_refused_but_good_ones_are_kept(client, pc1, db, changes):
    import json
    body = json.dumps({"events": [make_event(event_id="ok-1"), make_event(**changes), make_event(event_id="ok-2")]})
    reply = client.post("/events", content=body, headers=pc1.headers)

    assert reply.status_code == 200
    assert reply.json()["saved"] == 2
    assert [r["index"] for r in reply.json()["rejected"]] == [1]
    assert {e["event_id"] for e in db.recent_events()} == {"ok-1", "ok-2"}
    assert "hunter2" not in reply.text


@pytest.mark.parametrize("item", [None, 5, "login", [], {}])
def test_things_that_are_not_events_are_refused(pc1, item):
    reply = pc1.send(item)
    assert reply.status_code == 200 and len(reply.json()["rejected"]) == 1


# --- Broken uploads ---

@pytest.mark.parametrize("body", [
    b"", b"not json", b"\xff\xfe", b"[]", b"{}", b'{"events": []}', b'{"events": "x"}',
    b"[" * 200_000,
])
def test_broken_upload_is_refused(client, pc1, body):
    assert client.post("/events", content=body, headers=pc1.headers).status_code == 400


def test_upload_limits(client, pc1, db):
    full = [make_event() for _ in range(MAX_EVENTS_PER_UPLOAD)]
    assert pc1.send(*full, make_event()).status_code == 413
    assert db.recent_events() == []
    assert pc1.send(*full).json()["saved"] == MAX_EVENTS_PER_UPLOAD

    def chunks():  # No Content-Length header, so the server must count for itself
        for _ in range(MAX_UPLOAD_BYTES // 65536 + 2):
            yield b" " * 65536
    assert client.post("/events", content=chunks(), headers=pc1.headers).status_code == 413


# --- Status and load ---

def test_heartbeat_and_uploads_update_last_seen(client, pc1, pc2, db):
    assert all(c["last_seen"] is None for c in db.computers())
    client.post("/heartbeat", headers=pc1.headers)
    pc2.send(make_event(computer="PC-02"))
    assert all(c["last_seen"] for c in db.computers())
    assert client.get("/health").json() == {"status": "ok"}


def test_failed_save_keeps_nothing(db):
    from server.events import check_event
    db.add_computer("PC-01")
    good, _ = check_event(make_event(), "PC-01")
    broken = good.model_copy(update={"event_id": None})
    with pytest.raises(Exception):
        db.save_events("PC-01", [good, broken])
    assert db.recent_events() == []


def test_twenty_computers_sending_at_once(client, db):
    names = [f"PC-{n:02}" for n in range(20)]
    computers = {name: Computer(client, db.add_computer(name)) for name in names}

    def upload(name):
        batches = [[make_event(event_id=f"{b}-{i}", computer=name) for i in range(50)] for b in range(3)]
        return sum(computers[name].send(*batch).json()["saved"] for batch in batches)

    with ThreadPoolExecutor(20) as pool:
        assert list(pool.map(upload, names)) == [150] * 20
    assert all(c["events"] == 150 for c in db.computers())
