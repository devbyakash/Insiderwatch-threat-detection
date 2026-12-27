"""Attack chains: the order, the time limits, and that ordinary days get none."""

import pytest

from server.alerts import group
from server.chains import find_chain
from server.detector import Detector
from server.rules import Finding, analyse
from test_dashboard import API, admin, web  # noqa: F401 (fixtures)
from test_detector import store
from test_rules import TODAY, ev, file, ordinary


def usb(hour, copies=10, device="NEW", day=TODAY):
    return [ev(day, hour, "usb_connected", device_id=device, device_name="Drive")] + [
        ev(day, hour + 0.01 * (n + 1), "usb_copy", device_id=device, path="S:/HR/x/x.pdf", size_bytes=2_000_000) for n in range(copies)]


def wrong(hour, number=6, computer="PC-01"):
    return [ev(TODAY, hour + n / 100, "login_failed", computer) for n in range(number)]


def chain(today, extra=()):
    events = ordinary() + today
    alerts = group(analyse(events, "HR") + list(extra))
    assert len(alerts) == 1
    return find_chain(alerts[0].findings, events)


def kinds(found):
    return found and [s["kind"] for s in found["steps"]]


def night(files=5, hour=23):
    return [ev(TODAY, hour, "login")] + [file(TODAY, hour + 0.1 + n / 100, sensitive=True) for n in range(files)]


def test_night_theft_in_order():
    found = chain(night() + usb(23.5))
    assert found["title"] == "Possible data theft"
    assert [(s["kind"], s["unusual"]) for s in found["steps"]] == [("login", True), ("files", False), ("usb", True)]
    assert [s["text"] for s in found["steps"]] == [
        "Logged in at an unusual time", "Opened 5 sensitive files", "Copied 10 files to a new USB drive (20 MB)"]
    assert found["steps"][0]["time"][11:16] == "23:00"


def test_stolen_account():
    today = wrong(14, computer="PC-09") + [ev(TODAY, 14.1, "login", "PC-09")] + [
        {**file(TODAY, 14.2 + n / 100, sensitive=True), "computer": "PC-09"} for n in range(4)]
    found = chain(today)
    assert found["title"] == "Possible stolen account" and kinds(found) == ["passwords", "login", "files"]
    assert "PC-09" in found["steps"][1]["text"]


def test_one_sign_is_not_a_chain():
    assert chain(night()) is None                         # Working late with sensitive files
    assert chain(usb(12)) is None
    assert chain(wrong(12) + [ev(TODAY, 12.1, "login")]) is None


def test_the_order_matters():
    assert chain(usb(12) + [ev(TODAY, 23, "login")]) is None


def test_a_new_drive_without_copies_took_nothing():
    assert chain(night() + usb(23.5, copies=0)) is None


@pytest.mark.parametrize("hours,hit", [(0.9, True), (1.1, False)])
def test_wrong_passwords_must_be_followed_soon(hours, hit):
    assert (chain(wrong(12) + usb(12 + hours - 0.01)) is not None) == hit


def test_files_after_logging_out_do_not_belong_to_the_visit():
    late = [ev(TODAY, 21, "login"), ev(TODAY, 21.1, "logout")] + [file(TODAY, 22 + n / 100, sensitive=True) for n in range(5)]
    assert kinds(chain(late + usb(23))) == ["login", "usb"]


@pytest.mark.parametrize("outside,hit", [(None, True), (10_000_000, False), (900_000_000, True)])
def test_data_sent_to_the_company_itself_is_no_step(outside, hit):
    details = {"bytes_sent": 900_000_000} | ({} if outside is None else {"outside_bytes": outside})
    assert kinds(chain([ev(TODAY, 21, "login"), ev(TODAY, 21.5, "network_usage", **details)])) == (["login", "sent"] if hit else None)


def test_packing_is_shown_only_right_before_files_leave():
    def packed(hour):
        return chain([ev(TODAY, 21, "login"), ev(TODAY, hour, "program_started", program="7z.exe")] + usb(23.6))
    assert kinds(packed(23)) == ["login", "packed", "usb"]
    assert kinds(packed(21.2)) == ["login", "usb"]
    assert kinds(packed(23.9)) == ["login", "usb"]


def test_both_ways_out_and_then_silence():
    today = night() + usb(23.3) + [ev(TODAY, 23.6, "network_usage", bytes_sent=900_000_000)]
    when = analyse(ordinary() + today, "HR")[-1].time
    silent = Finding("computer_silent", "s", when, when, "", "PC-01")
    assert kinds(chain(today, [silent])) == ["login", "files", "usb", "sent", "silent"]


def test_steps_more_than_a_day_apart_are_not_joined():
    events = ordinary() + [ev(TODAY, 21, "login")] + usb(12, day=TODAY + 2)
    findings = analyse(events, "HR")
    assert {f.rule for f in findings} >= {"unusual_hours", "new_usb"}
    assert find_chain(findings, events) is None


def test_alert_page_shows_it_without_changing_the_alert(admin, db):
    db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary() + night() + usb(23.5))
    Detector(db).check_new_events()
    before = db.alerts()
    page = admin.get(f"{API}/alerts/{before[0]['id']}").json()
    assert kinds(page["chain"]) == ["login", "files", "usb"]
    assert db.alerts() == before and page["score"] == sum(f["points"] for f in page["findings"])


def test_no_chain_and_no_events_are_fine(admin, db):
    db.add_computer("PC-01")
    store(db, ordinary() + [ev(TODAY, 23, "login")])
    Detector(db).check_new_events()
    assert admin.get(f"{API}/alerts/{db.alerts()[0]['id']}").json()["chain"] is None
    assert find_chain([], []) is None
