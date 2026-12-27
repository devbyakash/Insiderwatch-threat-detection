"""The risk trend: adding up, fading, and which alerts count."""

from datetime import date, datetime, timedelta

import pytest

from server.config import OFFICE_TZ
from server.risk import risk_history, risk_on, trend_of
from server.rules import Finding
from test_dashboard import API, admin, web  # noqa: F401 (fixtures)
from conftest import make_event

DAY = date(2026, 12, 1)


def sign(rule="many_files", day=0, points=20, lasts=0, base=DAY):
    start = datetime(base.year, base.month, base.day, 12, tzinfo=OFFICE_TZ) + timedelta(days=day)
    return Finding(rule, f"{rule}:{day}", start, start + timedelta(days=lasts), "", "PC-01", points=points)


def on(findings, day):
    return risk_on(findings, DAY + timedelta(days=day))


def test_points_halve_every_seven_days_and_never_look_ahead():
    assert [on([sign()], d) for d in (-1, 0, 7, 14)] == [0, 20, 10, 5]


def test_signs_add_up_but_the_same_sign_counts_once_a_day():
    assert on([sign(), sign("new_usb", points=25)], 0) == 45
    assert on([sign(points=20), sign(points=30)], 0) == 30
    assert on([sign(), sign(day=7)], 7) == 30


def test_a_sign_that_goes_on_fades_only_after_it_stops():
    slow = [sign("slow_theft", points=30, lasts=10)]
    assert [on(slow, d) for d in (0, 10, 17)] == [30, 30, 15]


@pytest.mark.parametrize("findings, trend", [
    ([], "none"), ([sign(day=-60)], "none"), ([sign()], "rising"), ([sign(day=-7, points=30)], "falling"),
    ([sign(day=-7, points=18)], "steady"), ([sign(day=-7), sign("new_usb", points=15)], "steady"),
    ([sign("slow_theft", day=-20, lasts=20)], "steady")])
def test_trend(findings, trend):
    assert trend_of(findings, DAY)["trend"] == trend


def test_history_ends_today_with_the_same_number():
    days = risk_history([sign(day=-3)], DAY, 30)
    assert len(days) == 30 and days[-1]["day"] == str(DAY) and [d["risk"] for d in days[-5:-2]] == [0, 20, 18.1]
    assert round(days[-1]["risk"]) == trend_of([sign(day=-3)], DAY)["now"]


def test_pages_show_it_and_a_false_alarm_does_not_count(admin, db):
    today = datetime.now(OFFICE_TZ).date()
    db.add_computer("PC-01")
    from server.events import check_event
    for user in ("EMP001", "EMP002"):
        event, reason = check_event(make_event(user=user, time=datetime.now(OFFICE_TZ).isoformat()), "PC-01")
        assert reason is None
        db.save_events("PC-01", [event])
    db.save_findings("EMP002", [sign(points=25, base=today)], set())
    alert = db.alerts()[0]["id"]
    people = admin.get(f"{API}/users").json()
    assert [(p["user"], p["risk"]["now"], p["risk"]["trend"]) for p in people] == [("EMP002", 25, "rising"), ("EMP001", 0, "none")]
    shown = admin.get(f"{API}/user", params={"name": "EMP002"}).json()["risk"]
    assert shown["now"] == 25 and len(shown["days"]) == 30 and shown["days"][-1] == {"day": str(today), "risk": 25}

    admin.post(f"{API}/alerts/{alert}/review", json={"verdict": "false"})
    assert admin.get(f"{API}/user", params={"name": "EMP002"}).json()["risk"]["now"] == 0
    admin.post(f"{API}/alerts/{alert}/review", json={"verdict": "real"})
    assert admin.get(f"{API}/user", params={"name": "EMP002"}).json()["risk"]["now"] == 25
    admin.post(f"{API}/alerts/{alert}/review", json={"verdict": "false"})
    db.save_findings("EMP002", [sign(points=25, base=today), sign("new_usb", points=25, base=today)], {"many_files"})
    assert admin.get(f"{API}/user", params={"name": "EMP002"}).json()["risk"]["now"] == 50  # More points since: counts again
