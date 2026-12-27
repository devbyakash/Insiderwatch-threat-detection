"""The slow-theft check and the model."""

import random
from datetime import timedelta

import pytest

from server.detector import Detector
from server.model import FEATURES, MIN_TRAINING_DAYS, Model, person_days
from server.slow_theft import find_slow_theft
from test_detector import store
from test_rules import DAY0, ev, file, ordinary

# --- Slow theft ---


def copying(copy_days, days, files=3):
    """Works every day, and copies a few files on the given days."""
    events = [ev(d, 9, "login") for d in range(days)]
    for d in copy_days:
        events += [ev(d, 14 + n / 10, "usb_copy", device_id="OWN", path="S:/HR/x/x.pdf", size_bytes=1_000_000) for n in range(files)]
    return events


@pytest.mark.parametrize("copied,hit", [(7, False), (8, True), (10, True)])
def test_copying_almost_daily_needs_8_of_10_days(copied, hit):
    # With 22 days, only the two-week check has enough earlier days
    assert bool(find_slow_theft(copying(range(22 - copied, 22), 22))) == hit


@pytest.mark.parametrize("copied,hit", [(5, False), (6, True)])
def test_copying_a_few_times_a_week_needs_6_of_15_days(copied, hit):
    days = [25 + 2 * n for n in range(copied)]
    assert bool(find_slow_theft(copying(days, days[-1] + 1))) == hit


@pytest.mark.parametrize("before,hit", [(2, True), (6, False)])  # Of the 30 days before
def test_a_few_times_a_week_must_not_be_the_old_habit(before, hit):
    habit = [3 + 4 * n for n in range(before)]
    assert bool(find_slow_theft(copying([*habit, *(30 + 2 * n for n in range(7))], 45))) == hit


@pytest.mark.parametrize("before,hit", [(8, True), (12, False)])  # 40% and 60% of the 20 days before
def test_slow_theft_must_be_twice_as_often_as_before(before, hit):
    assert bool(find_slow_theft(copying([*range(before), *range(20, 30)], 30))) == hit


@pytest.mark.parametrize("days,hit", [(19, False), (20, True)])
def test_slow_theft_needs_earlier_days_to_compare(days, hit):
    assert bool(find_slow_theft(copying(range(days - 10, days), days))) == hit


def test_long_theft_stays_one_finding_and_never_becomes_usual():
    found = find_slow_theft(copying(range(30, 70), 70))
    assert len(found) == 1
    assert found[0].facts["copied"] == 120 and len(found[0].event_ids) == 120
    assert "never did" in found[0].reason and "on 40 of" in found[0].reason
    assert found[0].time.date() == (DAY0 + timedelta(days=35)).date()  # Known on the 6th day, not at the end


def test_slow_theft_result_does_not_use_the_future():
    events = copying(range(30, 60), 60)
    until = (DAY0 + timedelta(days=40)).isoformat()
    early = find_slow_theft([e for e in events if e["time"] < until])
    assert early[0].time == find_slow_theft(events)[0].time and early[0].key == find_slow_theft(events)[0].key


def test_two_separate_thefts_are_two_findings():
    assert len(find_slow_theft(copying([*range(20, 30), *range(60, 70)], 70))) == 2


# --- Slow uploads ---


def sending(amounts, first=0):
    return [e for d, mb in enumerate(amounts, first) for e in
            (ev(d, 9, "login"), ev(d, 12, "network_usage", bytes_sent=mb * 500_000),
             ev(d, 17, "network_usage", bytes_sent=mb * 500_000))]


USUAL = [120, 110, 100, 90, 80] * 4    # A high day is over 110, the middle is 100


@pytest.mark.parametrize("today,hit", [
    ([140] * 8, False), ([140] * 9, True), ([140] * 9 + [100], True), ([140] * 8 + [100] * 2, False),
    ([129] * 10, False), ([130] * 10, True)])
def test_slow_upload_limits(today, hit):
    found = find_slow_theft(sending(USUAL + today))
    assert [f.rule for f in found] == ["slow_upload"] * hit


def test_long_upload_stays_one_finding_and_never_becomes_usual():
    events = sending(USUAL + [150] * 45)
    found, = find_slow_theft(events)
    assert found.reason.endswith("about 150 MB a day. Before that, about 100 MB.")
    assert found.time.date() == (DAY0 + timedelta(days=28)).date()  # 9 high days in the last 10
    early, = find_slow_theft([e for e in events if e["time"] < (DAY0 + timedelta(days=32)).isoformat()])
    assert (early.key, early.time) == (found.key, found.time)       # The future changes nothing


def test_one_huge_day_is_not_a_slow_upload():
    assert find_slow_theft(sending(USUAL + [100] * 5 + [5000] + [100] * 10)) == []


def leaving(outside, total=300):
    return [e for d, mb in enumerate(outside) for e in
            (ev(d, 9, "login"), ev(d, 12, "network_usage", bytes_sent=total * 1_000_000, outside_bytes=mb * 1_000_000))]


@pytest.mark.parametrize("today,hit", [([60] * 5, False), ([60] * 6, True), ([40] * 7, False), ([41] * 7, True)])
def test_small_uploads_outside_the_company(today, hit):
    found = [f for f in find_slow_theft(leaving([10] * 20 + today)) if f.rule == "slow_upload"]   # The total never changes, so only the destination shows it
    assert bool(found) == hit
    if hit:
        assert "to sites outside the company on" in found[0].reason and found[0].facts["usual"] == 10_000_000


def test_someone_who_always_sends_much_outside_is_usual():
    assert find_slow_theft(leaving([60] * 40)) == []


def test_one_upload_theft_is_one_finding():
    events = sending(USUAL + [200] * 15)
    for e in events:
        if e["type"] == "network_usage":
            e["details"]["outside_bytes"] = 5_000_000 if e["details"]["bytes_sent"] < 70_000_000 else 60_000_000
    # The first high days may be reported as sent in parts, but never again once it's known as a slow upload
    assert sorted(f.rule for f in find_slow_theft(events)) == ["sent_in_parts", "slow_upload"]


def copying_marked(sensitive_days, ordinary_days, days):
    events = copying([*sensitive_days, *ordinary_days], days)
    secret = {(DAY0 + timedelta(days=d)).date().isoformat() for d in sensitive_days}
    for e in events:
        if e["type"] == "usb_copy":
            e["details"]["sensitive"] = e["time"][:10] in secret
    return events


@pytest.mark.parametrize("sensitive,ordinary_days,hit", [(5, 0, True), (4, 0, False), (0, 7, False), (4, 3, False)])
def test_only_sensitive_copies_count_when_computers_say_which(sensitive, ordinary_days, hit):
    days = [31 + 2 * n for n in range(7)]
    chosen, other = days[-sensitive:] if sensitive else [], days[:ordinary_days]
    found = [f for f in find_slow_theft(copying_marked(chosen, other, 45)) if f.rule == "slow_theft"]
    assert bool(found) == hit
    if hit:
        assert "(15 sensitive, 15 MB)" in found[0].reason


# --- What the model sees ---

def last_day(extra, department="HR"):
    day = person_days("EMP001", ordinary() + extra, department)[-1]
    return dict(zip(FEATURES, day.values)), day


def test_usual_day_is_zero_everywhere():
    values, _ = last_day(ordinary(21)[-24:])
    assert max(values.values()) < 0.2


def test_doing_less_than_usual_is_not_unusual():
    values, _ = last_day([ev(20, 10, "login"), file(20, 11)])
    assert set(values.values()) == {0.0}


def test_each_sign_raises_its_own_value():
    usb = [ev(20, 10, "usb_connected", device_id="N", device_name="N"),
           *[ev(20, 10 + n / 99, "usb_copy", device_id="N", path="S:/HR/x/x.pdf", size_bytes=9) for n in range(9)]]
    for name, extra in {
        "files": [file(20, 9 + n / 20) for n in range(100)],
        "sensitive": [file(20, 9 + n / 3, sensitive=True) for n in range(20)],
        "outside": [file(20, 10 + n / 3, "Finance") for n in range(9)],
        "burst": [file(20, 10 + n / 99) for n in range(20)],
        "sent": [ev(20, 10, "network_usage", bytes_sent=10**9)],
        "copies": usb, "new_usb": usb,
        "failed": [ev(20, 9 + n / 99, "login_failed") for n in range(3)] + [ev(20, 10, "login")],
        "hours": [ev(20, 23, "login")],
        "new_computer": [ev(20, 10, "login", "PC-02")],
    }.items():
        values, day = last_day(extra)
        assert values[name] > 0.5, name
        assert day.words[name] and day.evidence[name], name


def test_first_ten_days_are_for_learning():
    assert len(person_days("EMP001", ordinary(10), "HR")) == 0
    assert len(person_days("EMP001", ordinary(11), "HR")) == 1


# --- The model itself ---

def team(days=60, people=8, odd=()):
    """Several people with slightly different days. odd: {(person, day): extra events}"""
    events, rng = {}, random.Random(1)
    for p in range(people):
        own = []
        for d in range(days):
            own += [ev(d, 9 + rng.random() / 2, "login"), ev(d, 17 + rng.random(), "logout"),
                    ev(d, 16, "network_usage", bytes_sent=int(rng.lognormvariate(18, 0.4)))]
            own += [file(d, 9.5 + 7 * rng.random(), sensitive=rng.random() < 0.2) for _ in range(rng.randint(12, 30))]
        events[f"P{p}"] = own
    for (p, d), extra in dict(odd).items():
        events[p] += extra(d)
    return events


def night_theft(d):
    return [ev(d, 23, "login"), ev(d, 23.1, "usb_connected", device_id="N", device_name="N"),
            *[file(d, 23 + n / 99, sensitive=True) for n in range(60)]]


def all_days(events):
    return [d for user, own in events.items() for d in person_days(user, own, "HR")]


def test_model_finds_the_odd_day_and_says_why():
    found = Model().find(all_days(team(odd={("P3", 55): night_theft})))
    [finding] = [f for f in found["P3"] if f.key.endswith(str((DAY0 + timedelta(days=55)).date()))]
    assert finding.points == 30
    assert set(finding.facts["signs"]) & {"hours", "new_usb", "burst", "sensitive"}
    assert "More unusual than 99.9% of earlier days" in finding.reason and finding.event_ids
    assert finding.time >= DAY0 + timedelta(days=55, hours=23)  # Not the normal files of that morning


def test_ordinary_days_are_rarely_flagged():
    days = all_days(team())
    assert sum(map(len, Model().find(days).values())) < len(days) * 0.05


def test_model_never_uses_the_future():
    """Whatever happens later, earlier findings stay exactly the same."""
    calm = all_days(team(odd={("P3", 40): night_theft}))
    until = (DAY0 + timedelta(days=45)).date()
    wild = [d for d in all_days(team(odd={("P3", 40): night_theft, **{(f"P{p}", d): night_theft for p in range(8) for d in range(46, 60)}}))]
    # Event IDs are new each time, so compare everything else
    show = lambda found: {(u, f.key, f.reason, f.points) for u, fs in found.items() for f in fs if f.time.date() < until}
    short = [d for d in calm if d.day < until]
    assert show(Model().find(short)) == show(Model().find(calm)) == show(Model().find(wild)) != set()


def test_model_gives_the_same_answer_again_and_in_any_order():
    days = all_days(team(odd={("P3", 55): night_theft}))
    model = Model()
    first = model.find(days)
    assert model.find(days) == first == Model().find(days[::-1])


def test_model_waits_for_enough_days():
    few = all_days(team(days=20, people=8))
    assert len(few) < MIN_TRAINING_DAYS and Model().find(few) == {}
    assert Model().find([]) == {}


# --- Inside the server ---

@pytest.fixture
def running(db):
    db.add_computer("PC-01")
    for user, own in team(odd={("P3", 55): night_theft}).items():
        db.set_employee(user, "HR")
        store(db, [{**e, "user": user} for e in own])
    return db, Detector(db)


def rules_of(db, user="P3"):
    return {f.rule for a in db.alert_list(user=user) for f in db.alert(a["id"])["findings"]}


def test_detector_adds_the_model_to_the_same_alert(running):
    db, detector = running
    detector.check_new_events()
    detector.check_unusual_days()  # Too many new events at once, so the model waits
    before = [a["id"] for a in db.alert_list(user="P3")]
    assert "unusual_day" not in rules_of(db) and before
    detector.check_new_events()
    detector.check_unusual_days()
    assert {"unusual_day", "new_usb", "unusual_hours"} <= rules_of(db)
    assert set(before) <= {a["id"] for a in db.alert_list(user="P3")}
    stored = db.alert_list()
    again = Detector(db)  # A restart gives the same result
    for _ in range(2):
        again.check_new_events()
        again.check_unusual_days()
    assert db.alert_list() == stored


def test_rules_still_work_without_the_model_libraries(running, monkeypatch):
    db, detector = running
    monkeypatch.setattr(Model, "find", lambda self, days: (_ for _ in ()).throw(ImportError()))
    for _ in range(3):
        detector.check_new_events()
        detector.check_unusual_days()
    assert detector.model is None and "new_usb" in rules_of(db)


def test_a_crashing_model_does_not_stop_the_other_checks(running, monkeypatch):
    db, detector = running
    done = []
    monkeypatch.setattr(Model, "find", lambda self, days: (_ for _ in ()).throw(ValueError("broken")))
    monkeypatch.setattr(detector, "check_weak_signs", lambda: done.append("weak"))
    for _ in range(3):
        detector.check_new_events()
        detector.check_unusual_days()
    assert done == ["weak"] and "new_usb" in rules_of(db)
    assert detector.model is not None  # Tried again when new events arrive


def test_every_check_runs_even_if_one_fails(db, monkeypatch):
    detector, done = Detector(db), []
    monkeypatch.setattr(detector, "check_new_events", lambda: 1 / 0)
    monkeypatch.setattr(detector, "check_unusual_days", lambda: 1 / 0)
    monkeypatch.setattr(detector, "check_silent_computers", lambda: (done.append(1), detector._stop.set()))
    detector._run()
    assert done == [1]
