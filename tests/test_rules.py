"""Every rule just below, at and above its limit, then points, levels and grouping."""

from datetime import datetime, timedelta
from itertools import count

import pytest

from server.alerts import Alert, group, level_for
from server.config import OFFICE_TZ
from server.rules import RULES, Finding, analyse, describe_hours, hours_from_usual
from server.slow_theft import find_slow_theft

_ids = count()
DAY0 = datetime(2026, 9, 7, tzinfo=OFFICE_TZ)
TODAY = 20  # Days 0 to 19 are ordinary


def ev(day, hour, type_, computer="PC-01", **details):
    return {"event_id": f"r{next(_ids)}", "computer": computer, "user": "EMP001", "type": type_,
            "time": (DAY0 + timedelta(days=day, hours=hour)).isoformat(), "details": details}


def file(day, hour, department="HR", sensitive=False):
    return ev(day, hour, "file_opened", path=f"S:/{department}/x/x.pdf", sensitive=sensitive)


def ordinary(days=TODAY, start=9, files=20, sent=100_000_000):
    """Works 9:00 to 17:00, opens 20 files, sends 100 MB and uses one USB drive."""
    events = []
    for d in range(days):
        events += [ev(d, start, "login"), ev(d, start + 8, "logout"),
                   ev(d, start + 4, "usb_connected", device_id="OWN", device_name="Own drive"),
                   ev(d, start + 7.9, "network_usage", bytes_sent=sent)]
        events += [file(d, start + 0.1 + 7.5 * n / files) for n in range(files)]
    return events


def fired(today, before=None, department="HR"):
    found = analyse((ordinary() if before is None else before) + today, department)
    return {f.rule: f for f in found}


def test_ordinary_days_raise_nothing():
    assert fired(ordinary(TODAY + 5)[-120:], department="HR") == {}


@pytest.mark.parametrize("hour,hit", [
    (7.0, False), (6.98, True), (19.0, False), (19.98, False), (20.02, True), (2, True), (12, False)])
def test_unusual_hours(hour, hit):
    # Active hours are 9 to 17 (the 17:00 logout makes the 17:00 hour usual), so up to 18:00
    assert ("unusual_hours" in fired([ev(TODAY, hour, "login")])) == hit



def drive(day, hour, device="OWN"):
    return ev(day, hour, "usb_connected", device_id=device, device_name="Drive")


@pytest.mark.parametrize("hour,hit", [(19.98, False), (20.02, True), (2, True), (12, False)])
def test_usb_at_an_unusual_time_without_a_login(hour, hit):
    found = fired([drive(TODAY, hour)])
    assert ("usb_odd_hours" in found) == hit and "unusual_hours" not in found


def test_a_night_login_and_a_drive_are_one_sign():
    today = [ev(TODAY, 23, "login"), drive(TODAY, 23.1)]
    found = fired(today)
    assert "usb_odd_hours" not in found and found["unusual_hours"].event_ids == [e["event_id"] for e in today]


@pytest.mark.parametrize("used_on,days,device,hit", [
    ([3], 30, "OWN", True), ([3, 9], 30, "OWN", True), ([3, 9, 15], 30, "OWN", False),
    ([3], 20, "OWN", True), ([3], 19, "OWN", False),   # Too few days known
    ([3], 30, "NEW", False),                           # That's new_usb
    ([3], 45, "OWN", True)])                           # Long ago
def test_rare_usb(used_on, days, device, hit):
    before = [e for e in ordinary(days) if e["type"] != "usb_connected"] + [drive(d, 13) for d in used_on]
    found = fired([drive(days, 13, device)], before)
    assert ("rare_usb" in found) == hit and ("new_usb" in found) == (device == "NEW")


def often(*per_day, usual=1):
    """Days 0 to 19 with the usual number of connections, then the given numbers."""
    events = [e for e in ordinary(TODAY + len(per_day)) if e["type"] != "usb_connected"]
    events += [drive(d, 10 + n / 10) for d, times in enumerate([usual] * TODAY + list(per_day)) for n in range(times)]
    return [f for f in find_slow_theft(events) if f.rule == "busy_usb"]


@pytest.mark.parametrize("usual,per_day,hit", [
    (1, [3], False), (1, [5], True), (4, [5], True), (5, [5], False), (0, [5], True),
    (1, [2, 1, 2, 1, 1], False), (1, [2, 2, 1, 2, 1], True)])       # 7 and 8 in five days, against 5
def test_busy_usb(usual, per_day, hit):
    assert len(often(*per_day, usual=usual)) == hit


def test_busy_usb_is_one_finding_a_week_and_says_what_was_usual():
    one, = often(6, 7, 6)
    assert one.reason == "Connected a USB drive 6 times in one day. Before that, at most 1 time a day."
    assert len(one.event_ids) == 6


def test_night_worker_is_normal_at_night_and_unusual_at_noon():
    nights = ordinary(start=22)
    assert "unusual_hours" not in fired([ev(TODAY + 1, 2, "login")], nights)
    assert "unusual_hours" in fired([ev(TODAY + 1, 13, "login")], nights)


@pytest.mark.parametrize("number,minutes,hit", [(4, 1, False), (5, 10, True), (5, 10.1, False), (6, 1, True)])
def test_failed_logins(number, minutes, hit):
    tries = [ev(TODAY, 10 + minutes / 60 * n / (number - 1), "login_failed") for n in range(number)]
    found = fired(tries)
    assert ("failed_logins" in found) == hit
    if hit:
        assert found["failed_logins"].facts["count"] == number


def test_failed_logins_across_midnight_and_while_still_learning():
    tries = [ev(3, 24 + (n - 2) / 60, "login_failed") for n in range(5)]
    assert "failed_logins" in fired(tries, before=[])


def test_different_computer():
    assert "different_computer" not in fired([ev(TODAY, 10, "login", "PC-01")])
    assert "different_computer" in fired([ev(TODAY, 10, "login", "PC-02")])
    assert "different_computer" not in fired([ev(TODAY, 10, "login_failed", "PC-02")])


@pytest.mark.parametrize("others,hit", [(3, True), (4, False)])
def test_people_who_use_many_computers_are_skipped(others, hit):
    before = ordinary() + [ev(n, 11, "login", f"PC-1{n}") for n in range(others)]
    assert ("different_computer" in fired([ev(TODAY, 10, "login", "PC-99")], before)) == hit


def test_new_usb():
    usb = lambda d, name: ev(d, 14, "usb_connected", device_id=name, device_name="Drive")
    assert "new_usb" not in fired([usb(TODAY, "OWN")])
    copy = ev(TODAY, 14.1, "usb_copy", device_id="NEW", path="S:/HR/x/x.pdf", size_bytes=5_000_000)
    found = fired([usb(TODAY, "NEW"), copy, usb(TODAY + 1, "NEW")])["new_usb"]
    assert found.facts["copied"] == 1 and "1 files" in found.reason and found.time.day == (DAY0 + timedelta(TODAY)).day


@pytest.mark.parametrize("used_on,days,points", [
    ([], 30, 30), ([], 20, 30), ([], 45, 30),
    ([], 19, 25),                                      # Too few days known
    ([3], 30, 25), ([3], 45, 25)])                     # They've used another drive, even if it was long ago
def test_the_first_usb_drive_ever_is_medium_by_itself(used_on, days, points):
    before = [e for e in ordinary(days) if e["type"] != "usb_connected"] + [drive(d, 13) for d in used_on]
    found = fired([drive(days, 13, "NEW")], before)
    assert found["new_usb"].points == points and ("never used a USB drive before" in found["new_usb"].reason) == (points == 30)
    assert set(found) == {"new_usb"}


def copies(day, number, sensitive=0, device="OWN", marked=True):
    return [ev(day, 14 + n / 100, "usb_copy", device_id=device, path="S:/HR/x/x.pdf", size_bytes=2_000_000,
               **({"sensitive": n < sensitive} if marked else {})) for n in range(number)]


@pytest.mark.parametrize("usual,number,sensitive,hit", [
    (4, 12, 7, False), (4, 13, 0, True), (4, 8, 8, True), (0, 7, 7, False), (0, 8, 8, True), (0, 13, 0, True),
    (10, 20, 0, False), (10, 21, 0, True)])  # Over 2 times the usual, and at least 13, or 8 sensitive ones
def test_big_usb_copy(usual, number, sensitive, hit):
    before = ordinary() + [e for d in range(0, TODAY, 3) for e in copies(d, usual)]
    found = fired(copies(TODAY, number, sensitive), before)
    assert ("big_usb_copy" in found) == hit
    if hit:
        assert found["big_usb_copy"].facts["count"] == number and "new_usb" not in found
        assert ("usual day" in found["big_usb_copy"].reason) == (usual > 0)


def test_big_usb_copy_compares_with_the_persons_own_sensitive_copies():
    before = ordinary() + [e for d in range(0, TODAY, 3) for e in copies(d, 10, 5)]
    assert "big_usb_copy" not in fired(copies(TODAY, 15, 15), before)
    found = fired(copies(TODAY, 16, 16), before)["big_usb_copy"]
    assert found.time.hour == 14 and found.time.minute == 9   # The 16th file, not the first


def test_a_big_copy_to_a_new_drive_is_one_sign_not_two():
    plug = ev(TODAY, 13.9, "usb_connected", device_id="NEW", device_name="Drive")
    found = fired([plug, *copies(TODAY, 60, 40, "NEW")])
    assert "new_usb" in found and "big_usb_copy" not in found


def test_big_usb_copy_works_when_files_are_not_marked():
    assert "big_usb_copy" in fired(copies(TODAY, 13, marked=False))
    assert "big_usb_copy" not in fired(copies(TODAY, 12, marked=False))


@pytest.mark.parametrize("usual,today,hit", [
    (20, 60, False), (20, 61, True), (5, 49, False), (5, 50, True)])  # Over 3 times, and at least 50
def test_many_files(usual, today, hit):
    files = [file(TODAY, 10 + n / 100) for n in range(today)]
    found = fired(files, ordinary(files=usual))
    assert ("many_files" in found) == hit
    if hit:
        assert found["many_files"].time == datetime.fromisoformat(files[-1]["time"])


@pytest.mark.parametrize("number,hit", [(2, False), (3, True)])
def test_outside_role(number, hit):
    assert ("outside_role" in fired([file(TODAY, 10 + n, "Finance", True) for n in range(number)])) == hit


def test_outside_role_ignores_own_ordinary_and_unknown():
    assert "outside_role" not in fired([file(TODAY, 10 + n / 9, "HR", True) for n in range(9)])
    assert "outside_role" not in fired([file(TODAY, 10 + n / 9, "Finance", False) for n in range(9)])
    assert "outside_role" not in fired([file(TODAY, 10 + n / 9, "Finance", True) for n in range(9)], department=None)


@pytest.mark.parametrize("usual,today,hit", [
    (100, 300, False), (100, 301, True), (10, 200, False), (10, 201, True)])  # MB
def test_much_sent(usual, today, hit):
    half = today * 500_000
    reports = [ev(TODAY, 10, "network_usage", bytes_sent=half), ev(TODAY, 11, "network_usage", bytes_sent=half)]
    assert ("much_sent" in fired(reports, ordinary(sent=usual * 1_000_000))) == hit


@pytest.mark.parametrize("today,sensitive,points", [
    (399, 0, 20), (400, 0, 30), (350, 9, 20), (350, 10, 30)])  # Usual: 100 MB and 8 sensitive files
def test_much_sent_needs_a_big_amount_or_more_sensitive_files_for_full_points(today, sensitive, points):
    before = ordinary() + [file(d, 12 + n / 9, sensitive=True) for d in range(TODAY) for n in range(8)]
    extra = [file(TODAY, 10 + n / 99, sensitive=True) for n in range(sensitive)]
    found = fired([ev(TODAY, 11, "network_usage", bytes_sent=today * 1_000_000), *extra], before)["much_sent"]
    assert found.points == points and level_for(found.points) == ("Low" if points == 20 else "Medium")


def sent(day, mb, outside):
    return ev(day, 11, "network_usage", bytes_sent=mb * 1_000_000, outside_bytes=outside * 1_000_000)


@pytest.mark.parametrize("mb,outside,points", [
    (190, 150, None), (190, 151, 30), (350, 10, 20), (599, 10, 20), (900, 10, 20), (900, 151, 30)])
def test_data_that_leaves_the_company_matters_most(mb, outside, points):
    before = [e for e in ordinary() if e["type"] != "network_usage"] + [sent(d, 100, 10) for d in range(TODAY)]
    found = fired([sent(TODAY, mb, outside)], before).get("much_sent")
    assert (found and found.points) == points
    if points:
        assert ("to sites outside the company" in found.reason) == (outside > 150)


@pytest.mark.parametrize("mb,sensitive,points", [(599, 10, 20), (600, 4, 20), (600, 5, 30)])
def test_a_huge_upload_inside_the_company_needs_more_sensitive_files(mb, sensitive, points):
    before = [e for e in ordinary() if e["type"] != "network_usage"] + [sent(d, 100, 10) for d in range(TODAY)]
    extra = [file(TODAY, 10 + n / 99, sensitive=True) for n in range(sensitive)]
    assert fired([sent(TODAY, mb, 10), *extra], before)["much_sent"].points == points


def test_outside_data_needs_ten_known_days_to_compare():
    before = [e for e in ordinary() if e["type"] != "network_usage"] + [sent(d, 100, 10) for d in range(9)]
    assert "much_sent" not in fired([sent(TODAY, 190, 180)], before)


@pytest.mark.parametrize("days,hit", [(9, False), (10, True)])
def test_learning_comes_first(days, hit):
    assert ("unusual_hours" in fired([ev(days, 2, "login")], ordinary(days))) == hit


def test_future_days_never_change_earlier_findings():
    today = [ev(TODAY, 2, "login")] + [file(TODAY, 2.1 + n / 100) for n in range(70)]
    alone = analyse(ordinary() + today, "HR")
    later = [ev(TODAY + n, 2, "login") for n in range(1, 30)]
    with_future = analyse(ordinary() + today + later, "HR")
    assert alone and with_future[:len(alone)] == alone


def test_order_of_arrival_does_not_matter():
    events = ordinary() + [ev(TODAY, 2, "login", "PC-02")]
    assert analyse(events, "HR") == analyse(events[::-1], "HR")


def test_reasons_are_readable():
    assert fired([ev(TODAY, 2 + 10 / 60, "login")])["unusual_hours"].reason == (
        "Logged in at 02:10. Usually active 09:00 to 18:00.")
    assert describe_hours({22, 23, 0, 1}) == "22:00 to 02:00"
    assert hours_from_usual(1, {23}) == 1 and hours_from_usual(22, {1}) == 3


# --- Days off, quick opening, new programs and copying in parts ---

def copy(day, hour, sensitive=False):
    return ev(day, hour, "usb_copy", device_id="OWN", path="S:/HR/x/x.pdf", size_bytes=1_000_000, sensitive=sensitive)


def left(day, hour, outside, total=None):
    return ev(day, hour, "network_usage", bytes_sent=int((total or outside) * 1e6), outside_bytes=int(outside * 1e6))


def weekdays(days=33, saturdays=()):
    """DAY0 is a Monday, and day 33 a Saturday."""
    events = [e for e in ordinary(days) if e["type"] != "network_usage" and
              ((d := (datetime.fromisoformat(e["time"]) - DAY0).days) % 7 < 5 or d in saturdays)]
    return events + [left(d, 16, 10, 100) for d in range(days) if d % 7 < 5 or d in saturdays]


@pytest.mark.parametrize("today,hit", [
    ([], False), ([copy(33, 10)] * 5, False), ([copy(33, 10)] * 6, True),
    ([left(33, 11, 50)], False), ([left(33, 11, 51)], True), ([left(33, 11, 5, 900)], False),
    ([left(33, 11, 5, 126)] + [file(33, 10, sensitive=True)] * 8, True), ([left(33, 11, 5, 125)] + [file(33, 10, sensitive=True)] * 8, False),
    ([left(33, 11, 5, 900)] + [file(33, 10, sensitive=True)] * 7, False)])
def test_day_off(today, hit):
    today = [ev(33, 9, "login"), *({**e, "event_id": f"d{n}"} for n, e in enumerate(today))]
    assert ("day_off" in fired(today, weekdays())) == hit
    assert ("day_off" in fired(today, weekdays(saturdays=(12,)))) == hit      # Worked on 1 of 4 Saturdays
    assert "day_off" not in fired(today, weekdays(saturdays=(12, 26)))      # On 2 of 4, so it isn't rare


def test_day_off_needs_three_weeks_and_says_what_was_taken():
    took = lambda day: [ev(day, 9, "login"), *(copy(day, 10 + n / 10, n < 2) for n in range(8)), left(day, 11, 100)]
    assert "day_off" not in fired(took(19), weekdays(19))
    found = fired(took(33), weekdays())["day_off"]
    assert found.reason == ("Copied 8 files to USB (2 sensitive, 8 MB) and sent 100 MB to sites outside the company "
                            "on a Saturday, a day they rarely work.")
    assert found.time.hour == 10 and len(found.event_ids) == 10


def test_an_ordinary_weekday_is_never_rare_in_the_first_weeks():
    """After three weeks there were only two or three Fridays. One of them missed doesn't make Fridays rare."""
    for day in range(10, 40):
        if day % 7 < 5:
            events = [e for e in weekdays(day) if (datetime.fromisoformat(e["time"]) - DAY0).days != day - 7]
            took = [ev(day, 9, "login"), *(copy(day, 10 + n / 10) for n in range(12)), left(day, 11, 200)]
            assert "day_off" not in fired(took, events), day


def test_day_off_compares_with_earlier_visits():
    before = weekdays(saturdays=(26,)) + [left(26, 11, 40)] + [copy(26, 10 + n / 10) for n in range(10)]
    def hit(copies, outside):
        visit = [ev(33, 9, "login"), *(copy(33, 10 + n / 10) for n in range(copies)), left(33, 12, outside)]
        return [f.time.day for f in analyse(before + visit, "HR") if f.rule == "day_off"] == [3, 10]   # Both Saturdays
    assert not hit(10, 100)                # The first time, it was 10 copies and 50 MB
    assert hit(11, 0) and hit(0, 101)


def test_day_off_reports_uploads_through_company_services():
    today = [ev(33, 9, "login"), *(file(33, 9.5 + n / 10, sensitive=True) for n in range(12)), left(33, 12, 5, 300)]
    found = fired(today, weekdays())["day_off"]
    assert found.reason == "Opened 12 sensitive files and sent 300 MB on a Saturday, a day they rarely work."
    assert found.time.hour == 12 and len(found.event_ids) == 14


def visit(day, start, minutes, mb, computer="PC-01"):
    """Sends mb to the company's own services, so only the short visit stands out."""
    end = start + minutes / 60
    return [ev(day, start, "login", computer), ev(day, end, "network_usage", computer, bytes_sent=int(mb * 1e6), outside_bytes=0),
            ev(day, end, "logout", computer)]


@pytest.mark.parametrize("today,hit", [
    (visit(33, 14, 30, 51), True), (visit(33, 14, 30, 50), False), (visit(33, 14, 60, 90), True), (visit(33, 14, 61, 90), False),
    (visit(33, 14, 30, 90)[:2], False),                                         # Still there, so it isn't known to be short
    (visit(33, 14, 30, 90) + visit(33, 16, 120, 20), True),                     # Coming back later doesn't undo it
    (visit(33, 14, 30, 30) + visit(33, 16, 30, 30), False), (visit(32, 14, 30, 90), False)])   # Day 32 is a Friday
def test_short_visit_on_a_rare_day(today, hit):
    assert ("day_off" in fired(today, weekdays(33 if today[0]["time"] > weekdays(33)[-1]["time"] else 32))) == hit


def long_visit(minutes, mb, sensitive):
    login, *rest = visit(33, 11, minutes, mb)
    return [login, *(ev(33, 11.1 + n / 100, "file_opened", path="S:/HR/x/x.pdf", sensitive=True) for n in range(sensitive)), *rest]


@pytest.mark.parametrize("minutes,mb,sensitive,hit", [
    (150, 81, 4, True), (150, 80, 4, False), (150, 95, 3, False), (420, 95, 4, True), (421, 95, 4, False), (61, 95, 4, True)])
def test_longer_visit_on_a_rare_day(minutes, mb, sensitive, hit):
    little = [e for e in weekdays() if e["type"] != "network_usage"] + [left(d, 16, 1, 20) for d in range(33) if d % 7 < 5]
    assert ("day_off" in fired(long_visit(minutes, mb, sensitive), little)) == hit


def test_a_copy_on_a_rare_day_keeps_its_own_time():
    found = fired(visit(33, 9, 30, 5) + visit(33, 13, 120, 5) + copies(33, 7), weekdays())["day_off"]
    assert found.reason.startswith("Copied 7 files") and found.time.hour == 14      # Not when the first visit ended


def test_longer_visit_compares_with_the_same_time_on_usual_days():
    found = fired(long_visit(150, 90, 5), weekdays())["day_off"]
    assert found.reason.startswith("Opened 5 sensitive files and sent 90 MB in 2.5 hours (usually about ")
    assert found.reason.endswith(" MB in that time) on a Saturday, a day they rarely work.")
    busy = [e for e in weekdays() if e["type"] != "network_usage"] + [left(d, 16, 10, 120) for d in range(33) if d % 7 < 5]
    assert "day_off" not in fired(long_visit(240, 95, 5), busy)      # Usual for someone who sends much every hour


def test_short_visit_compares_with_a_usual_hour_and_explains_itself():
    found = fired(visit(33, 14, 25, 80), weekdays())["day_off"]
    assert found.reason == "Sent 80 MB in a visit of 25 minutes on a Saturday, a day they rarely work."
    busy = [e for e in weekdays() if e["type"] != "network_usage"] + [left(d, 16, 10, 450) for d in range(33) if d % 7 < 5]
    assert "day_off" not in fired(visit(33, 14, 25, 95), busy)       # About 50 MB in a usual hour
    assert "day_off" in fired(visit(33, 14, 25, 105), busy)


@pytest.mark.parametrize("number,minutes,hit", [(14, 5, False), (15, 14, True), (15, 40, False), (40, 14, True)])
def test_quick_files(number, minutes, hit):
    today = [file(TODAY, 10 + n * minutes / 60 / number, sensitive=True) for n in range(number)]
    assert ("quick_files" in fired(today)) == hit


def test_quick_files_compares_with_their_own_fastest_day():
    burst = lambda day, number: [file(day, 12 + n / 1000, sensitive=True) for n in range(number)]
    assert "quick_files" not in fired(burst(TODAY, 24), ordinary() + burst(12, 12))
    assert fired(burst(TODAY, 25), ordinary() + burst(12, 12))["quick_files"].reason == (
        "Opened 25 sensitive files within 15 minutes. Before that, at most 12.")
    assert "quick_files" not in fired([file(TODAY, 12 + n / 1000) for n in range(40)])   # Ordinary files


def program(day, hour, name="rclone.exe"):
    return ev(day, hour, "program_started", program=name)


@pytest.mark.parametrize("today,hit", [
    ([program(33, 10)], False), ([program(33, 10), left(33, 11, 60)], False), ([program(33, 10), left(33, 11, 61)], True),
    ([left(33, 9.5, 61), program(33, 10)], False), ([program(33, 10, "WORD.exe"), left(33, 11, 61)], False)])
def test_new_program(today, hit):
    before = weekdays() + [program(3, 10, "word.exe")]
    assert ("new_program" in fired(today, before)) == hit


def test_new_program_waits_until_programs_are_known():
    today = lambda day: [ev(day, 9, "login"), program(day, 10), left(day, 11, 100)]
    assert "new_program" not in fired(today(18), weekdays(18))
    assert fired(today(32), weekdays(32))["new_program"].reason == (
        "Started rclone.exe for the first time, then sent 100 MB to sites outside the company. A usual day is about 10 MB.")


@pytest.mark.parametrize("opened,pack_at,copy_at,name,hit", [
    (8, 12, 13, "WinRAR.exe", True), (7, 12, 13, "winrar.exe", False), (8, 12, 14, "7z.exe", True), (8, 12, 14.1, "7z.exe", False),
    (8, 12, 11.9, "7z.exe", False), (8, 12, 13, "word.exe", False), (8, 9.5, 11, "7z.exe", False)])   # Last: packed before opening
def test_packed_copy(opened, pack_at, copy_at, name, hit):
    today = [file(TODAY, 10 + n / 5, sensitive=True) for n in range(opened)] + [program(TODAY, pack_at, name), copy(TODAY, copy_at)]
    assert ("packed_copy" in fired(today)) == hit


def test_packed_copy_compares_with_their_usual_day_and_explains_itself():
    before = ordinary() + [file(d, 10 + n / 5, sensitive=True) for d in range(TODAY) for n in range(9)]
    today = lambda number: [file(TODAY, 10 + n / 6, sensitive=True) for n in range(number)] + [
        program(TODAY, 12, "7z.exe"), copy(TODAY, 12.5), copy(TODAY, 12.6)]
    assert "packed_copy" not in fired(today(8), before)
    found = fired(today(9), before)["packed_copy"]
    assert found.reason == ("Opened 9 sensitive files, started a program that packs files, then copied 2 files to USB (2 MB). "
                            "A usual day is about 9 sensitive files.")
    assert found.time.hour == 12 and len(found.event_ids) == 12


def sent_parts(parts, before=()):
    """MB sent outside on the days after 30 ordinary ones. A usual day is 5 MB."""
    events = [e for e in ordinary(30 + len(parts)) if e["type"] != "network_usage"]
    amounts = {d: 5 for d in range(30)} | dict(before) | {30 + n: mb for n, mb in enumerate(parts)}
    events += [left(d, 15, mb, 100 + mb) for d, mb in amounts.items()]
    return [f for f in find_slow_theft(events, analyse(events, "HR")) if f.rule == "sent_in_parts"]


@pytest.mark.parametrize("parts,hit", [
    ([80, 80], True), ([74, 74], False), ([60, 100], False), ([80, 5, 5, 5, 80], True), ([80, 5, 5, 5, 5, 80], False),
    ([50, 50, 51], True), ([50, 50, 49], False), ([30, 80, 80, 5], True), ([55, 5, 5, 55, 5, 5, 5, 5, 5, 55], True),
    ([55, 5, 5, 55, 5, 5, 5, 5, 5, 5, 55], False), ([149], False)])
def test_sent_in_parts(parts, hit):
    assert bool(sent_parts(parts)) == hit


def test_sent_in_parts_compares_the_number_of_high_days():
    assert sent_parts([80, 80], before={12: 140})                       # One big day before doesn't hide it
    twice = sent_parts([80, 80], before={12: 140, 14: 140})             # Two within a week had happened before
    assert [f.time.day for f in twice] == [21]                          # So only that first time is reported
    found, = sent_parts([80, 5, 90])
    assert found.reason == "Sent 170 MB to sites outside the company on 2 of 3 working days. A usual day is about 5 MB."


def test_sent_in_parts_is_one_finding_and_never_counted_twice():
    assert len(sent_parts([80, 80, 80, 80])) == 1
    assert sent_parts([80, 200]) == []     # Day two is reported by much_sent


def in_parts(parts, before=(), sensitive=False):
    """Copies on the days after 30 ordinary ones."""
    events = ordinary(30 + len(parts)) + [copy(d, 12 + n / 100) for d, number in before for n in range(number)]
    events += [copy(30 + d, 12 + n / 100, sensitive) for d, number in enumerate(parts) for n in range(number)]
    return [f for f in find_slow_theft(events, analyse(events, "HR")) if f.rule == "copied_in_parts"]


@pytest.mark.parametrize("parts,hit", [
    ([11, 11, 2], False), ([11, 11, 3], True), ([9, 0, 9, 9], True), ([24], False), ([5, 5, 5, 5, 5], True), ([5, 5, 5, 5, 0, 0, 5], False)])
def test_copied_in_parts(parts, hit):
    assert bool(in_parts(parts)) == hit


def test_copied_in_parts_compares_with_the_most_before():
    assert not in_parts([15, 15], before=[(12, 10), (13, 10)])
    found, = in_parts([16, 15], before=[(12, 10), (13, 10)])
    assert found.reason == "Copied 31 files to USB in 2 working days (31 MB). Before that, at most 20 files in 2 days."
    assert in_parts([4, 4], sensitive=True) and not in_parts([4, 3], sensitive=True)


def test_copying_in_parts_is_one_finding_and_never_counted_twice():
    assert len(in_parts([11] * 5)) == 1
    assert in_parts([3, 30]) == []        # Day two is big_usb_copy already
    found, = in_parts([30, 9, 9, 9])      # A day that was reported already doesn't hide the days after it
    assert found.facts["copied"] == 27


# --- Points, levels and grouping ---

def finding(rule, hours):
    moment = DAY0 + timedelta(hours=hours)
    return Finding(rule, f"{rule}:{hours}", moment, moment, "", "PC-01")


@pytest.mark.parametrize("score,level", [(15, "Low"), (29, "Low"), (30, "Medium"), (59, "Medium"), (60, "High")])
def test_levels(score, level):
    assert level_for(score) == level


def test_points_match_the_plan():
    assert {k: r.points for k, r in RULES.items()} == {
        "unusual_hours": 30, "usb_odd_hours": 30, "rare_usb": 30, "busy_usb": 30, "failed_logins": 25, "different_computer": 20, "new_usb": 25, "big_usb_copy": 30,
        "many_files": 25, "outside_role": 30, "much_sent": 30, "computer_silent": 15,
        "slow_theft": 30, "slow_upload": 30, "unusual_day": 30, "weak_signs": 30,
        "day_off": 30, "quick_files": 30, "new_program": 30, "copied_in_parts": 30, "packed_copy": 30, "sent_in_parts": 30}


def test_one_attack_with_five_signs_is_one_alert():
    alerts = group([finding(r, n / 10) for n, r in enumerate(
        ["unusual_hours", "different_computer", "failed_logins", "new_usb", "many_files"])])
    assert len(alerts) == 1 and alerts[0].score == 125 and alerts[0].level == "High"


def test_grouping_limits():
    assert len(group([finding("new_usb", 0), finding("much_sent", 24)])) == 1
    assert len(group([finding("new_usb", 0), finding("much_sent", 24.1)])) == 2
    daily = [finding("outside_role", 20 * n) for n in range(12)]
    assert [len(a.findings) for a in group(daily)] == [9, 3]  # A new alert after 7 days


def test_points_add_up_only_within_24_hours_and_once_per_rule():
    apart = Alert([finding("new_usb", 0), finding("unusual_hours", 20), finding("much_sent", 40)])
    assert apart.score == 60  # Never all three within 24 hours
    assert Alert([finding("new_usb", 0), finding("new_usb", 5)]).score == 25


def test_a_real_usb_theft_scores_high():
    theft = [ev(TODAY, 23, "login", "PC-01"), ev(TODAY, 23.1, "usb_connected", device_id="N", device_name="N")]
    theft += [file(TODAY, 23.1 + n / 200, sensitive=True) for n in range(80)]
    alerts = group(analyse(ordinary(TODAY + 1) + theft, "HR"))
    assert [(a.score, a.level) for a in alerts] == [(110, "High")]   # Also opened quickly
