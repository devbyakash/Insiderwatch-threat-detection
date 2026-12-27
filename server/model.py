"""Compares each person's whole day with their own past, using an Isolation Forest.

The rules look at one sign at a time. The model looks at all of them together, so it can
notice a day on which several things are only a little unusual.

Every value says how far the day is from that person's own usual day, never from other
people's. That makes everyone's days comparable, so all of them can train one model.
A day is only ever judged by a model trained on earlier weeks.
"""

import hashlib
import math
from array import array
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import groupby
from statistics import median
from typing import Iterable

from .rules import (
    BASELINE_DAYS, MIN_BASELINE_DAYS, ROAMING_COMPUTERS, DaySummary, Finding, file_department, hours_from_usual,
    megabytes, split_days, summarise, usual_hours_of,
)

TREES = 200
MIN_TRAINING_DAYS = 200                # Person-days in total, about two weeks of 20 people
UNUSUAL = 0.975                        # More unusual than this share of all earlier days
REASONS = 3
FEATURES = ("files", "sensitive", "outside", "burst", "sent", "copies", "failed", "hours", "new_computer", "new_usb")


@dataclass
class PersonDay:
    """One person's day, as the model sees it."""

    user: str
    day: date
    values: tuple[float, ...]          # Same order as FEATURES. 0 is usual, higher is more unusual
    words: dict[str, str]              # How to describe each value
    evidence: dict[str, list[tuple]]   # The events behind each value: (time, event ID, computer)


def _above(count: float, usual: float, soft: float) -> float:
    """How many times more than usual, on a scale where doubling adds 1. Less than usual is 0."""
    return max(0.0, math.log2((count + soft) / (usual + soft)))


def person_days(user: str, events: Iterable[dict], department: str | None) -> list[PersonDay]:
    """Describe every day of one person, compared with their previous 30 working days."""
    before, result = Known(), []
    for day, today in split_days(events):
        described, before = describe_day(before, user, day, today, department)
        if described:
            result.append(described)
    return result


@dataclass(frozen=True)
class Known:
    """All that is remembered about earlier days, like Before in rules.py."""

    past: tuple[tuple[dict, DaySummary], ...] = ()
    known_usb: frozenset[str] = frozenset()


def describe_day(before: Known, user: str, day: date, today: list[dict],
                 department: str | None) -> tuple[PersonDay | None, Known]:
    """One day as the model sees it (None while still learning), and what to remember for the next."""
    past, known_usb, described = before.past, before.known_usb, None
    summary = summarise(today)
    of = lambda kind: [e for e in today if e["type"] == kind]
    files, copies, reports, failed = of("file_opened"), of("usb_copy"), of("network_usage"), of("login_failed")
    handled = files + copies
    sensitive = [e for e in files if e["details"]["sensitive"]]
    outside = [e for e in handled if department and file_department(e["details"]["path"]) not in ("", department)]
    hours = Counter(e["time"].hour for e in handled)
    busiest = max(hours, key=lambda h: (hours[h], -h)) if hours else None
    numbers = {"files": len(files), "sensitive": len(sensitive), "outside": len(outside),
               "burst": hours[busiest] if hours else 0, "sent": summary.sent, "copies": len(copies)}

    if len(past) >= MIN_BASELINE_DAYS:
        usual = {k: median(n[k] for n, _ in past) for k in numbers}
        copied = [n["copies"] for n, _ in past if n["copies"]]
        usual["copies"] = median(copied) if copied else 0
        usual_hours = usual_hours_of(s for _, s in past)
        minutes: dict[tuple[int, int], float] = {}   # Many events share a minute

        def distance(e: dict) -> float:
            at = e["time"].hour, e["time"].minute
            if at not in minutes:
                minutes[at] = hours_from_usual(at[0] + at[1] / 60, usual_hours) if usual_hours else 0
            return minutes[at]

        active = [e for e in today if e["type"] not in ("login_failed", "network_usage")]
        furthest = max(active, key=distance, default=None)
        computers = set().union(*(s.computers for _, s in past))
        new_pc = [e for e in today if e["type"] == "login" and e["computer"] not in computers] \
            if len(computers) < ROAMING_COMPUTERS else []
        new_usb = [e for e in today if e["type"] == "usb_connected" and e["details"]["device_id"] not in known_usb]
        values = {
            "files": _above(numbers["files"], usual["files"], 5),
            "sensitive": _above(numbers["sensitive"], usual["sensitive"], 3),
            "outside": _above(numbers["outside"], usual["outside"], 2),
            "burst": _above(numbers["burst"], usual["burst"], 3),
            "sent": _above(numbers["sent"] / 1e6, usual["sent"] / 1e6, 20),
            "copies": _above(numbers["copies"], usual["copies"], 3),
            "failed": math.log2(1 + len(failed)),
            "hours": distance(furthest) if furthest else 0.0,
            "new_computer": float(len({e["computer"] for e in new_pc})),
            "new_usb": float(len({e["details"]["device_id"] for e in new_usb})),
        }
        words = {
            "files": f"{numbers['files']} files opened (usual {usual['files']:.0f})",
            "sensitive": f"{numbers['sensitive']} sensitive files (usual {usual['sensitive']:.0f})",
            "outside": f"{numbers['outside']} files from other departments (usual {usual['outside']:.0f})",
            "burst": f"{numbers['burst']} files within one hour (usual busiest hour {usual['burst']:.0f})",
            "sent": f"{megabytes(numbers['sent'])} sent (usual {megabytes(usual['sent'])})",
            "copies": f"{numbers['copies']} files copied to USB "
                      + (f"(usual {usual['copies']:.0f} when copying)" if copied else "(never before)"),
            "failed": f"{len(failed)} wrong passwords",
            "hours": f"activity outside usual hours ({furthest['time']:%H:%M})" if furthest else "",
            "new_computer": "a computer they haven't used before",
            "new_usb": "a new USB device",
        }
        evidence = {
            "files": files, "sensitive": sensitive, "outside": outside, "sent": reports, "copies": copies,
            "burst": [e for e in handled if e["time"].hour == busiest],
            "failed": failed, "hours": [e for e in active if distance(e) > 0], "new_computer": new_pc, "new_usb": new_usb,
        }
        seen = {id(e): (e["time"], e["event_id"], e["computer"]) for e in today}   # Shared, to save memory
        described = PersonDay(user, day, tuple(round(values[f], 4) for f in FEATURES), words, {
            name: [seen[id(e)] for e in found] for name, found in evidence.items()})

    plugged = {e["details"]["device_id"] for e in of("usb_connected")}
    if summary.hours:
        past = (*past, (numbers, summary))[-BASELINE_DAYS:]
    return described, Known(past, known_usb if plugged <= known_usb else known_usb | plugged)


class Week:
    """One forest, with everything already worked out from it.

    It's trained when a day needs it, and always gives the same answers for the same earlier days.
    """

    def __init__(self, mark: str):
        self.mark = mark
        self.earlier: list[PersonDay] = []
        self.shares: dict[tuple, float] = {}
        self.pushes: dict[tuple, list[float]] = {}
        self.forget()

    def forget(self) -> None:
        """Free the memory. The answers so far are kept, and the forest can be trained again."""
        self.earlier, self.forest, self.explainer = [], None, None
        self.known = array("d")

    def train(self) -> None:
        if self.forest is None:
            from sklearn.ensemble import IsolationForest  # Slow to load, so only when needed
            rows = [d.values for d in self.earlier]
            self.forest = IsolationForest(n_estimators=TREES, random_state=0).fit(rows)
            self.known = array("d", sorted(-self.forest.score_samples(rows)))

    def share(self, rows: list[tuple]) -> list[float]:
        """For each day: the share of earlier days that were less unusual, from 0 to 1."""
        new = list(dict.fromkeys(r for r in rows if r not in self.shares))
        if new:
            self.train()
            for row, value in zip(new, -self.forest.score_samples(new)):
                self.shares[row] = bisect_left(self.known, value) / len(self.known)
        return [self.shares[r] for r in rows]

    def push(self, rows: list[tuple]) -> list[list[float]]:
        """SHAP says how much each value pushed the day towards unusual."""
        new = list(dict.fromkeys(r for r in rows if r not in self.pushes))
        if new:
            import numpy
            import shap
            self.train()
            self.explainer = self.explainer or shap.TreeExplainer(self.forest)
            for row, values in zip(new, -self.explainer.shap_values(numpy.array(new))):
                self.pushes[row] = values.tolist()
        return [self.pushes[r] for r in rows]


class Model:
    """Trains one forest per week, on earlier weeks only, and keeps its answers while its data stays the same."""

    def __init__(self):
        self._weeks: dict[date, Week] = {}

    def _week(self, start: date, mark: str) -> Week:
        if start not in self._weeks or self._weeks[start].mark != mark:
            self._weeks[start] = Week(mark)
        return self._weeks[start]

    def find(self, days: Iterable[PersonDay]) -> dict[str, list[Finding]]:
        """The unusual days of each person, with the reasons that mattered most."""
        ordered = sorted(days, key=lambda d: (d.day, d.user))
        found: dict[str, list[Finding]] = {}
        week, count, content = None, 0, hashlib.sha256()   # Of all days before the week
        for start, group in groupby(ordered, key=lambda d: d.day - timedelta(days=d.day.weekday())):
            group = list(group)
            before, mark = count, content.hexdigest()
            count += len(group)
            content.update(repr([d.values for d in group]).encode())
            if before < MIN_TRAINING_DAYS:
                continue
            if week:                   # Only the newest forest is likely to be needed again
                week.forget()
            week = self._week(start, mark)
            week.earlier = ordered[:before]
            unusual = [(d, s) for d, s in zip(group, week.share([d.values for d in group])) if s >= UNUSUAL]
            for (d, share), push in zip(unusual, week.push([d.values for d, _ in unusual])):
                finding = _explain(d, share, push)
                if finding:
                    found.setdefault(d.user, []).append(finding)
        return found


def _explain(d: PersonDay, share: float, push: list[float]) -> Finding | None:
    ranked = sorted(zip(FEATURES, d.values, push), key=lambda x: -x[2])
    top = [name for name, value, p in ranked if value > 0 and p > 0][:REASONS]
    if not top:
        return None
    events = sorted({e for name in top for e in d.evidence[name]})
    words = [d.words[name] for name in top]
    listed = words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
    # The day became unusual when the last of its main signs appeared, not with its first normal file
    since = max(d.evidence[name][0][0] for name in top)
    return Finding("unusual_day", f"unusual_day:{d.day}", since, events[-1][0],
                   f"More unusual than {min(share, 0.999):.1%} of earlier days. Mainly: {listed}.", events[-1][2],
                   {"share": round(share, 4), "signs": top}, [event_id for _, event_id, _ in events])
