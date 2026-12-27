"""The complete detection on whole simulated companies."""

import pytest

from server.detector import Detector
from server.model import Model, person_days
from server.slow_theft import analyse_all
from server.weak_signs import with_weak_signs
from simulator.activity import Company
from simulator.history import build_history
from simulator.score import LAST_DAY, score_company
from test_detector import store


def test_stored_alerts_match_a_direct_calculation(db):
    company, history = Company(42), build_history(42, LAST_DAY)
    for p in company.people:
        db.add_computer(p.computer)
        db.set_employee(p.name, p.department)
    detector = Detector(db)
    for p in company.people:  # Computer by computer, as the simulator sends them, checked in between
        store(db, [e for e in history.events if e["computer"] == p.computer], p.computer)
        if p.name in ("EMP005", "EMP020"):
            detector.check_new_events()
            detector.busy = False
            detector.check_unusual_days()
    stored = {(a["user"], f.key, f.reason) for a in db.alerts() for f in db.alert(a["id"])["findings"]}

    own = {p: [e for e in history.events if e["user"] == p.name] for p in company.people}
    unusual = Model().find(d for p, events in own.items() for d in person_days(p.name, events, p.department))
    direct = {(p.name, f.key, f.reason) for p, events in own.items() for f in with_weak_signs(
        sum(analyse_all(events, p.department), []) + unusual.get(p.name, []))}
    assert stored == direct and len(stored) > 30


@pytest.mark.parametrize("seed", [300, 301])
def test_everything_together_beats_the_rules_alone(seed):
    result = score_company(seed)
    caught = lambda name: sum(score >= 30 for _, score, _ in result[name]["attacks"])
    assert caught("everything") >= max(3, caught("rules"))
    # An attack that lasts weeks, or adds to a longer pattern, can give a second alert. Most give one
    alerts = [n for _, score, n in result["everything"]["attacks"] if score >= 30]
    assert sum(alerts) / len(alerts) <= 1.5
    assert sum(result["everything"]["wrong"].values()) <= 25
