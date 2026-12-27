"""Keeps what was worked out about one person, day by day, so only changed days are checked again.

A day is only ever compared with earlier days. So when new events arrive, everything before the
earliest one stays as it is, and checking continues from there. The result is always the same as
checking the whole history again.
"""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from .model import Known, PersonDay, describe_day
from .rules import Before, Finding, check_day, in_order, split_days
from .slow_theft import Moved, moved_on, slow_theft_in


@dataclass(frozen=True, slots=True)
class CheckedDay:
    day: date
    before: Before                     # What the rules and the model knew when this day started
    known: Known
    findings: list[Finding]
    described: PersonDay | None
    moved: Moved | None


class Person:
    def __init__(self, user: str, department: str | None):
        self.user, self.department = user, department
        self._days: list[CheckedDay] = []
        self._before, self._known = Before(), Known()

    def check(self, events: Iterable[dict], since: date | None = None) -> None:
        """Check again from a day onward. Give it all events from that day, or all there are.

        If something goes wrong, nothing changes.
        """
        kept = bisect_left(self._days, since, key=lambda d: d.day) if since else 0
        if kept == len(self._days):
            before, known = self._before, self._known
        else:
            before, known = self._days[kept].before, self._days[kept].known
        again = []
        for day, today in split_days(events):
            findings, next_before = check_day(before, day, today, self.department)
            described, next_known = describe_day(known, self.user, day, today, self.department)
            again.append(CheckedDay(day, before, known, findings, described, moved_on(day, today)))
            before, known = next_before, next_known
        self._days[kept:] = again
        self._before, self._known = before, known

    def findings(self) -> list[Finding]:
        found = in_order(f for d in self._days for f in d.findings)
        return found + slow_theft_in([d.moved for d in self._days if d.moved], found)

    def days(self) -> list[PersonDay]:
        return [d.described for d in self._days if d.described]
