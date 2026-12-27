"""Is the pretend company correct, repeatable and not too easy?"""

import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean

import pytest

from server.events import check_event
from simulator.config import OFFICE_TZ
from simulator.history import build_history
from simulator.people import NIGHT_SHIFT, STAFF, hire_everyone
from simulator.stories import LIFELIKE_FRESH, LIFELIKE_PRACTICE, PRACTICE, STORIES

LAST_DAY = date(2026, 12, 24)
SEEDS = (42, 7, 99)


@pytest.fixture(scope="module", params=SEEDS)
def history(request):
    return build_history(request.param, LAST_DAY)


def when(event):
    return datetime.fromisoformat(event["time"]).astimezone(OFFICE_TZ)


def attack_ids(history):
    return {i for x in history.incidents if x["is_attack"] for i in x["event_ids"]}


def test_twenty_people_with_their_own_computers():
    people = hire_everyone(42)
    assert len(people) == 20
    assert len({p.computer for p in people}) == 20
    assert {p.department for p in people} == set(STAFF)
    assert len({(p.start_hour, p.files, p.upload_mb) for p in people}) == 20


def test_same_seed_same_data_and_other_seed_other_data():
    first, again = build_history(42, LAST_DAY), build_history(42, LAST_DAY)
    assert first.events == again.events and first.answer_key() == again.answer_key()
    assert build_history(7, LAST_DAY).events != first.events


def test_every_event_is_valid_and_unique(history):
    assert [r for e in history.events if (r := check_event(e, e["computer"])[1])] == []
    assert len({e["event_id"] for e in history.events}) == len(history.events)


def test_covers_ninety_days(history):
    days = {when(e).date() for e in history.events}
    assert history.last_day - history.first_day == timedelta(days=89)
    assert min(days) >= history.first_day and max(days) <= history.last_day
    assert len({e["user"] for e in history.events}) == 20


def test_events_carry_no_hint_that_they_are_attacks(history):
    assert {frozenset(e) for e in history.events} == {
        frozenset({"event_id", "computer", "user", "time", "type", "details"})}
    text = json.dumps(history.events).lower()
    assert not [w for w in ("attack", "incident", "theft", "suspicious", "held_back", *STORIES) if w in text]
    # An attack's IDs and time format must look like everyone else's
    bad = attack_ids(history)
    shapes = lambda chosen: {(len(e["event_id"]), e["event_id"][14], len(e["time"])) for e in chosen}
    assert shapes(e for e in history.events if e["event_id"] in bad) == shapes(
        e for e in history.events if e["event_id"] not in bad)


def test_answer_key_matches_the_events(history):
    by_id = {e["event_id"]: e for e in history.events}
    for incident in history.incidents:
        events = [by_id[i] for i in incident["event_ids"]]
        assert events and {e["user"] for e in events} == {incident["user"]}
        assert incident["start"] == min(e["time"] for e in events)
        assert incident["end"] == max(e["time"] for e in events)
        first, last = history.periods[incident["period"]]
        assert first <= str(when(events[0]).date()) and str(max(map(when, events)).date()) <= last


def test_attacks_are_in_the_right_periods(history):
    attacks = [i for i in history.incidents if i["is_attack"]]
    assert not [i for i in attacks if i["period"] == "learn"]
    assert not [i for i in attacks if i["held_back"] and i["period"] != "test"]
    assert {i["story"] for i in attacks if i["period"] == "test"} == {s.key for s in STORIES.values() if s.attack}
    for period in ("learn", "tune", "test"):
        assert any(not i["is_attack"] and i["period"] == period for i in history.incidents)


def test_practice_attacks_change_nothing_else():
    plain, practice = build_history(42, LAST_DAY), build_history(42, LAST_DAY, practice=True)
    extra = [i for i in practice.incidents if i not in plain.incidents]
    assert {i["story"] for i in extra} == {s.key for s in PRACTICE} | {"quiet_insider"} and {i["period"] for i in extra} == {"tune"}
    added = {e for i in extra for e in i["event_ids"]}
    assert [e for e in practice.events if e["event_id"] not in added] == plain.events
    assert max(i["end"] for i in extra)[:10] <= practice.periods["tune"][1]


def test_people_and_departments_have_different_habits(history):
    incident_ids = {i for x in history.incidents for i in x["event_ids"]}
    normal = [e for e in history.events if e["event_id"] not in incident_ids]
    opened, logins = defaultdict(Counter), defaultdict(list)
    for e in normal:
        if e["type"] == "file_opened":
            opened[e["user"]][when(e).date()] += 1
        elif e["type"] == "login":
            logins[e["user"]].append(when(e).hour)
    per_day = {u: mean(c.values()) for u, c in opened.items()}
    team = lambda d: mean(per_day[u] for u in STAFF[d])
    assert team("Development") > team("Sales") * 1.3
    night = lambda u: mean(h >= 20 or h < 6 for h in logins[u])
    assert night(NIGHT_SHIFT) > 0.9
    assert all(night(u) < 0.1 for u in logins if u != NIGHT_SHIFT)


def test_weekends_are_quiet(history):
    per_day = Counter(when(e).date() for e in history.events)
    weekend = [n for d, n in per_day.items() if d.weekday() >= 5]
    weekday = [n for d, n in per_day.items() if d.weekday() < 5]
    assert sum(weekend) / len(weekday) < mean(weekday) * 0.2


# --- Not too easy ---

def simple_rules(history):
    """Days flagged by each obvious rule, using what was usual in the first 45 days."""
    learn_end = history.first_day + timedelta(days=45)
    days = defaultdict(list)
    for e in history.events:
        days[e["user"], when(e).date()].append(e)
    usual, own_pc, known_usb = defaultdict(lambda: defaultdict(list)), {}, defaultdict(set)
    count = lambda es, t: sum(e["type"] == t for e in es)
    sent = lambda es: sum(e["details"].get("bytes_sent", 0) for e in es)
    for (user, day), es in days.items():
        if day < learn_end:
            usual[user]["files"].append(count(es, "file_opened"))
            usual[user]["sent"].append(sent(es))
            known_usb[user] |= {e["details"]["device_id"] for e in es if e["type"] == "usb_connected"}
            own_pc.setdefault(user, Counter()).update(e["computer"] for e in es)
    flags = defaultdict(set)
    for (user, day), es in days.items():
        if day < learn_end:
            continue
        main = own_pc[user].most_common(1)[0][0]
        for rule, hit in {
            "night login": any(e["type"] == "login" and (when(e).hour >= 20 or when(e).hour < 6) for e in es),
            "new usb": any(e["type"] == "usb_connected" and e["details"]["device_id"] not in known_usb[user] for e in es),
            "failed logins": count(es, "login_failed") >= 5,
            "other computer": any(e["computer"] != main for e in es),
            "many files": count(es, "file_opened") > 3 * mean(usual[user]["files"]),
            "much sent": sent(es) > 3 * mean(usual[user]["sent"]),
        }.items():
            if hit:
                flags[rule].add((user, day))
    return flags


def test_no_single_simple_rule_solves_it(history):
    flags = simple_rules(history)
    days_of = lambda attack: [
        {(i["user"], when(e).date()) for e in history.events if e["event_id"] in set(i["event_ids"])}
        for i in history.incidents if i["is_attack"] == attack]
    attacks, harmless = days_of(True), days_of(False)
    every_attack_day = set().union(*attacks)
    assert len(flags) == 6
    for rule, flagged in flags.items():
        caught = sum(bool(a & flagged) for a in attacks)
        assert caught < len(attacks) * 0.7, f"'{rule}' alone catches {caught} of {len(attacks)}"
        assert flagged - every_attack_day, f"'{rule}' is never wrong"
    assert any(h & set().union(*flags.values()) for h in harmless)


def test_server_never_touches_the_simulator_or_answer_key():
    for file in (Path(__file__).parent.parent / "server").glob("*.py"):
        text = file.read_text("utf-8").lower()
        assert not [w for w in ("simulator", "sim_data", "answer_key", "sim_dir") if w in text], file.name


# --- Lifelike companies ---

def test_lifelike_only_adds_honest_work():
    plain, more = build_history(42, LAST_DAY), build_history(42, LAST_DAY, lifelike=True)
    attacks = lambda h: [i["story"] for i in h.incidents if i["is_attack"]]
    ids = {e["event_id"] for e in more.events}
    assert len(ids) == len(more.events) and attacks(more) == attacks(plain)
    incident = {i for x in plain.incidents for i in x["event_ids"]}
    assert {e["event_id"] for e in plain.events} - incident <= ids
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    weekend = lambda h: {(e["user"], when(e).date()) for e in h.events if e["type"] == "login" and when(e).weekday() >= 5}
    assert len(weekend(more)) > len(weekend(plain)) + 10


def test_lifelike_attacks_come_in_the_right_period():
    stories = lambda h, period: {i["story"] for i in h.incidents if i["is_attack"] and i["period"] == period}
    practice = build_history(42, LAST_DAY, practice=True, lifelike=True)
    final = build_history(42, LAST_DAY, fresh=True, lifelike=True)
    new, held_back = {s.key for s in LIFELIKE_PRACTICE}, {s.key for s in LIFELIKE_FRESH}
    assert new <= stories(practice, "tune") and not held_back & (stories(practice, "tune") | stories(practice, "test"))
    assert held_back <= stories(final, "test") and all(s.held_back for s in LIFELIKE_FRESH)
    assert [e["event_id"] for e in final.events] == [e["event_id"] for e in build_history(42, LAST_DAY, fresh=True, lifelike=True).events]


def test_packing_only_adds_packed_files():
    plain, more = (build_history(42, LAST_DAY, fresh=True, lifelike=True, packing=p) for p in (False, True))
    added = [i for i in more.incidents if i["story"] not in {x["story"] for x in plain.incidents}]
    assert [i["story"] for i in added] == ["packed_later"] * 2 and all(i["held_back"] and i["period"] == "test" for i in added)
    assert {e["event_id"] for e in plain.events} <= {e["event_id"] for e in more.events}
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, lifelike=True, packing=True)
    assert "packed_later" not in {i["story"] for i in practice.incidents} and "packed_theft" in {i["story"] for i in practice.incidents}


def test_weekends_only_adds_weekend_work():
    plain, more = (build_history(42, LAST_DAY, fresh=True, lifelike=True, packing=True, weekends=w) for w in (False, True))
    old = {e["event_id"] for e in plain.events}
    assert old <= {e["event_id"] for e in more.events}
    assert all(when(e).weekday() >= 5 for e in more.events if e["event_id"] not in old)
    assert [i["story"] for i in more.incidents].count("weekend_errand") == 2
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, lifelike=True, packing=True, weekends=True)
    assert "weekend_errand" not in {i["story"] for i in practice.incidents}


def test_splits_only_adds_uploads():
    flags = dict(lifelike=True, packing=True, weekends=True)
    plain, more = (build_history(42, LAST_DAY, fresh=True, splits=s, **flags) for s in (False, True))
    old = {e["event_id"] for e in plain.events}
    assert old <= {e["event_id"] for e in more.events}
    assert {e["type"] for e in more.events if e["event_id"] not in old} == {"network_usage"}
    assert [i["story"] for i in more.incidents].count("upload_with_gaps") == 2
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, splits=True, **flags)
    assert "upload_with_gaps" not in {i["story"] for i in practice.incidents}


def test_visits_only_adds_short_weekend_visits():
    flags = dict(lifelike=True, packing=True, weekends=True, splits=True)
    plain, more = (build_history(42, LAST_DAY, fresh=True, visits=v, **flags) for v in (False, True))
    old = {e["event_id"] for e in plain.events}
    assert old <= {e["event_id"] for e in more.events}
    assert all(when(e).weekday() >= 5 for e in more.events if e["event_id"] not in old)
    assert [i["story"] for i in more.incidents].count("weekend_twice") == 2
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, visits=True, **flags)
    assert "weekend_twice" not in {i["story"] for i in practice.incidents}


def test_copying_only_adds_copies_to_known_drives():
    flags = dict(lifelike=True, packing=True, weekends=True, splits=True, visits=True)
    plain, more = (build_history(42, LAST_DAY, fresh=True, copying=c, **flags) for c in (False, True))
    old = {e["event_id"] for e in plain.events}
    assert old <= {e["event_id"] for e in more.events}
    assert {e["type"] for e in more.events if e["event_id"] not in old} == {"usb_connected", "usb_copy"}
    assert [i["story"] for i in more.incidents].count("unmarked_rounds") == 2
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, copying=True, **flags)
    assert "unmarked_rounds" not in {i["story"] for i in practice.incidents}


def test_syncing_only_adds_weekend_work():
    flags = dict(lifelike=True, packing=True, weekends=True, splits=True, visits=True, copying=True)
    plain, more = (build_history(42, LAST_DAY, fresh=True, syncing=c, **flags) for c in (False, True))
    old = {e["event_id"] for e in plain.events}
    assert old <= {e["event_id"] for e in more.events}
    assert all(when(e).weekday() >= 5 for e in more.events if e["event_id"] not in old)
    assert [i["story"] for i in more.incidents].count("weekend_shift") == 2
    assert [r for e in more.events if (r := check_event(e, e["computer"])[1])] == []
    practice = build_history(42, LAST_DAY, practice=True, syncing=True, **flags)
    assert "weekend_shift" not in {i["story"] for i in practice.incidents}
