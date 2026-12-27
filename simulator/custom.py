"""A simulation the user puts together: who, where, when, what and how much."""

from datetime import date, datetime, time, timedelta
from random import Random
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .activity import MB, Company, Recorder
from .config import HISTORY_DAYS, OFFICE_TZ
from .people import FOLDERS, Person, new_usb

MOST_EVENTS = 5000
# Which weekdays are used for "so many times a week"
WEEKDAYS = {1: {2}, 2: {1, 3}, 3: {0, 2, 4}, 4: {0, 1, 3, 4}, 5: {0, 1, 2, 3, 4}}
Percent = Annotated[int, Field(ge=0, le=100)]


class Custom(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field("Custom simulation", min_length=1, max_length=60)
    user: str
    attack: bool = True                       # Only for the answer key. The server never learns it
    computer: str | None = None               # None means their own

    day: date | None = None                   # None means now, in real time
    at: time = time(14, 0)                    # Only used with a day
    minutes: float = Field(1, ge=0.5, le=480)
    times: int = Field(1, ge=1, le=60)        # Repeated on earlier working days, ending on `day`
    per_week: int = Field(5, ge=1, le=5)

    wrong_passwords: int = Field(0, ge=0, le=100)
    login: bool = False                       # Log in at the start and out at the end
    files: int = Field(0, ge=0, le=1000)
    department: str | None = None             # Whose files. None means their own department
    sensitive: Percent = 30
    usb: Literal["none", "own", "new"] = "none"
    copies: int = Field(0, ge=0, le=500)
    upload_mb: int = Field(0, ge=0, le=20_000)
    outside: Percent = 90                     # How much of the upload leaves the company
    silent: bool = False                      # Afterwards, the computer stops reporting for a while


def check(spec: Custom, company: Company) -> Person:
    """Refuse what makes no sense, with a reason the user can act on."""
    person = company.by_name.get(spec.user)
    if person is None:
        raise ValueError("Choose an employee")
    if spec.computer and spec.computer not in {p.computer for p in company.people}:
        raise ValueError("That computer doesn't exist")
    if spec.department and spec.department not in FOLDERS:
        raise ValueError("That department doesn't exist")
    if spec.copies and spec.usb == "none":
        raise ValueError("Choose a USB drive to copy files to")
    if not (spec.wrong_passwords or spec.login or spec.files or spec.usb != "none" or spec.upload_mb or spec.silent):
        raise ValueError("Choose at least one thing for them to do")
    if spec.usb == "own" and person.usb is None:
        raise ValueError(f"{person.name} has no USB drive of their own. Choose a new one")
    if spec.day is None and spec.times > 1:
        raise ValueError("To repeat it, choose a day in the past")
    if spec.day and spec.silent:
        raise ValueError("Going silent only works in real time")
    if (spec.wrong_passwords + spec.files + spec.copies) * spec.times > MOST_EVENTS:
        raise ValueError(f"That's too much at once. Stay under {MOST_EVENTS:,} actions in total")
    return person


def starts(spec: Custom, company: Company, person: Person, now: datetime) -> list[datetime]:
    """When it happens, oldest first."""
    if spec.day is None:
        return [now]
    length = timedelta(minutes=spec.minutes)
    last = datetime.combine(spec.day, spec.at.replace(tzinfo=None), OFFICE_TZ)
    if last + length > now:
        raise ValueError("That time hasn't come yet. Choose an earlier day or time")
    oldest = now.date() - timedelta(days=HISTORY_DAYS)
    if spec.day < oldest:
        raise ValueError(f"Choose a day from {oldest} on")
    if spec.times == 1:
        return [last]
    days = [d for n in range((spec.day - oldest).days + 1)
            if (d := spec.day - timedelta(days=n)).weekday() in WEEKDAYS[spec.per_week] and company.works_on(person, d)]
    if len(days) < spec.times:
        raise ValueError(f"Only {len(days)} suitable working days fit before that day")
    return [last - (spec.day - d) for d in reversed(days[:spec.times])]


def build(spec: Custom, company: Company, person: Person, begins: list[datetime], rng: Random) -> list[dict]:
    """The events, through the same Recorder as everything else."""
    r = Recorder(rng, person, spec.computer)
    usb = new_usb(rng) if spec.usb == "new" else person.usb
    department = spec.department or person.department
    length = timedelta(minutes=spec.minutes)

    def secrets(count: int) -> list[bool]:
        """Exactly the chosen share, in random order."""
        chosen = round(count * spec.sensitive / 100)
        return rng.sample([True] * chosen + [False] * (count - chosen), count)

    for start in begins:
        end = start + length
        r.wrong_passwords(start, spec.wrong_passwords)
        if spec.login or spec.silent:
            r.add(start, "login")
        for secret in secrets(spec.files):
            r.add(r.moment(start, start + length * 0.6), "file_opened", path=r.path(department, secret), sensitive=secret)
        if spec.usb != "none":
            plugged = start + length * 0.4
            r.add(plugged, "usb_connected", device_id=usb.device_id, device_name=usb.name)
            for secret in secrets(spec.copies):
                r.add(r.moment(plugged + length * 0.05, end), "usb_copy", device_id=usb.device_id,
                      path=r.path(department, secret), size_bytes=int(rng.uniform(1, 6) * MB), sensitive=secret)
        if spec.upload_mb:
            reports = max(1, round(spec.minutes / 60))   # Computers report about once an hour
            sent = spec.upload_mb * MB // reports
            for n in range(1, reports + 1):
                r.add(start + length * n / reports, "network_usage", bytes_sent=sent, outside_bytes=sent * spec.outside // 100)
        if spec.login and not spec.silent:               # A silent computer never says goodbye
            r.add(end, "logout")
    return sorted(r.events, key=lambda e: e["time"])
