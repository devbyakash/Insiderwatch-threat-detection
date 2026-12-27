"""Attacks, and harmless situations that look a bit like attacks.

Each function returns the extra events that the story adds to someone's normal days.
To add your own, write a function and list it in STORIES.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from random import Random
from typing import Callable

from .activity import Company, Recorder, around, at
from .people import FOLDERS, Person, new_usb

# --- Attacks ---


def usb_theft_at_night(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Logs in late, opens sensitive files and copies them to a new USB drive."""
    r = Recorder(rng, person)
    start = at(day, rng.choice([rng.uniform(20.5, 23.5), rng.uniform(24.2, 27)]))
    end = start + timedelta(minutes=rng.uniform(20, 70))
    files = rng.randint(15, 120)
    r.add(start, "login")
    r.open_files(start, start + (end - start) * 0.6, files, sensitive=0.8)
    r.use_usb(start + (end - start) * 0.4, end, new_usb(rng), round(files * rng.uniform(0.4, 0.9)), sensitive=0.8)
    r.add(end, "logout")
    return r.events


def stolen_account(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Someone guesses this person's password and uses it from another computer."""
    other = rng.choice([p for p in company.people if p.department != person.department])
    r = Recorder(rng, person, other.computer)
    start = at(day, rng.uniform(12, 21))
    end = start + timedelta(minutes=rng.uniform(15, 60))
    r.wrong_passwords(start, rng.randint(3, 12))
    r.add(start, "login")
    r.open_files(start, end, rng.randint(8, 40), sensitive=0.6)
    r.add(end, "logout")
    return r.events


def snooping_other_department(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Reads another department's sensitive files during a normal working day."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6))
    target = rng.choice([d for d in FOLDERS if d != person.department])
    r.open_files(start, start + timedelta(minutes=rng.uniform(20, 90)), rng.randint(6, 30), target, sensitive=0.7)
    return r.events


def slow_theft(company: Company, rng: Random, person: Person, day: date, days: int = 18) -> list[dict]:
    """Copies a few extra files to their usual USB drive every working day for weeks."""
    r = Recorder(rng, person)
    for n in range(days):
        today = day + timedelta(days=n)
        if today.weekday() < 5 and company.works_on(person, today):
            start = at(today, person.start_hour + rng.uniform(4.8, 6.5))
            r.use_usb(start, start + timedelta(minutes=rng.uniform(5, 20)), person.usb, rng.randint(2, 6), sensitive=0.7)
    return r.events


def upload_before_leaving(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Packs up work files and uploads them to a private account in office hours."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6))
    end = start + timedelta(minutes=rng.uniform(40, 120))
    r.open_files(start, end, rng.randint(10, 40), sensitive=0.6)
    r.add(r.moment(start, end), "program_started", program="7z.exe")
    r.send_data(start, end, rng.uniform(300, 2500), "private")
    return r.events


def quiet_insider(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Takes many sensitive files at once, but in office hours and on their usual USB drive."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.8, 6.5))
    r.use_usb(start, start + timedelta(minutes=rng.uniform(10, 45)), person.usb, rng.randint(12, 45), sensitive=0.9)
    return r.events


# --- Practice attacks: only for tuning and scoring, so existing histories stay the same ---


def twice_weekly_theft(company: Company, rng: Random, person: Person, day: date, days: int = 28) -> list[dict]:
    """Copies a few extra files to their usual USB drive on two days a week, for a month."""
    r = Recorder(rng, person)
    weekdays = rng.sample(range(5), 2)
    for n in range(days):
        today = day + timedelta(days=n)
        if today.weekday() in weekdays and company.works_on(person, today):
            start = at(today, person.start_hour + rng.uniform(4.8, 6.5))
            r.use_usb(start, start + timedelta(minutes=rng.uniform(5, 20)), person.usb, rng.randint(2, 6), sensitive=0.7)
    return r.events


def slow_upload(company: Company, rng: Random, person: Person, day: date, days: int = 18) -> list[dict]:
    """Uploads a little extra on every working day for weeks."""
    r = Recorder(rng, person)
    for n in range(days):
        today = day + timedelta(days=n)
        if today.weekday() < 5 and company.works_on(person, today):
            start = at(today, person.start_hour + rng.uniform(4.5, 6))
            r.send_data(start, start + timedelta(hours=1), rng.uniform(60, 150), "private", since=day)
    return r.events


def single_upload(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Uploads files collected earlier, in office hours. The amount is the only sign."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6))
    r.send_data(start, start + timedelta(hours=1), rng.uniform(200, 1500), "private")
    return r.events


def careful_insider(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Prepares a theft in small steps on different days, so that no day has more than one odd thing."""
    r = Recorder(rng, person)
    others = [p for p in company.people if p is not person and p.department == person.department]
    steps = rng.sample(["late", "computer", "drive", "passwords", "upload"], rng.randint(2, 4))
    n = 0
    for step in steps:
        while not company.works_on(person, day + timedelta(days=n)) or (day + timedelta(days=n)).weekday() >= 5:
            n += 1
        today = day + timedelta(days=n)
        start = at(today, person.start_hour + rng.uniform(4.5, 6))
        if step == "late":            # Comes back in the evening to look around
            start = at(today, person.start_hour + rng.uniform(12.5, 14))
            r.add(start, "login")
            r.open_files(start, start + timedelta(minutes=30), rng.randint(2, 6), sensitive=0.5)
            r.add(start + timedelta(minutes=35), "logout")
        elif step == "computer":      # Tries a colleague's computer
            visit = Recorder(rng, person, rng.choice(others).computer)
            visit.add(start, "login")
            visit.open_files(start, start + timedelta(minutes=20), rng.randint(2, 6), sensitive=0.5)
            visit.add(start + timedelta(minutes=25), "logout")
            r.events += visit.events
        elif step == "drive":         # Tests a new drive with a few files
            r.use_usb(start, start + timedelta(minutes=10), new_usb(rng), rng.randint(1, 4), sensitive=0.5)
        elif step == "passwords":     # Guesses at the password of a locked account
            r.wrong_passwords(start, rng.randint(5, 7))
        else:                         # Uses a company service, so the destination says nothing
            r.send_data(start, start + timedelta(hours=1), max(230, 2.6 * person.upload_mb) * rng.uniform(1, 1.3))
        n += rng.randint(1, 4)
    return r.events


# --- New variations of the quiet insider, written before the check for big USB copies and never used to adjust it ---


def split_copy(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Takes as much as a quiet insider, but spreads it over a few days."""
    r = Recorder(rng, person)
    total, parts, n = rng.randint(12, 45), rng.randint(2, 4), 0
    for part in range(parts):
        while not company.works_on(person, day + timedelta(days=n)) or (day + timedelta(days=n)).weekday() >= 5:
            n += 1
        start = at(day + timedelta(days=n), person.start_hour + rng.uniform(4.8, 6.5))
        r.use_usb(start, start + timedelta(minutes=rng.uniform(5, 30)), person.usb,
                  total // parts + (part < total % parts), sensitive=0.9)
        n += 1
    return r.events


def unmarked_copy(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Takes many files at once on their usual USB drive, but few of them are marked as sensitive."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.8, 6.5))
    r.use_usb(start, start + timedelta(minutes=rng.uniform(10, 45)), person.usb, rng.randint(12, 45), sensitive=0.2)
    return r.events


# --- For the checks of working days, amounts over several days, spikes and new programs. All written before
# those checks. The first ones are for practice; the held-back ones were never used to adjust anything ---


def weekend_copy(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Comes in on a quiet weekend day and copies a modest number of files to their usual drive."""
    r = Recorder(rng, person)
    start = at(day, rng.uniform(9, 16))
    end = start + timedelta(minutes=rng.uniform(30, 120))
    r.add(start, "login")
    r.open_files(start, end, rng.randint(8, 30), sensitive=0.5)
    r.use_usb(start + (end - start) * 0.3, end, person.usb, rng.randint(6, 20), sensitive=0.3)
    r.add(end, "logout")
    return r.events


def _over_days(company: Company, person: Person, day: date, parts: int) -> list[date]:
    """The next working days, starting with this one."""
    days = []
    while len(days) < parts:
        if company.works_on(person, day) and day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def copy_in_parts(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Copies a lot to their usual drive in 2 to 5 parts on following days, few of them sensitive."""
    r = Recorder(rng, person)
    for today in _over_days(company, person, day, rng.randint(2, 5)):
        start = at(today, person.start_hour + rng.uniform(4.6, 6.5))
        r.use_usb(start, start + timedelta(minutes=rng.uniform(5, 30)), person.usb, rng.randint(7, 20), sensitive=0.3)
    return r.events


def quick_collection(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Opens many of their own team's sensitive files within minutes, to photograph them."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 6.2))
    r.open_files(start, start + timedelta(minutes=rng.uniform(6, 20)), rng.randint(25, 60), sensitive=0.8)
    return r.events


def cloud_tool(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Uses a program they never used before to upload a moderate amount to a private account."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 6))
    r.add(start, "program_started", program=rng.choice(["rclone.exe", "megasync.exe", "winscp.exe", "filezilla.exe", "dropbox.exe"]))
    r.send_data(start, start + timedelta(hours=1), rng.uniform(80, 220), "private")
    return r.events


def weekend_upload(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Comes in on a quiet weekend day, reads sensitive files and sends some to a private account."""
    r = Recorder(rng, person)
    start = at(day, rng.uniform(8, 17))
    end = start + timedelta(hours=rng.uniform(0.7, 3))
    r.add(start, "login")
    r.open_files(start, end, rng.randint(10, 40), sensitive=0.6)
    r.send_data(start, end, rng.uniform(80, 400), "private")
    r.add(end, "logout")
    return r.events


def upload_in_parts(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Uploads a lot to a private account, in 2 to 4 parts on following days."""
    r = Recorder(rng, person)
    total, days = rng.uniform(300, 900), _over_days(company, person, day, rng.randint(2, 4))
    for today in days:
        start = at(today, person.start_hour + rng.uniform(4.6, 6))
        r.send_data(start, start + timedelta(hours=1), total / len(days) * rng.uniform(0.8, 1.2), "private", since=day)
    return r.events


def packed_copy(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Collects sensitive files quickly, packs them with a new program and copies a few packages."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 6))
    collected = start + timedelta(minutes=rng.uniform(8, 25))
    r.open_files(start, collected, rng.randint(20, 50), sensitive=0.6)
    r.add(collected, "program_started", program=rng.choice(["winrar.exe", "peazip.exe", "veracrypt.exe"]))
    r.use_usb(collected + timedelta(minutes=2), collected + timedelta(minutes=12), person.usb, rng.randint(2, 6), sensitive=0.5)
    return r.events


# --- For the check of packed files. Written before it, and the second one was never used to adjust it ---


def packed_theft(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Collects sensitive files for up to an hour, packs them and copies a few packages to their usual drive."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 5.8))
    ready = start + timedelta(minutes=rng.uniform(15, 60))
    r.open_files(start, ready, rng.randint(12, 45), sensitive=0.6)
    r.add(ready, "program_started", program=rng.choice(["7z.exe", "winrar.exe", "winzip64.exe"]))
    plugged = ready + timedelta(minutes=rng.uniform(2, 20))
    r.use_usb(plugged, plugged + timedelta(minutes=10), person.usb, rng.randint(1, 5), sensitive=0.5)
    return r.events


def packed_later(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Collects sensitive files in the morning, packs them after lunch and copies the package at the end of the day."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(0.5, 1.5))
    r.open_files(start, start + timedelta(minutes=rng.uniform(60, 120)), rng.randint(20, 50), sensitive=0.6)
    packed = at(day, person.start_hour + rng.uniform(4.6, 5.5))
    r.add(packed, "program_started", program=rng.choice(["7z.exe", "winrar.exe", "peazip.exe", "tar.exe"]))
    plugged = packed + timedelta(minutes=rng.uniform(30, 90))
    r.use_usb(plugged, plugged + timedelta(minutes=10), person.usb, rng.randint(1, 4), sensitive=0.5)
    return r.events


# --- For the better check of weekend uploads. Written before it, and never used to adjust it ---


def weekend_errand(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Drops in briefly on a weekend and sends something to a private account, without opening many files."""
    r = Recorder(rng, person)
    start = at(day, rng.uniform(8, 20))
    end = start + timedelta(minutes=rng.uniform(15, 50))
    r.add(start, "login")
    r.open_files(start, end, rng.randint(2, 10), sensitive=0.6)
    r.send_data(start, end, rng.uniform(50, 250), "private")
    r.add(end, "logout")
    return r.events


# --- For the check of split uploads. Written before it, and never used to adjust it ---


def upload_with_gaps(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Uploads to a private account in 3 to 5 parts of different sizes, with free days in between."""
    r = Recorder(rng, person)
    total, days = rng.uniform(250, 800), _over_days(company, person, day, 9)
    chosen = sorted(rng.sample(days[1:], rng.randint(2, 4)) + days[:1])
    shares = [rng.uniform(0.5, 1.5) for _ in chosen]
    for today, share in zip(chosen, shares):
        start = at(today, person.start_hour + rng.uniform(4.6, 6))
        r.send_data(start, start + timedelta(hours=1), total * share / sum(shares), "private", since=day)
    return r.events


# --- For the better check of short weekend visits. Written before it, and never used to adjust it ---


def weekend_twice(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Drops in briefly on two weekends in a row and sends a smaller part each time."""
    r = Recorder(rng, person)
    for today in (day, day + timedelta(days=7)):
        start = at(today, rng.uniform(8, 20))
        end = start + timedelta(minutes=rng.uniform(10, 45))
        r.add(start, "login")
        r.open_files(start, end, rng.randint(1, 8), sensitive=0.6)
        r.send_data(start, end, rng.uniform(40, 150), "private", since=day)
        r.add(end, "logout")
    return r.events


# --- For the better check of files that aren't marked. Written before it, and never used to adjust it ---


def unmarked_rounds(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Takes ordinary-looking files on their usual USB drive in 2 or 3 rounds on one day."""
    r = Recorder(rng, person)
    rounds = rng.randint(2, 3)
    for hours in sorted(rng.uniform(1, 7.5) for _ in range(rounds)):
        start = at(day, person.start_hour + hours)
        r.use_usb(start, start + timedelta(minutes=rng.uniform(5, 20)), person.usb, rng.randint(6, 14), sensitive=0.05)
    return r.events


# --- For the better check of longer weekend visits. Written before it, and never used to adjust it ---


def weekend_shift(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Works for a few hours on a free weekend day, opens some files and sends much in two parts."""
    r = Recorder(rng, person)
    start = at(day, rng.uniform(8, 15))
    end = start + timedelta(hours=rng.uniform(2, 6))
    half = start + (end - start) / 2
    r.add(start, "login")
    r.open_files(start, end, rng.randint(5, 25), sensitive=0.4)
    total, share = rng.uniform(90, 350), rng.uniform(0.3, 0.7)
    r.send_data(start, half, total * share, "private")
    r.send_data(half, end, total * (1 - share), "private")
    r.add(end, "logout")
    return r.events


# --- Harmless ---


def deadline(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Works late for a few evenings to finish something."""
    r = Recorder(rng, person)
    for n in range(rng.randint(2, 5)):
        start = at(day + timedelta(days=n), rng.uniform(20, 22))
        end = start + timedelta(hours=rng.uniform(1.5, 4))
        r.add(start, "login")
        r.open_files(start, end, round(around(rng, person.files, 0.3)))
        r.send_data(start, end, around(rng, person.upload_mb / 2, 0.5))
        r.add(end, "logout")
    return r.events


def approved_backup(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """The manager asked for a backup on a new drive. In the logs, that looks like theft."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6.5))
    r.use_usb(start, start + timedelta(minutes=rng.uniform(15, 60)), new_usb(rng), rng.randint(20, 100), sensitive=0.4)
    return r.events


def helping_other_team(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Helps another department for a week and really needs their files."""
    r = Recorder(rng, person)
    team = rng.choice([d for d in FOLDERS if d != person.department])
    for n in range(rng.randint(3, 7)):
        today = day + timedelta(days=n)
        if today.weekday() < 5 and company.works_on(person, today):
            start = at(today, person.start_hour + 4.5)
            r.open_files(start, start + timedelta(hours=2.5), rng.randint(4, 18), team, sensitive=0.35)
    return r.events


def forgotten_password(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Changed the password yesterday and can't remember it."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 5.5))
    r.wrong_passwords(start, rng.randint(5, 10))
    r.add(start, "login")
    return r.events


def big_work_upload(company: Company, rng: Random, person: Person, day: date) -> list[dict]:
    """Sends a large video or release to a customer."""
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6))
    r.send_data(start, start + timedelta(hours=1), rng.uniform(500, 2500), "customer")
    return r.events


# --- The list ---


@dataclass(frozen=True)
class Story:
    key: str
    title: str
    build: Callable[..., list[dict]]
    attack: bool
    difficulty: str = ""
    held_back: bool = False   # Used only in the final test, so nothing is tuned to it
    live: bool = True         # Stories that take several days can't have a button
    needs_usb: bool = False
    weekend: bool = False     # Happens on a weekend day when this person isn't at work

    def can_be(self, person: Person) -> bool:
        if self.needs_usb and person.usb is None:
            return False
        if person.night_shift:  # These depend on ordinary office hours
            return self.key not in {"usb_theft_at_night", "deadline"}
        return not (self.key == "snooping_other_department" and person.department == "IT")


STORIES = {s.key: s for s in [
    Story("usb_theft_at_night", "USB theft at night", usb_theft_at_night, True, "easy"),
    Story("stolen_account", "Stolen account", stolen_account, True, "medium"),
    Story("snooping_other_department", "Snooping in another department", snooping_other_department, True, "medium"),
    Story("slow_theft", "Slow theft over weeks", slow_theft, True, "hard", live=False, needs_usb=True),
    Story("upload_before_leaving", "Upload before leaving", upload_before_leaving, True, "medium", held_back=True),
    Story("quiet_insider", "Quiet insider", quiet_insider, True, "hard", held_back=True, needs_usb=True),
    Story("deadline", "Working late for a deadline", deadline, False, live=False),
    Story("approved_backup", "Approved backup", approved_backup, False),
    Story("helping_other_team", "Helping another team", helping_other_team, False, live=False),
    Story("forgotten_password", "Forgotten password", forgotten_password, False),
    Story("big_work_upload", "Big work upload", big_work_upload, False),
]}

PRACTICE = [
    Story("twice_weekly_theft", "Theft twice a week", twice_weekly_theft, True, "hard", live=False, needs_usb=True),
    Story("slow_upload", "Small uploads for weeks", slow_upload, True, "hard", live=False),
    Story("single_upload", "One upload, no other sign", single_upload, True, "hard", live=False),
    Story("careful_insider", "Small steps on different days", careful_insider, True, "hard", live=False),
]

FRESH = [
    Story("split_copy", "Big copy split over days", split_copy, True, "hard", held_back=True, live=False, needs_usb=True),
    Story("unmarked_copy", "Big copy, few marked sensitive", unmarked_copy, True, "hard", held_back=True, live=False, needs_usb=True),
]

# Only in lifelike companies
LIFELIKE_PRACTICE = [
    Story("weekend_copy", "Weekend copy", weekend_copy, True, "hard", live=False, needs_usb=True, weekend=True),
    Story("copy_in_parts", "Copy in parts", copy_in_parts, True, "hard", live=False, needs_usb=True),
    Story("quick_collection", "Quick collection", quick_collection, True, "hard", live=False),
    Story("cloud_tool", "New cloud tool", cloud_tool, True, "hard", live=False),
]

LIFELIKE_FRESH = [
    Story("weekend_upload", "Weekend upload", weekend_upload, True, "hard", held_back=True, live=False, weekend=True),
    Story("upload_in_parts", "Upload in parts", upload_in_parts, True, "hard", held_back=True, live=False),
    Story("packed_copy", "Quick collection, packed", packed_copy, True, "hard", held_back=True, live=False, needs_usb=True),
]

# Only in companies where honest people pack files too
PACKING_PRACTICE = Story("packed_theft", "Packed theft", packed_theft, True, "hard", live=False, needs_usb=True)
PACKING_FRESH = Story("packed_later", "Packed, copied later", packed_later, True, "hard", held_back=True, live=False, needs_usb=True)

# Only in companies where honest people also upload on weekends. There, "weekend_upload" is a practice attack
WEEKEND_PRACTICE = LIFELIKE_FRESH[0]
WEEKEND_FRESH = Story("weekend_errand", "Weekend errand", weekend_errand, True, "hard", held_back=True, live=False, weekend=True)

# Only in companies where honest uploads also take several days. There, "upload_in_parts" is a practice attack
SPLIT_PRACTICE = LIFELIKE_FRESH[1]
SPLIT_FRESH = Story("upload_with_gaps", "Upload in parts, with gaps", upload_with_gaps, True, "hard", held_back=True, live=False)

# Only in companies where honest people also drop in on weekends. There, "weekend_errand" is a practice attack
VISIT_PRACTICE = WEEKEND_FRESH
VISIT_FRESH = Story("weekend_twice", "Two short weekend visits", weekend_twice, True, "hard", held_back=True, live=False, weekend=True)

# Only in companies where honest people also copy many files at once. There, "unmarked_copy" is a practice attack
UNMARKED_PRACTICE = next(s for s in FRESH if s.key == "unmarked_copy")
UNMARKED_FRESH = Story("unmarked_rounds", "Ordinary files copied in rounds", unmarked_rounds, True, "hard", held_back=True, live=False,
                       needs_usb=True)

# Only in companies where honest people also send much to the company's own services on weekends. There, "weekend_upload"
# is a practice attack
SHIFT_PRACTICE = WEEKEND_PRACTICE
SHIFT_FRESH = Story("weekend_shift", "Weekend shift with an upload", weekend_shift, True, "hard", held_back=True, live=False, weekend=True)
