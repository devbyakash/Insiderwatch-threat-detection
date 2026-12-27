"""Compares the alerts with the answer key. The server never uses this file."""

import hashlib
import json
import os
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from server.alerts import MEDIUM, group
from server.model import Model, person_days
from server.slow_theft import analyse_all
from server.weak_signs import find_weak_signs

from .activity import Company
from .config import PROJECT_DIR, TEST, TUNE
from .history import build_history

LAST_DAY = date(2026, 12, 24)  # Fixed, so a score can be repeated on any day
METHODS = {
    "rules": {"rules"},
    "model": {"model"},
    "rules + slow check": {"rules", "slow"},
    "without small signs": {"rules", "slow", "model"},
    "everything": {"rules", "slow", "model", "weak"},
}
NEWEST = {"before split check": {"sent_in_parts"},   # Checks added last, to show what they change
          "before newest 6": {"sent_in_parts", "packed_copy", "day_off", "quick_files", "new_program", "copied_in_parts"}}


def score_company(seed: int, period: str = "tune", fresh: bool = False, lifelike: bool = False, packing: bool = False,
                  weekends: bool = False, splits: bool = False, visits: bool = False,
                  copying: bool = False, syncing: bool = False) -> dict[str, dict]:
    """Run each method on one simulated company and mark the results."""
    history = build_history(seed, LAST_DAY, practice=period == "tune", fresh=fresh, lifelike=lifelike, packing=packing,
                            weekends=weekends, splits=splits, visits=visits, copying=copying, syncing=syncing)
    departments = {p.name: p.department for p in Company(seed).people}
    events = defaultdict(list)
    for event in history.events:
        events[event["user"]].append(event)
    unusual = Model().find(d for user, own in events.items() for d in person_days(user, own, departments[user]))
    findings = {}
    for user, own in events.items():
        found, slow = analyse_all(own, departments[user])
        findings[user] = {"rules": found, "slow": slow, "model": unusual.get(user, [])}
    for by_part in findings.values():
        by_part["weak"] = find_weak_signs([f for part in by_part.values() for f in part])
    marks = {name: _mark(history, period, [
        (user, alert) for user, by_part in findings.items()
        for alert in group([f for part in parts for f in by_part[part]])
    ]) for name, parts in METHODS.items()}
    earlier = {}
    for name, newest in NEWEST.items():
        found = {user: [f for part in ("rules", "slow", "model") for f in by_part[part] if f.rule not in newest]
                 for user, by_part in findings.items()}
        earlier[name] = _mark(history, period, [
            (user, alert) for user, own in found.items() for alert in group(own + find_weak_signs(own))])
    return earlier | marks


def _mark(history, period: str, alerts: list) -> dict:
    first, last = history.periods[period]
    incidents = [i for i in history.incidents if i["period"] == period]
    owner = {event_id: n for n, i in enumerate(incidents) for event_id in i["event_ids"]}
    # An alert about another period's attack isn't a false alarm, even if it starts in this one
    other = {e for i in history.incidents if i["is_attack"] and i["period"] != period for e in i["event_ids"]}
    best, alert_count, wrong, low = {}, Counter(), Counter(), 0
    for user, alert in alerts:
        ids = [e for f in alert.findings for e in f.event_ids]
        touched = {owner[e] for e in ids if e in owner}
        attacks = {n for n in touched if incidents[n]["is_attack"]}
        for n in touched:
            best[n] = max(best.get(n, 0), alert.score)
        if alert.level != "Low":
            alert_count.update(attacks)
        if attacks or not first <= str(alert.start.date()) <= last or not other.isdisjoint(ids):
            continue
        if alert.level == "Low":
            low += 1
        else:
            source = incidents[min(touched)]["story"] if touched else "ordinary work"
            wrong[source, alert.level, " + ".join(sorted({f.rule for f in alert.findings}))] += 1
    return {
        "attacks": [(i["story"], best.get(n, 0), alert_count[n]) for n, i in enumerate(incidents) if i["is_attack"]],
        "harmless": [(i["story"], best.get(n, 0)) for n, i in enumerate(incidents) if not i["is_attack"]],
        "wrong": wrong, "low": low,
    }


def fingerprint() -> str:
    """Changes when any detection file changes, so a saved result can be matched to its code."""
    names = ("rules", "alerts", "slow_theft", "weak_signs", "model", "config")
    return hashlib.sha256(b"".join((PROJECT_DIR / "server" / f"{n}.py").read_bytes() for n in names)).hexdigest()


def report(seeds: range, period: str = "tune", save: Path | None = None, fresh: bool = False,
           lifelike: bool = False, packing: bool = False, weekends: bool = False,
           splits: bool = False, visits: bool = False, copying: bool = False,
           syncing: bool = False) -> str:
    days = len(TEST if period == "test" else TUNE)
    code = fingerprint()
    # Two at a time keeps an 8 GB computer usable
    with ProcessPoolExecutor(min(2, os.cpu_count() or 1)) as pool:
        results = list(pool.map(score_company, seeds, [period] * len(seeds), [fresh] * len(seeds), [lifelike] * len(seeds),
                                [packing] * len(seeds), [weekends] * len(seeds),
                                [splits] * len(seeds), [visits] * len(seeds),
                                [copying] * len(seeds), [syncing] * len(seeds)))
    if save:
        plain = [{name: {**m, "wrong": [[*k, n] for k, n in m["wrong"].items()]} for name, m in r.items()} for r in results]
        save.write_text(json.dumps({"period": period, "fresh": fresh, "lifelike": lifelike, "packing": packing, "weekends": weekends, "splits": splits, "visits": visits, "copying": copying, "syncing": syncing, "days": days, "detection_code": code,
                                    "companies": dict(zip(seeds, plain))}, indent=1), encoding="utf-8")
    lines = [f"{len(seeds)} simulated companies, days used for '{period}'. Caught means a Medium or High alert.", "",
             " " * 28 + "".join(f"{name:>20}" for name in results[0])]
    stories = sorted({story for r in results for story, _, _ in r["rules"]["attacks"]})

    def row(label: str, value) -> None:
        lines.append(f"{label:<28}" + "".join(f"{value([r[name] for r in results]):>20}" for name in results[0]))

    def rows_of(marks, story=None):
        return [a for m in marks for a in m["attacks"] if story in (None, a[0])]

    def caught(rows, least=MEDIUM) -> str:
        return f"{sum(score >= least for _, score, _ in rows)} of {len(rows)}"

    def alerts_each(marks) -> str:
        counts = [n for _, score, n in rows_of(marks) if score >= MEDIUM]
        return f"{sum(counts) / len(counts):.1f}" if counts else "-"

    for story in stories:
        row(story, lambda marks: caught(rows_of(marks, story)))
    row("ALL ATTACKS", lambda marks: caught(rows_of(marks)))
    row("  of these, High", lambda marks: str(sum(score >= 60 for _, score, _ in rows_of(marks))))
    row("Alerts per caught attack", alerts_each)
    per_day = len(seeds) * days
    row("False alarms per day", lambda marks: f"{sum(sum(m['wrong'].values()) for m in marks) / per_day:.2f}")
    row("  from ordinary work", lambda marks: f"{sum(n for m in marks for k, n in m['wrong'].items() if k[0] == 'ordinary work') / per_day:.2f}")
    row("Low alerts per day", lambda marks: f"{sum(m['low'] for m in marks) / per_day:.2f}")
    wrong = sum((r["everything"]["wrong"] for r in results), Counter())
    lines += ["", "Most common false alarms with everything on:"]
    lines += [f"{n:>5}  {level:<7}{source:<20} {rules}" for (source, level, rules), n in wrong.most_common(10)]
    return "\n".join(lines)
