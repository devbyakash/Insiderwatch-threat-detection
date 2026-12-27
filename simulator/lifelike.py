"""More of what honest people do: weekend work, new programs, quick searches and busy weeks.

Without these, any check for such things would look better than it is. They only add events to a
company, so companies made without them stay exactly the same.
"""

from datetime import date, timedelta
from random import Random

from .activity import Recorder, around, at
from .people import HOLIDAYS, Person

# Programs that many people have, and ones that someone may try for the first time
PERSONAL = ("notepad++.exe", "vlc.exe", "spotify.exe", "snippingtool.exe", "onenote.exe", "firefox.exe", "calculator.exe")
NEW = ("figma.exe", "obs64.exe", "7z.exe", "winscp.exe", "filezilla.exe", "zoom.exe", "teams.exe", "powerbi.exe", "gimp.exe",
       "putty.exe", "acrobat.exe", "dropbox.exe", "trello.exe", "audacity.exe", "blender.exe", "postman.exe")


def weekend_chance(seed: int, person: Person, day: date) -> float:
    """Most people never work on weekends, some often do, and some only in busy times."""
    habit = Random(f"{seed}|weekend habit|{person.name}").random()
    if day.weekday() == 5 and habit < 0.12:         # Works on about every second Saturday
        return 0.5
    chance = 0.012                                  # Anyone, now and then. For most, it's their first time
    saturday = day - timedelta(days=day.weekday() - 5)
    if person.department == "Finance" and (saturday + timedelta(days=5)).month != (saturday - timedelta(days=3)).month:
        chance += 0.3                               # Closing the books at the end of the month
    release = Random(f"{seed}|release|{saturday}").random() < 0.12
    if release and person.department in ("Development", "IT"):
        chance += 0.4                               # A big release, for the whole team
    return chance


def weekend_day(seed: int, person: Person, day: date) -> list[dict]:
    """A short day: later, fewer files, sometimes a copy to take home or a bigger upload."""
    rng = Random(f"{seed}|weekend|{person.name}|{day}")
    if person.night_shift or (day.month, day.day) in HOLIDAYS or rng.random() >= weekend_chance(seed, person, day):
        return []
    r = Recorder(rng, person)
    start = at(day, rng.uniform(9, 14))
    end = start + timedelta(hours=rng.uniform(1.5, 5))
    r.add(start, "login")
    for program in rng.sample(person.role.programs, 2):
        r.add(r.moment(start, end), "program_started", program=program)
    r.open_files(start, end, max(3, round(around(rng, person.files * 0.4, 0.5))))
    r.send_data(start, end, around(rng, person.upload_mb * 0.4, 0.6))
    if person.usb and rng.random() < 0.12:
        plug_in = r.moment(start, end - timedelta(minutes=30))
        r.use_usb(plug_in, plug_in + timedelta(minutes=20), person.usb, max(1, round(around(rng, 4, 0.7))))
    r.add(end, "logout")
    return r.events


def extras(seed: int, person: Person, day: date) -> list[dict]:
    """Small unusual things on an ordinary working day. Most days have none."""
    rng = Random(f"{seed}|extras|{person.name}|{day}")
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.5, 6))

    own = Random(f"{seed}|programs|{person.name}").sample(PERSONAL, 2)
    if rng.random() < 0.25:
        r.add(start, "program_started", program=rng.choice(own))
    if rng.random() < 0.02:
        r.add(start + timedelta(minutes=rng.uniform(1, 60)), "program_started", program=rng.choice(NEW))
    if rng.random() < 0.015:                        # Looks for something in many files
        r.open_files(start, start + timedelta(minutes=rng.uniform(5, 20)), rng.randint(15, 60))

    week = day.isocalendar()
    busy = Random(f"{seed}|busy week|{person.name}|{week.year}-{week.week}")
    kind, first = busy.random(), busy.randint(0, 2)
    if first <= day.weekday() <= first + 2:
        if kind < 0.04 and person.usb:              # Visits customers, and brings files every day
            r.use_usb(start, start + timedelta(minutes=30), person.usb, rng.randint(4, 14))
        elif 0.04 <= kind < 0.07:                   # Sends drafts or builds for a few days
            r.send_data(start, start + timedelta(hours=1), rng.uniform(80, 400), "customer")
    return r.events


PACKERS = ("7z.exe", "winrar.exe", "winzip64.exe")


def honest_packing(seed: int, person: Person, day: date) -> list[dict]:
    """Packs files to mail them, to tidy up, or to take them along on a USB drive."""
    rng = Random(f"{seed}|packing|{person.name}|{day}")
    habit = Random(f"{seed}|packs|{person.name}")
    program, often = habit.choice(PACKERS), habit.choice((0.005, 0.01, 0.05))
    if rng.random() >= often:
        return []
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 6.5))
    ready = start + timedelta(minutes=rng.uniform(5, 40))
    r.open_files(start, ready, rng.randint(2, 20))
    r.add(ready, "program_started", program=program)
    if person.usb and rng.random() < 0.5:
        r.use_usb(ready + timedelta(minutes=rng.uniform(1, 40)), ready + timedelta(minutes=60), person.usb, rng.randint(1, 5))
    return r.events


def honest_weekend_upload(seed: int, person: Person, day: date) -> list[dict]:
    """Someone who works on a weekend often has a reason, such as sending something to a customer by Monday."""
    rng = Random(f"{seed}|weekend upload|{person.name}|{day}")
    if person.night_shift or rng.random() >= 0.15:
        return []
    r = Recorder(rng, person)
    start = at(day, rng.uniform(12, 16))
    r.send_data(start, start + timedelta(hours=1), rng.uniform(60, 500), "customer")
    return r.events


def honest_split_upload(seed: int, person: Person, day: date) -> list[dict]:
    """In some weeks, a project's files go to a customer or a company service in parts, over 2 to 4 days."""
    week = day.isocalendar()
    plan = Random(f"{seed}|split upload|{person.name}|{week.year}-{week.week}")
    if plan.random() >= 0.03:
        return []
    days, total, monday = plan.sample(range(5), plan.randint(2, 4)), plan.uniform(200, 900), day - timedelta(days=day.weekday())
    if day.weekday() not in days:
        return []
    rng = Random(f"{seed}|split upload|{person.name}|{day}")
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(4.6, 6))
    r.send_data(start, start + timedelta(hours=1), total / len(days) * rng.uniform(0.7, 1.3), "customer", since=monday)
    return r.events


def honest_visit(seed: int, person: Person, day: date) -> list[dict]:
    """Drops in for a few minutes on a weekend, to print something, answer mail or send a file that was forgotten."""
    rng = Random(f"{seed}|visit|{person.name}|{day}")
    if person.night_shift or rng.random() >= 0.012:
        return []
    r = Recorder(rng, person)
    start = at(day, rng.uniform(9, 19))
    end = start + timedelta(minutes=rng.uniform(10, 60))
    r.add(start, "login")
    r.open_files(start, end, rng.randint(1, 10))
    if rng.random() < 0.25:
        r.send_data(start, end, rng.uniform(30, 250), "customer")
    else:
        r.send_data(start, end, around(rng, person.upload_mb * 0.1, 0.8))
    r.add(end, "logout")
    return r.events


def honest_big_copy(seed: int, person: Person, day: date) -> list[dict]:
    """Now and then, many ordinary files go on their usual USB drive: for an event, a training or a customer."""
    rng = Random(f"{seed}|big copy|{person.name}|{day}")
    if not person.usb or rng.random() >= 0.006:
        return []
    r = Recorder(rng, person)
    start = at(day, person.start_hour + rng.uniform(0.5, 7))
    r.use_usb(start, start + timedelta(minutes=rng.uniform(10, 45)), person.usb, rng.randint(8, 40), sensitive=0.1)
    return r.events


def honest_weekend_sync(seed: int, person: Person, day: date) -> list[dict]:
    """On some weekend days at work, a build, a video or a backup goes to one of the company's own services."""
    rng = Random(f"{seed}|weekend sync|{person.name}|{day}")
    if person.night_shift or rng.random() >= 0.12:
        return []
    r = Recorder(rng, person)
    start = at(day, rng.uniform(10, 14))
    r.send_data(start, start + timedelta(hours=1), rng.uniform(60, 400))
    return r.events
