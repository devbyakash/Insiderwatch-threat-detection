"""Live mode: ordinary activity in real time, plus attacks at the press of a button."""

import heapq
import threading
from collections import deque
from datetime import date, datetime, timedelta
from itertools import count
from random import Random
from typing import Callable

from . import custom
from .activity import Company
from .config import OFFICE_TZ
from .history import describe
from .sender import Sender, ServerRefused, ServerUnreachable
from .store import Store
from .stories import STORIES, Story

STORY_SECONDS = 30       # A live story is squeezed into this long
HEARTBEAT_SECONDS = 60
SILENT_MINUTES = 10      # How long a computer stays silent. The server notices after 5


class Live:
    def __init__(self, company: Company, sender: Sender, store: Store, since: date,
                 clock: Callable[[], datetime] = lambda: datetime.now(OFFICE_TZ)):
        self.company, self.sender, self.store, self.clock = company, sender, store, clock
        self.lock = threading.Lock()
        self.order = count()
        self.upcoming: list[tuple[datetime, int, dict]] = []
        self.next_day = since          # Also fills in the days since the history ended
        self.logged_in: set[tuple[str, str]] = set()  # (computer, user); two people can share one
        self.silent: dict[str, tuple[datetime, datetime]] = {}  # Computers cut off, from and until
        self.recent: deque[dict] = deque(maxlen=12)
        self.last_heartbeat: datetime | None = None
        self.problem: str | None = "Connecting"

    def _schedule(self, when: datetime, event: dict) -> None:
        heapq.heappush(self.upcoming, (when, next(self.order), event))

    def tick(self) -> None:
        """Send whatever is due by now."""
        now = self.clock()
        while self.next_day <= now.date():
            for event in self.company.normal_day(self.next_day):
                with self.lock:
                    self._schedule(datetime.fromisoformat(event["time"]), event)
            self.next_day += timedelta(days=1)
        with self.lock:
            while self.upcoming and self.upcoming[0][0] <= now:
                due, _, event = heapq.heappop(self.upcoming)
                if self.is_silent(event["computer"], due):  # Kept on the computer until it's connected again
                    self._schedule(self.silent[event["computer"]][1], event)
                    continue
                self.sender.add(event)
                self.recent.appendleft(event)
                who = (event["computer"], event["user"])
                if event["type"] == "logout":
                    self.logged_in.discard(who)
                elif event["type"] not in ("login_failed", "network_usage"):
                    self.logged_in.add(who)
        try:
            self.sender.flush()
            if self.last_heartbeat is None or now - self.last_heartbeat >= timedelta(seconds=HEARTBEAT_SECONDS):
                for computer in self.computers_in_use():
                    if not self.is_silent(computer, now):
                        self.sender.heartbeat(computer)
                self.last_heartbeat = now
            self.problem = None
        except ServerUnreachable:
            self.problem = "The server can't be reached. Events are waiting and will be sent later."
        except ServerRefused as error:
            self.problem = f"The server refused the events. {error}"

    def computers_in_use(self) -> list[str]:
        return sorted({computer for computer, _ in self.logged_in})

    def is_silent(self, computer: str, when: datetime) -> bool:
        since, until = self.silent.get(computer, (when, when))
        return since <= when < until

    def start_story(self, key: str, user: str) -> dict:
        """Begin an attack or a harmless story now. The answer key is written first."""
        story, person = STORIES.get(key), self.company.by_name.get(user)
        if story is None or person is None or not story.live or not story.can_be(person):
            raise ValueError("That person can't do that story")
        now = self.clock()
        events = story.build(self.company, Random(), person, now.date())
        events.sort(key=lambda e: e["time"])
        self._spread(events, now, STORY_SECONDS)
        self.store.add_live_incident(describe(story, user, events, period="live"))
        self._play(events)
        return {"title": story.title, "user": user, "events": len(events), "seconds": STORY_SECONDS}

    @staticmethod
    def _spread(events: list[dict], now: datetime, seconds: float) -> None:
        """Give the events new times, evenly from now on."""
        step = timedelta(seconds=seconds / len(events))
        for n, event in enumerate(events):
            event["time"] = (now + step * n).isoformat(timespec="milliseconds")

    def _play(self, events: list[dict]) -> None:
        with self.lock:
            for event in events:
                self._schedule(datetime.fromisoformat(event["time"]), event)

    def start_custom(self, spec: custom.Custom) -> dict:
        """Play a simulation the user made: in real time, or on past days all at once."""
        person, now = custom.check(spec, self.company), self.clock()
        computer = spec.computer or person.computer
        if self.is_silent(computer, now):
            raise ValueError(f"{computer} is cut off. Wait until it's connected again")
        begins = custom.starts(spec, self.company, person, now)
        events = custom.build(spec, self.company, person, begins, Random())
        if spec.day is None:
            self._spread(events, now, spec.minutes * 60)
        story = Story("custom", spec.title, custom.build, spec.attack)
        self.store.add_live_incident(describe(story, person.name, events, period="live", settings=spec.model_dump(mode="json")))
        if spec.day is None:
            self._play(events)
            if spec.silent:
                end = now + timedelta(minutes=spec.minutes)
                self.last_heartbeat = None   # Report once before the cut, or the server has nothing to miss
                self.silent[computer] = end, end + timedelta(minutes=SILENT_MINUTES)
        else:
            for event in events:   # Not through the schedule, so today's logins stay as they are
                self.sender.add(event)
        return {"title": spec.title, "user": person.name, "events": len(events), "live": spec.day is None,
                "seconds": round(spec.minutes * 60), "days": [str(b.date()) for b in begins]}

    def status(self) -> dict:
        with self.lock:
            recent, in_use = list(self.recent), len(self.computers_in_use())
        return {
            "clock": self.clock().strftime("%a %d %b %Y, %H:%M:%S"), "problem": self.problem,
            "sent": self.sender.saved, "waiting": self.sender.waiting,
            "rejected": len(self.sender.rejected), "in_use": in_use,
            "silent": sorted(c for c in list(self.silent) if self.is_silent(c, self.clock())),
            "recent": [{k: e[k] for k in ("time", "user", "computer", "type", "details")} for e in recent],
        }

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.tick()
            except Exception as error:  # Keep going, but show it on the page
                self.problem = f"Simulator error: {error!r}"
            stop.wait(1)
