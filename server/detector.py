"""Runs the rules in the background while the server receives events."""

import logging
import threading
from datetime import date, datetime, time, timedelta, timezone

from .config import OFFICE_TZ
from .database import Database
from .model import Model
from .person import Person
from .rules import RULES, Finding
from .weak_signs import find_weak_signs

log = logging.getLogger("uvicorn.error")

CHECK_SECONDS = 1
SILENT = timedelta(minutes=5)
QUIET = timedelta(seconds=90)      # Computers report every minute, so this is a missed report
MANY_EVENTS = 1000             # While this many arrive per check, the model waits for the rest
CHECKED_AT_ONCE = set(RULES) - {"computer_silent", "unusual_day", "weak_signs"}
EVERYONE = "All computers"         # Used when most computers stop at the same moment


class Detector:
    def __init__(self, database: Database):
        self.database = database
        self.busy = False
        self.last_row = 0          # Starting from 0 checks everyone again, so new rules apply to old events
        self.to_check: set[str] = set()
        self.changed: dict[str, date] = {}       # The earliest day with new events
        self.people: dict[str, Person] = {}
        self.departments: dict[str, str] = {}
        self.model: Model | None = Model()
        self.at_once: dict[str, list[Finding]] = {}
        self.unusual: dict[str, list[Finding]] = {}
        self.weak: dict[str, list[Finding]] = {}
        self.model_waits = False
        self.started = datetime.now(timezone.utc)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.started = datetime.now(timezone.utc)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="detector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=30)

    def _run(self) -> None:
        while not self._stop.is_set():
            for check in (self.check_new_events, self.check_unusual_days, self.check_silent_computers):
                try:
                    check()
                except Exception:  # One check's problem must not stop the others
                    log.exception("Detection failed and will be tried again")
            self._stop.wait(CHECK_SECONDS)

    def check_new_events(self) -> None:
        """Check everyone who has new events or a new department. Events may arrive late or out of order.

        Only the days from the earliest new event onward are checked again.
        """
        before = self.last_row
        self.last_row, users = self.database.users_with_new_events(self.last_row)
        departments = self.database.departments()
        for user, first in users.items():
            day = datetime.fromisoformat(first).astimezone(OFFICE_TZ).date()
            self.changed[user] = min(day, self.changed.get(user, day))
        self.to_check |= set(users) | {u for u, d in departments.items() if self.departments.get(u) != d}
        self.departments = departments
        for user in sorted(self.to_check):
            if self._stop.is_set():
                return
            try:
                person, day = self.people.get(user), self.changed.get(user)
                if person and day and person.department == departments.get(user):
                    person.check(self.database.events_of(user, datetime.combine(day, time(), OFFICE_TZ)), day)
                else:
                    person = Person(user, departments.get(user))
                    person.check(self.database.events_of(user))
                findings = person.findings()
                self.database.save_findings(user, findings, replace=CHECKED_AT_ONCE)
                self.people[user], self.at_once[user] = person, findings
                self.model_waits = True
                self.to_check.discard(user)
                self.changed.pop(user, None)
            except Exception:  # One person's problem must not stop the others
                log.exception("Checking %s failed and will be tried again", user)
        self.busy = self.last_row - before >= MANY_EVENTS

    def check_unusual_days(self) -> None:
        """Let the model look at everyone's days, then join small signs. Slower than the rules, so it runs after them."""
        if not self.model_waits or self.busy:
            return
        if self.model:
            try:
                found = self.model.find(d for person in self.people.values() for d in person.days())
                for user in self.people:
                    if user not in self.unusual or self.unusual[user] != found.get(user, []):
                        self.database.save_findings(user, found.get(user, []), replace={"unusual_day"})
                        self.unusual[user] = found.get(user, [])
            except ImportError:
                log.warning("The model's libraries aren't installed, so only the rules are used")
                self.model = None
            except Exception:  # Keep the unusual days found earlier, and try again when new events arrive
                log.exception("The model failed, so only the rules are used for now")
        self.check_weak_signs()
        self.model_waits = False

    def check_weak_signs(self) -> None:
        """Join small signs. Comes last, because an unusual day can lift an alert out of Low."""
        for user, findings in self.at_once.items():
            weak = find_weak_signs(findings + self.unusual.get(user, []))
            if user not in self.weak or self.weak[user] != weak:
                self.database.save_findings(user, weak, replace={"weak_signs"})
                self.weak[user] = weak

    def check_silent_computers(self, now: datetime | None = None) -> None:
        """Find computers that stopped reporting while someone was logged in."""
        now = now or datetime.now(timezone.utc)
        quiet_for = {c["name"]: now - max(datetime.fromisoformat(c["last_seen"]), self.started)
                     for c in self.database.computers_with_heartbeat()}
        if not any(gap >= SILENT for gap in quiet_for.values()):
            return
        last_seen = {c["name"]: c["last_seen"] for c in self.database.computers_with_heartbeat()}
        people = {name: found for name in quiet_for if (found := self.database.logged_in(name))}
        quiet = [name for name in people if quiet_for[name] >= QUIET]
        silent = [name for name in people if quiet_for[name] >= SILENT]
        if not silent:
            return

        def finding(name: str, key: str, when: str, reason: str) -> Finding:
            moment = datetime.fromisoformat(when).astimezone(OFFICE_TZ)
            return Finding("computer_silent", key, moment, moment, reason, name, {"last_seen": last_seen.get(name)})

        if len(quiet) >= 3 and len(quiet) > len(people) / 2:
            # Nobody switches off most of the office. It's the network, or the server itself.
            when = max(max(found.values()) for found in (people[name] for name in quiet))
            key = f"computer_silent:all:{max(last_seen[name] for name in quiet)}"
            self.database.save_findings(EVERYONE, [finding(
                EVERYONE, key, when, f"{len(quiet)} computers stopped reporting together. "
                "This is probably a network problem, not a person.")], replace=set())
            return
        for name in silent:
            for user, when in people[name].items():
                self.database.save_findings(user, [finding(
                    name, f"computer_silent:{name}:{last_seen[name]}", when,
                    f"{name} stopped reporting while {user} was logged in.")], replace=set())
