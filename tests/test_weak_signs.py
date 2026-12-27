"""Joining small signs that are spread over two weeks."""

from datetime import timedelta

import pytest

from server.alerts import group
from server.detector import Detector
from server.model import Model
from server.rules import RULES, Finding
from server.weak_signs import find_weak_signs, with_weak_signs
from test_detector import store
from test_rules import DAY0, TODAY, ev, ordinary


def sign(rule, day, points=None):
    moment = DAY0 + timedelta(days=day, hours=12)
    return Finding(rule, f"{rule}:{day}", moment, moment, "", "PC-01", {}, [f"{rule}{day}"], points)


THREE = [("many_files", 0), ("new_usb", 5), ("failed_logins", 14)]


def test_three_kinds_on_three_days_become_one_medium_alert():
    findings = [sign(*s) for s in THREE]
    assert [a.level for a in group(findings)] == ["Low"] * 3
    weak, = find_weak_signs(findings)
    assert weak.time == findings[-1].time and weak.event_ids == ["many_files0", "new_usb5", "failed_logins14"]
    assert weak.reason == ("3 different small signs within 15 days: far more files than usual (07 Sep), "
                           "new USB device (12 Sep), many wrong passwords (21 Sep).")
    assert [a.level for a in group(with_weak_signs(findings))] == ["Low", "Low", "Medium"]


@pytest.mark.parametrize("signs", [
    [("many_files", 0), ("new_usb", 5), ("failed_logins", 14.1)],      # Too far apart
    [("many_files", 0), ("new_usb", 5)],                               # Only two
    [("many_files", d) for d in range(0, 14, 2)],                      # Always the same kind
    [("many_files", 0), ("new_usb", 5), ("computer_silent", 5), ("outside_role", 9)],  # The rest is Medium already
])
def test_what_is_not_enough(signs):
    assert find_weak_signs([sign(*s) for s in signs]) == []


def test_a_new_warning_needs_new_signs_and_the_future_changes_nothing():
    findings = [sign(*s) for s in THREE]
    more = [sign("many_files", 16), sign("new_usb", 18), sign("different_computer", 20)]
    assert find_weak_signs(findings + more[:2]) == find_weak_signs(findings)
    assert len(find_weak_signs(findings + more)) == 2
    assert find_weak_signs((findings + more)[::-1]) == find_weak_signs(findings + more)


@pytest.mark.parametrize("with_model", [True, False])
def test_live_detector_joins_signs_once_and_after_a_restart(db, monkeypatch, with_model):
    if not with_model:
        monkeypatch.setattr(Model, "find", lambda self, days: (_ for _ in ()).throw(ImportError()))
    db.add_computer("PC-01")
    db.add_computer("PC-02")
    db.set_employee("EMP001", "HR")
    store(db, ordinary(TODAY + 9))
    detector = Detector(db)

    def check():
        detector.check_new_events()
        detector.busy = False
        detector.check_unusual_days()
        return [f for a in db.alerts() for f in db.alert(a["id"])["findings"] if f.rule == "weak_signs"]

    assert check() == []
    store(db, [ev(TODAY, 12 + n / 100, "login_failed") for n in range(5)])
    assert check() == []
    store(db, [ev(TODAY + 3, 14, "login", "PC-02")], "PC-02")
    assert check() == []
    store(db, [ev(TODAY + 7, 14, "usb_connected", device_id="NEW", device_name="Drive")])
    weak, = check()
    assert "3 different small signs within 8 days" in weak.reason
    alerts = db.alerts()
    assert alerts[0]["level"] == "Medium"
    detector = Detector(db)
    assert check() == [weak] and db.alerts() == alerts
    assert RULES["weak_signs"].points == 30
