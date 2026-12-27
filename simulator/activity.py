"""Turns a person's habits into the events of one working day."""

import math
import uuid
from datetime import date, datetime, time, timedelta
from random import Random

from .config import OFFICE_TZ
from .people import FOLDERS, Person, Usb, hire_everyone, new_usb, works_on

MB = 1_000_000
# How often most of an upload leaves the company. Now and then someone sends holiday photos,
# customers may ask for their own site, and a careful thief uses an approved company service
GOES_OUTSIDE = {"usual": 0.01, "customer": 0.3, "private": 0.8}
EXTENSIONS = ("xlsx", "docx", "pdf", "txt", "zip")


def at(day: date, hour: float) -> datetime:
    """Office time on a day. Hours past 24 fall on the next day."""
    return datetime.combine(day, time(), OFFICE_TZ) + timedelta(hours=hour)


def around(rng: Random, usual: float, spread: float) -> float:
    """A random amount near the usual one, with an occasional much bigger one."""
    return rng.lognormvariate(math.log(usual), spread)


class Recorder:
    """Collects events. Everything passes through here, so attacks look like other events."""

    def __init__(self, rng: Random, person: Person, computer: str | None = None):
        self.rng, self.person = rng, person
        self.computer = computer or person.computer
        self.events: list[dict] = []

    def add(self, when: datetime, type_: str, **details) -> None:
        self.events.append({
            "event_id": str(uuid.UUID(int=self.rng.getrandbits(128), version=4)),
            "computer": self.computer,
            "user": self.person.name,
            "time": when.isoformat(timespec="milliseconds"),
            "type": type_,
            "details": details,
        })

    def moment(self, start: datetime, end: datetime) -> datetime:
        return start + (end - start) * self.rng.random()

    def path(self, department: str, sensitive: bool) -> str:
        folder = self.rng.choice(FOLDERS[department][sensitive])
        return f"S:/{department}/{folder}/{folder}_{self.rng.randint(1, 400):03}.{self.rng.choice(EXTENSIONS)}"

    def open_files(self, start: datetime, end: datetime, count: int,
                   department: str | None = None, sensitive: float | None = None) -> None:
        share = self.person.sensitive if sensitive is None else sensitive
        for _ in range(count):
            secret = self.rng.random() < share
            self.add(self.moment(start, end), "file_opened",
                     path=self.path(department or self.person.department, secret), sensitive=secret)

    def use_usb(self, start: datetime, end: datetime, usb: Usb, copies: int,
                sensitive: float | None = None) -> None:
        share = self.person.sensitive if sensitive is None else sensitive
        self.add(start, "usb_connected", device_id=usb.device_id, device_name=usb.name)
        for _ in range(copies):
            moment = self.moment(start + (end - start) * 0.05, end)
            secret = self.rng.random() < share
            self.add(moment, "usb_copy", device_id=usb.device_id, path=self.path(self.person.department, secret),
                     size_bytes=int(around(self.rng, 3 * MB, 1.2)), sensitive=secret)

    def wrong_passwords(self, before: datetime, count: int) -> None:
        for n in range(count, 0, -1):
            self.add(before - timedelta(seconds=n * self.rng.uniform(8, 25)), "login_failed")

    def send_data(self, start: datetime, end: datetime, megabytes: float, to: str = "usual", since: date | None = None) -> None:
        """The computer reports what it sent about once an hour, and how much of it left the company.

        since keeps the same route for a story that takes several days.
        """
        # Its own random numbers, so that everything else in a history stays the same
        rng = Random(f"{self.person.name}|{self.person.upload_mb}|{since or start.isoformat()}|{to}")
        if rng.random() < GOES_OUTSIDE[to]:
            outside = rng.uniform(0.5, 0.9) if to == "usual" else rng.uniform(0.8, 1)
        else:
            outside = min(around(rng, self.person.outside_share, 0.6), 0.5)
        reports = max(1, round((end - start) / timedelta(hours=1)))
        shares = [self.rng.random() + 0.2 for _ in range(reports)]
        for n, share in enumerate(shares, 1):
            sent = int(megabytes * MB * share / sum(shares))
            self.add(start + (end - start) * n / reports, "network_usage", bytes_sent=sent,
                     outside_bytes=int(sent * min(around(rng, outside, 0.2), 1)))


def normal_day(seed: int, people: list[Person], person: Person, day: date) -> list[dict]:
    """Everything one person does in an ordinary (sometimes messy) working day."""
    rng = Random(f"{seed}|day|{person.name}|{day}")
    r = Recorder(rng, person)

    start = at(day, rng.gauss(person.start_hour, person.start_spread))
    hours = min(max(rng.gauss(person.work_hours, 0.6), 6.5), 11)
    if rng.random() < person.late_chance:
        hours += rng.uniform(1.5, 4)
    end = start + timedelta(hours=hours)
    lunch = start + timedelta(hours=rng.uniform(3, 4))
    back = lunch + timedelta(minutes=rng.uniform(25, 70))

    chance = rng.random()  # Mistyped or forgotten passwords
    r.wrong_passwords(start, rng.randint(3, 7) if chance < 0.012 else rng.randint(1, 2) if chance < 0.07 else 0)
    r.add(start, "login")
    r.add(lunch, "logout")
    r.add(back, "login")
    r.add(end, "logout")

    for program in rng.sample(person.role.programs, rng.randint(3, 5)):
        r.add(r.moment(start, lunch), "program_started", program=program)

    files = max(1, round(around(rng, person.files, 0.4)))
    morning = round(files * rng.uniform(0.3, 0.6))
    r.open_files(start, lunch, morning)
    r.open_files(back, end, files - morning)
    if rng.random() < 0.10:  # Now and then, someone needs another team's document
        other = rng.choice([d for d in FOLDERS if d != person.department])
        r.open_files(back, end, rng.randint(1, 3), other, sensitive=0.1)

    upload, to = around(rng, person.upload_mb, 0.5), "usual"
    if rng.random() < 0.012:  # A release, a video or a big presentation
        upload, to = upload + rng.uniform(400, 1800), "customer"
    r.send_data(start, end, upload, to)

    if person.usb and rng.random() < person.usb_chance:
        plug_in = r.moment(back, end - timedelta(hours=1))
        r.use_usb(plug_in, plug_in + timedelta(minutes=rng.uniform(5, 40)), person.usb, max(1, round(around(rng, 4, 0.7))))
    if rng.random() < 0.004:
        plug_in = r.moment(back, end - timedelta(hours=1))
        r.use_usb(plug_in, plug_in + timedelta(minutes=15), new_usb(rng), rng.randint(1, 5))

    # IT staff fix other people's computers; others sometimes borrow one
    if rng.random() < (0.35 if person.department == "IT" else 0.012):
        others = [p for p in people if p is not person and
                  (person.department == "IT" or p.department == person.department)]
        visit = Recorder(rng, person, rng.choice(others).computer)
        begin = visit.moment(back, end - timedelta(hours=1))
        finish = begin + timedelta(minutes=rng.uniform(5, 45))
        visit.add(begin, "login")
        visit.open_files(begin, finish, rng.randint(0, 5))
        visit.add(finish, "logout")
        r.events += visit.events
    return sorted(r.events, key=lambda e: e["time"])


class Company:
    """All employees, and what they do on any day."""

    def __init__(self, seed: int, lifelike: bool = False, packing: bool = False, weekends: bool = False,
                 splits: bool = False, visits: bool = False, copying: bool = False,
                 syncing: bool = False):
        """lifelike adds more of the unusual things that honest people do, packing honest packed files,
        weekends honest big uploads on weekends, splits honest uploads that take several days, visits short honest weekend
        visits, copying honest copies of many files at once, and syncing honest weekend days with much sent to the
        company's own services."""
        self.seed, self.lifelike, self.packing, self.weekends, self.splits = seed, lifelike, packing, weekends, splits
        self.visits, self.copying, self.syncing = visits, copying, syncing
        self.people = hire_everyone(seed)
        self.by_name = {p.name: p for p in self.people}
        self.open_days: set[date] = set()  # Weekends or holidays to treat as working days

    def works_on(self, person: Person, day: date) -> bool:
        return works_on(self.seed, person, day, day in self.open_days)

    def at_work(self, person: Person, day: date) -> bool:
        """Also counts the extra weekend work of a lifelike company."""
        if self.lifelike and day.weekday() >= 5:
            from .lifelike import weekend_day
            if weekend_day(self.seed, person, day):
                return True
        return self.works_on(person, day)

    def normal_day(self, day: date) -> list[dict]:
        events = [e for p in self.people if self.works_on(p, day)
                  for e in normal_day(self.seed, self.people, p, day)]
        if self.lifelike:
            from .lifelike import extras, weekend_day
            for p in self.people:
                if self.works_on(p, day):
                    events += extras(self.seed, p, day)
                elif day.weekday() >= 5:
                    events += weekend_day(self.seed, p, day)
        if self.packing:
            from .lifelike import honest_packing
            events += [e for p in self.people if self.works_on(p, day) for e in honest_packing(self.seed, p, day)]
        if self.weekends and day.weekday() >= 5:
            from .lifelike import honest_weekend_upload
            events += [e for p in self.people if self.at_work(p, day) for e in honest_weekend_upload(self.seed, p, day)]
        if self.splits and day.weekday() < 5:
            from .lifelike import honest_split_upload
            events += [e for p in self.people if self.works_on(p, day) for e in honest_split_upload(self.seed, p, day)]
        if self.copying:
            from .lifelike import honest_big_copy
            events += [e for p in self.people if self.works_on(p, day) for e in honest_big_copy(self.seed, p, day)]
        if self.syncing and day.weekday() >= 5:
            from .lifelike import honest_weekend_sync
            events += [e for p in self.people if self.at_work(p, day) for e in honest_weekend_sync(self.seed, p, day)]
        if self.visits and day.weekday() >= 5:
            from .lifelike import honest_visit
            events += [e for p in self.people if not self.at_work(p, day) for e in honest_visit(self.seed, p, day)]
        return sorted(events, key=lambda e: e["time"])
