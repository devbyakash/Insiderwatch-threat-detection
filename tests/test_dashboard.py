"""Login, locked pages, and whether every number matches the database."""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import COOKIE, LoginLimit, hash_password, password_matches
from server.config import OFFICE_TZ
from server.detector import Detector
from test_detector import store
from test_rules import TODAY, ev, file, ordinary

PASSWORD = "test-only-password"  # Made up for these tests
API = "/api/admin"


@pytest.fixture
def web(db):
    """The server without its background checker, so tests decide when it runs."""
    db.set_password_hash(hash_password(PASSWORD))
    return TestClient(create_app(db.path))


@pytest.fixture
def admin(web):
    assert web.post(f"{API}/login", json={"password": PASSWORD}).status_code == 200
    return web


@pytest.fixture
def one_alert(db):
    db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary() + [ev(TODAY, 23, "login")])
    Detector(db).check_new_events()
    return db.alerts()[0]["id"]


# --- Login ---

def test_login_logout_and_cookie(web, db):
    assert web.get(f"{API}/overview").status_code == 401
    reply = web.post(f"{API}/login", json={"password": PASSWORD})
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = web.cookies[COOKIE]
    assert web.get(f"{API}/overview").status_code == 200
    assert web.post(f"{API}/logout", json={}).status_code == 200
    web.cookies.set(COOKIE, token)  # A copied old cookie must not work either
    assert web.get(f"{API}/overview").status_code == 401


def test_wrong_passwords_are_refused_then_limited(web):
    for _ in range(5):
        assert web.post(f"{API}/login", json={"password": "wrong"}).status_code == 401
    assert web.post(f"{API}/login", json={"password": PASSWORD}).status_code == 429


def test_login_limit_ends_after_five_minutes():
    now = [0.0]
    limit = LoginLimit(lambda: now[0])
    assert [limit.take("a") for _ in range(6)] == [True] * 5 + [False]
    assert limit.take("b")
    now[0] = 299.9
    assert not limit.take("a")
    now[0] = 300
    assert limit.take("a")


def test_no_password_means_nobody_gets_in(db):
    web = TestClient(create_app(db.path))
    assert web.post(f"{API}/login", json={"password": ""}).status_code == 409
    assert web.get(f"{API}/overview").status_code == 401


def test_passwords_and_sessions_are_not_stored_readably(admin, db):
    token = admin.cookies[COOKIE].encode()
    for f in db.path.parent.glob("test.db*"):
        assert PASSWORD.encode() not in f.read_bytes() and token not in f.read_bytes()
    assert hash_password(PASSWORD) != hash_password(PASSWORD)
    assert password_matches(PASSWORD, hash_password(PASSWORD)) and not password_matches("x", hash_password(PASSWORD))
    for bad in ("short", "x" * 201):
        with pytest.raises(ValueError):
            hash_password(bad)


def test_new_password_and_expiry_end_sessions(admin, db):
    db.set_password_hash(hash_password("another-test-password"))
    assert admin.get(f"{API}/overview").status_code == 401
    admin.cookies.set(COOKIE, db.new_session(timedelta(seconds=-1)))
    assert admin.get(f"{API}/overview").status_code == 401


def test_everything_else_needs_a_login(web):
    pages = web.app.openapi()["paths"]
    paths = [(m, p) for p, methods in pages.items() for m in methods if p.startswith(API) and not p.endswith("/login")]
    assert len(paths) == 11
    for method, path in paths:
        url = path.replace("{alert_id}", "1") + "?name=x&day=2026-01-01"
        assert web.request(method, url, json={"verdict": "real"}).status_code == 401, path
    for hidden in ("/docs", "/openapi.json", "/data/insiderwatch.db", "/../server/app.py", "/%2e%2e/%2e%2e/data/insiderwatch.db"):
        assert web.get(hidden).status_code == 404


def test_a_computer_key_does_not_open_the_dashboard(web, db):
    key = db.add_computer("PC-01")
    assert web.get(f"{API}/alerts", headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_another_website_cannot_send_actions(admin, db, one_alert):
    """A foreign page can only send plain forms, not JSON."""
    reply = admin.post(f"{API}/alerts/{one_alert}/review", content='{"verdict": "false"}',
                       headers={"Content-Type": "text/plain"})
    assert reply.status_code == 422 and db.alert(one_alert)["verdict"] is None


def test_safety_headers(web):
    reply = web.get("/health")
    assert "frame-ancestors 'none'" in reply.headers["content-security-policy"]
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert web.get(f"{API}/overview").headers["cache-control"] == "no-store"


# --- Answering alerts ---

def test_answer_is_saved_and_can_be_cleared(admin, one_alert):
    url = f"{API}/alerts/{one_alert}"
    listed = lambda state: [a["id"] for a in admin.get(f"{API}/alerts?level=all&state={state}").json()]
    assert listed("open") == [one_alert]
    admin.post(f"{url}/review", json={"verdict": "false"})
    assert admin.get(url).json()["verdict"] == "false" and admin.get(url).json()["reviewed_at"]
    assert listed("open") == [] and listed("reviewed") == [one_alert]
    assert admin.get(f"{API}/overview").json()["strongest"] == []
    admin.post(f"{url}/review", json={"verdict": None})
    assert listed("open") == [one_alert] and admin.get(url).json()["reviewed_at"] is None


def test_answered_alert_opens_again_when_it_gets_worse(admin, db, one_alert):
    admin.post(f"{API}/alerts/{one_alert}/review", json={"verdict": "false"})
    detector = Detector(db)
    detector.check_new_events()
    assert not admin.get(f"{API}/alerts/{one_alert}").json()["open"]
    store(db, [ev(TODAY, 23.1, "usb_connected", device_id="N", device_name="New")])
    detector.check_new_events()
    now = admin.get(f"{API}/alerts/{one_alert}").json()
    assert now["open"] and now["verdict"] == "false" and now["score"] == 55


@pytest.mark.parametrize("path,status", [
    ("/alerts/999", 404), ("/alerts/abc", 422), ("/alerts?level=x", 422), ("/alerts?sort=x", 422), ("/user?name=nobody", 404),
    ("/user/day?name=EMP001&day=x", 422), ("/user/day?name=EMP001&day=9999-12-31", 400),
    ("/user/day?name=EMP001&day=0001-01-01", 400)])
def test_bad_requests_get_clear_answers(admin, path, status):
    assert admin.get(API + path).status_code == status


def test_bad_answers_are_refused(admin, one_alert):
    assert admin.post(f"{API}/alerts/{one_alert}/review", json={"verdict": "maybe"}).status_code == 422
    assert admin.post(f"{API}/alerts/999/review", json={"verdict": "real"}).status_code == 404


# --- Computers and unusual data ---

def test_computer_states(admin, db):
    now = datetime.now(timezone.utc)
    for name, heard, logged_in in (("A", 1, True), ("B", 6, True), ("C", 6, False), ("D", 1, True)):
        db.add_computer(name)
        store(db, [{**ev(0, 0, "login", name), "time": (now - timedelta(hours=1)).isoformat()}]
              + ([] if logged_in else [{**ev(0, 0, "logout", name), "time": now.isoformat()}]), name)
        db.mark_seen(name)
        with sqlite3.connect(db.path) as raw:
            raw.execute("UPDATE computers SET last_seen = ? WHERE name = ?", ((now - timedelta(minutes=heard)).isoformat(), name))
        raw.close()
    db.revoke_computer("D")
    assert {c["name"]: c["state"] for c in admin.get(f"{API}/computers").json()} == {
        "A": "reporting", "B": "silent", "C": "unused", "D": "cancelled"}


def test_empty_database_shows_empty_pages(admin):
    shown = admin.get(f"{API}/overview").json()
    assert shown["events_today"] == 0 and shown["strongest"] == shown["newest"] == shown["people"] == [] and shown["today"] == str(datetime.now(OFFICE_TZ).date())
    for path in ("/alerts", "/users", "/computers"):
        assert admin.get(API + path).json() == []


def test_strange_names_survive(admin, db):
    name = '<img src=x onerror="alert(1)">/&?#'
    db.add_computer("PC-01")
    store(db, [{**ev(0, 9, "login"), "user": name}])
    assert admin.get(f"{API}/user", params={"name": name}).json()["user"] == name
    assert admin.get(f"{API}/user/day", params={"name": name, "day": "2026-09-07"}).json()["total"] == 1


def test_password_command(db, monkeypatch, capsys):
    from server import manage
    monkeypatch.setattr(manage, "DB_PATH", db.path)
    monkeypatch.setattr("sys.argv", ["manage", "password"])

    def type_in(*answers):
        answers = iter(answers)
        monkeypatch.setattr("getpass.getpass", lambda prompt: next(answers))
        return manage.main()

    assert type_in(PASSWORD, "something else") == 1 and type_in("short", "short") == 1
    assert db.password_hash() is None
    assert type_in(PASSWORD, PASSWORD) == 0
    assert password_matches(PASSWORD, db.password_hash())
    assert PASSWORD not in capsys.readouterr().out
