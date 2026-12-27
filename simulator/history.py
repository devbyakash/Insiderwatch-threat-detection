"""Builds the 90 days of history and its answer key."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from random import Random

from .activity import Company, at
from .config import HISTORY_DAYS, LEARN, TEST, TUNE
from .stories import (FRESH, LIFELIKE_FRESH, LIFELIKE_PRACTICE, PACKING_FRESH, PACKING_PRACTICE, PRACTICE,
                      SHIFT_FRESH, SHIFT_PRACTICE, SPLIT_FRESH, SPLIT_PRACTICE, STORIES, UNMARKED_FRESH, UNMARKED_PRACTICE, VISIT_FRESH, VISIT_PRACTICE,
                      WEEKEND_FRESH, WEEKEND_PRACTICE, Story)

KNOWN = [s for s in STORIES.values() if s.attack and not s.held_back]
HELD_BACK = [s for s in STORIES.values() if s.held_back]
HARMLESS = [s for s in STORIES.values() if not s.attack]
SLOW_THEFT_DAYS = {"tune": 18, "test": 21}
LONGEST = {"deadline": 5, "helping_other_team": 7, "twice_weekly_theft": 28, "slow_upload": 18, "careful_insider": 19, "split_copy": 10,
           "copy_in_parts": 9, "upload_in_parts": 8, "upload_with_gaps": 16, "weekend_twice": 8}
PRACTICE_START = {"twice_weekly_theft": 34}   # A month doesn't fit in the tuning days, so it starts earlier


@dataclass
class History:
    events: list[dict]
    incidents: list[dict]
    first_day: date
    last_day: date
    seed: int
    periods: dict = field(default_factory=dict)

    def answer_key(self) -> dict:
        return {
            "warning": "Only for scoring. The server and the detection must never read this file.",
            "seed": self.seed,
            "periods": self.periods,
            "incidents": self.incidents,
        }


def describe(story: Story, person: str, events: list[dict], **extra) -> dict:
    """One answer key entry."""
    times = sorted(e["time"] for e in events)
    return {
        "story": story.key, "title": story.title, "is_attack": story.attack,
        "difficulty": story.difficulty, "held_back": story.held_back, "user": person,
        "start": times[0], "end": times[-1],
        **extra, "event_ids": [e["event_id"] for e in events],
    }


def build_history(seed: int, last_day: date, practice: bool = False, fresh: bool = False,
                  lifelike: bool = False, packing: bool = False, weekends: bool = False,
                  splits: bool = False, visits: bool = False, copying: bool = False,
                  syncing: bool = False) -> History:
    """The same seed and last day always give exactly the same history.

    practice adds the practice attacks and fresh the newest held-back ones, for scoring only.
    lifelike adds more unusual but honest work, and attacks that need it to be a fair test.
    packing adds honest packed files and packed thefts, weekends honest and
    other weekend uploads, splits honest and other uploads over several days,
    visits short honest and other weekend visits,
    copying honest and other copies of many ordinary files,
    syncing honest and other weekend days with much sent. Everything else stays the same.
    """
    company = Company(seed, lifelike, packing, weekends, splits, visits, copying, syncing)
    first_day = last_day - timedelta(days=HISTORY_DAYS - 1)
    rng = Random(f"{seed}|stories")
    events = [e for n in range(HISTORY_DAYS) for e in company.normal_day(first_day + timedelta(days=n))]
    incidents: list[dict] = []
    busy: dict[str, set[int]] = {p.name: set() for p in company.people}

    def place(story: Story, period: str, window: range) -> None:
        """Give the story to a suitable person on free working days."""
        length = SLOW_THEFT_DAYS[period] if story.key == "slow_theft" else LONGEST.get(story.key, 1)
        # Stop a day early, because some stories run past midnight
        starts = range(window.start, window.stop - length)
        fits = (lambda p, day: day.weekday() >= 5 and not company.at_work(p, day) and not p.night_shift) if story.weekend \
            else company.works_on
        options = [
            (p, n) for p in company.people if story.can_be(p) for n in starts
            if fits(p, first_day + timedelta(days=n)) and not busy[p.name] & set(range(n, n + length))
        ]
        if not options and (practice or fresh):
            return
        person, n = rng.choice(options)
        busy[person.name] |= set(range(n - 1, n + length + 1))
        extra = {"days": length} if story.key == "slow_theft" else {}
        added = story.build(company, rng, person, first_day + timedelta(days=n), **extra)
        events.extend(added)
        incidents.append(describe(story, person.name, added, period=period))

    for story in KNOWN:
        place(story, "tune", TUNE)
    for story in KNOWN + HELD_BACK + HELD_BACK:
        place(story, "test", TEST)
    for story in HARMLESS:
        for period, window in (("learn", LEARN), ("tune", TUNE), ("test", TEST)):
            place(story, period, window)
    if practice:
        rng = Random(f"{seed}|practice")
        for story in PRACTICE:
            place(story, "tune", range(PRACTICE_START.get(story.key, TUNE.start), TUNE.stop))
        # After the final test, the quiet insider was no longer a surprise, so it became practice too
        rng = Random(f"{seed}|practice 2")
        for _ in range(2):
            place(STORIES["quiet_insider"], "tune", TUNE)
    if fresh:
        rng = Random(f"{seed}|fresh")
        for story in FRESH + FRESH:
            place(story, "test", TEST)
    if lifelike and practice:
        rng = Random(f"{seed}|lifelike practice")
        for story in LIFELIKE_PRACTICE + LIFELIKE_PRACTICE:
            place(story, "tune", TUNE)
    if lifelike and fresh:
        rng = Random(f"{seed}|lifelike fresh")
        for story in LIFELIKE_FRESH + LIFELIKE_FRESH:
            place(story, "test", TEST)
    if packing and practice:
        rng = Random(f"{seed}|packing practice")
        for _ in range(2):
            place(PACKING_PRACTICE, "tune", TUNE)
    if packing and fresh:
        rng = Random(f"{seed}|packing fresh")
        for _ in range(2):
            place(PACKING_FRESH, "test", TEST)
    if weekends and practice:
        rng = Random(f"{seed}|weekend practice")
        for _ in range(4):
            place(WEEKEND_PRACTICE, "tune", TUNE)
    if weekends and fresh:
        rng = Random(f"{seed}|weekend fresh")
        for _ in range(2):
            place(WEEKEND_FRESH, "test", TEST)
    if splits and practice:
        rng = Random(f"{seed}|split practice")
        for _ in range(4):
            place(SPLIT_PRACTICE, "tune", TUNE)
    if splits and fresh:
        rng = Random(f"{seed}|split fresh")
        for _ in range(2):
            place(SPLIT_FRESH, "test", TEST)
    if visits and practice:
        rng = Random(f"{seed}|visit practice")
        for _ in range(4):
            place(VISIT_PRACTICE, "tune", TUNE)
    if visits and fresh:
        rng = Random(f"{seed}|visit fresh")
        for _ in range(2):
            place(VISIT_FRESH, "test", TEST)
    if copying and practice:
        rng = Random(f"{seed}|copying practice")
        for _ in range(4):
            place(UNMARKED_PRACTICE, "tune", TUNE)
    if copying and fresh:
        rng = Random(f"{seed}|copying fresh")
        for _ in range(2):
            place(UNMARKED_FRESH, "test", TEST)
    if syncing and practice:
        rng = Random(f"{seed}|syncing practice")
        for _ in range(4):
            place(SHIFT_PRACTICE, "tune", TUNE)
    if syncing and fresh:
        rng = Random(f"{seed}|syncing fresh")
        for _ in range(2):
            place(SHIFT_FRESH, "test", TEST)

    midnight = at(last_day, 24)  # Live mode continues from here
    events = [e for e in events if datetime.fromisoformat(e["time"]) < midnight]
    events.sort(key=lambda e: (e["time"], e["event_id"]))
    incidents.sort(key=lambda i: i["start"])
    periods = {
        name: [str(first_day + timedelta(days=w.start)), str(first_day + timedelta(days=w.stop - 1))]
        for name, w in (("learn", LEARN), ("tune", TUNE), ("test", TEST))
    }
    return History(events, incidents, first_day, last_day, seed, periods)
