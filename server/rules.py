"""The instant rules: what counts as unusual for one person.

Everything here is a plain calculation on that person's events. A day is only ever
compared with earlier days, so the rules never use information from the future.
"""

from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from itertools import groupby
from statistics import median
from typing import Iterable, Iterator, Sequence

from .config import OFFICE_TZ


@dataclass(frozen=True)
class Rule:
    title: str
    points: int


RULES = {
    "unusual_hours": Rule("Login at an unusual time", 30),
    "failed_logins": Rule("Many wrong passwords", 25),
    "different_computer": Rule("Different computer", 20),
    "new_usb": Rule("New USB device", 25),
    "big_usb_copy": Rule("Far more copied to USB than usual", 30),
    "usb_odd_hours": Rule("USB drive used at an unusual time", 30),
    "rare_usb": Rule("USB drive used, which they rarely do", 30),
    "busy_usb": Rule("USB drive connected more often than usual", 30),  # Found in slow_theft.py
    "many_files": Rule("Far more files than usual", 25),
    "outside_role": Rule("Another department's sensitive files", 30),
    "much_sent": Rule("Far more data sent than usual", 30),
    "day_off": Rule("Files taken on a day they rarely work", 30),
    "quick_files": Rule("Many sensitive files opened quickly", 30),
    "new_program": Rule("New program, then data sent outside", 30),
    "packed_copy": Rule("Files packed, then copied to USB", 30),
    "copied_in_parts": Rule("Much copied to USB over a few days", 30),  # Found in slow_theft.py
    "sent_in_parts": Rule("Much sent outside over several days", 30),   # Found in slow_theft.py
    "computer_silent": Rule("Computer stopped reporting", 15),  # Found in detector.py
    "slow_theft": Rule("Copying to USB more and more often", 30),  # Found in slow_theft.py
    "slow_upload": Rule("Sending more data day after day", 30),    # Found in slow_theft.py
    "weak_signs": Rule("Several small signs over two weeks", 30),  # Found in weak_signs.py
    "unusual_day": Rule("Unusual day overall", 30),             # Found in model.py, up to 30
}

# When each rule fires
HOURS_OUTSIDE = 2                      # Login more than this many hours from usual hours
FAILED_COUNT, FAILED_MINUTES = 5, 10
TIMES_USUAL = 3                        # "Far more" means over 3 times the usual day
MIN_FILES = 50
MIN_SENT = 200_000_000                 # 200 MB
MIN_OUTSIDE_FILES = 3
# Copied in one day to a drive they've used before. New drives have their own rule
MIN_BIG_COPY, TIMES_COPIED = 13, 2     # At least this many files, and over 2 times their usual copy day
MIN_BIG_SENSITIVE_COPY = 8             # Lower, because few people copy many sensitive files

# Using a drive again after hardly using any. A drive they've never used has its own rule
RARE_USB_DAYS, MIN_USB_DAYS = 2, 20    # On at most 2 of their last 30 working days, and at least 20 days are known
FIRST_USB_POINTS = 30                  # Instead of 25 for a new drive, if they never used any drive in at least as many days

# Sending much is often harmless, so it gets full points only if it's far above usual or
# the person also opened more sensitive files than usual. Otherwise it needs another sign.
FAR_MORE_SENT = 4
MORE_SENSITIVE, MIN_SENSITIVE = 1.25, 5
FEWER_POINTS = 20

# If the computers say how much left the company, that decides. Data sent to the company's own
# services then needs a huge amount and more sensitive files for full points
TIMES_OUTSIDE, MIN_OUTSIDE = 5, 150_000_000
HUGE_TIMES, HUGE = 6, 500_000_000

# Coming in on a weekday they rarely work is often harmless, so it counts only if files left too
DAY_OFF_COPIES = 6
RARE_DAYS, MIN_FREE = 2, 3             # In their last 30 working days: worked that weekday at most twice, and stayed away 3 times
DAY_OFF_OUTSIDE, DAY_OFF_TIMES = 50_000_000, 2
DAY_OFF_SENT, DAY_OFF_SENT_TIMES, DAY_OFF_SENSITIVE = 100_000_000, 1.25, 8   # If little of it left the company

# On such a day, a short visit in which they send much more than in one of their usual hours
SHORT_VISIT, SHORT_SENT, SHORT_TIMES = timedelta(minutes=60), 50_000_000, 2
# Or a longer visit in which they send much more than they usually do in that time, and open some sensitive files
LONG_VISIT, LONG_SENT, LONG_TIMES, LONG_SENSITIVE = timedelta(hours=7), 80_000_000, 3, 4

# Many sensitive files within minutes, compared with their own fastest moment
QUICK_MINUTES, MIN_QUICK, TIMES_FASTEST = 15, 15, 2

# People try new programs all the time, so it counts only if much left the company afterwards
MIN_PROGRAM_DAYS = 20                  # Working days before their programs are known
PROGRAM_OUTSIDE, PROGRAM_TIMES = 60_000_000, 3

# A package hides how many files it holds, so what they opened before packing decides
PACKERS = {"7z.exe", "7zg.exe", "7zfm.exe", "winrar.exe", "rar.exe", "winzip64.exe", "zip.exe", "tar.exe", "peazip.exe", "veracrypt.exe"}
PACKED_HOURS = 2                       # The copy follows within this time
MIN_BEFORE_PACKING = 8                 # Sensitive files opened that day, and at least as many as on a usual day

# What "usual" means
BASELINE_DAYS = 30                     # The person's last 30 working days
MIN_BASELINE_DAYS = 10                 # Before this, the system is still learning them
USUAL_HOUR_SHARE = 0.2                 # An hour is usual if they're active in it on 1 day in 5
ROAMING_COMPUTERS = 5                  # IT staff use many computers, so that rule skips them


@dataclass
class Finding:
    """One rule that fired for one person."""

    rule: str
    key: str                           # Stays the same when the day is checked again
    time: datetime                     # When the limit was passed
    end: datetime
    reason: str
    computer: str
    facts: dict = field(default_factory=dict)
    event_ids: list[str] = field(default_factory=list)
    points: int | None = None          # The rule's points, unless something else is given

    def __post_init__(self):
        if self.points is None:
            self.points = RULES[self.rule].points


@dataclass
class DaySummary:
    files: int
    sensitive: int
    sent: int
    outside: int | None                # Sent to sites that aren't the company's, if known
    hours: set[int]
    computers: set[str]
    copies: int = 0
    sensitive_copies: int = 0
    plugged: int = 0                   # USB drives connected
    quickest: int = 0                  # Most sensitive files opened within QUICK_MINUTES


def hours_from_usual(hour: float, usual: set[int]) -> float:
    """Distance on a 24-hour clock. Usual hour 9 covers 9:00 to 10:00."""
    return min((0.0 if h <= hour < h + 1 else min((h - hour) % 24, (hour - h - 1) % 24)) for h in usual)


def describe_hours(usual: set[int]) -> str:
    """{22, 23, 0, 1} becomes '22:00 to 02:00'."""
    if len(usual) == 24:
        return "all day"
    starts = sorted(h for h in usual if (h - 1) % 24 not in usual)
    parts = []
    for start in starts:
        end = start
        while end % 24 in usual:
            end += 1
        parts.append(f"{start:02}:00 to {end % 24:02}:00")
    return " and ".join(parts)


def megabytes(count: float) -> str:
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{count / 1e6:.0f} MB"


def file_department(path: str) -> str:
    """S:/HR/salaries/x.pdf belongs to HR."""
    parts = path.replace("\\", "/").split("/")
    return parts[1] if len(parts) > 2 else ""


def in_office_time(events: Iterable[dict]) -> list[dict]:
    local = [{**e, "time": datetime.fromisoformat(e["time"]).astimezone(OFFICE_TZ)} for e in events]
    return sorted(local, key=lambda e: (e["time"], e["event_id"]))


def outside_of(events: Iterable[dict]) -> int | None:
    """Bytes that left the company, or None if that isn't known for all of them."""
    parts = [e["details"].get("outside_bytes") for e in events if e["type"] == "network_usage"]
    return sum(parts) if parts and None not in parts else None


def sensitive_files(day: Iterable[dict]) -> list[dict]:
    return [e for e in day if e["type"] == "file_opened" and e["details"].get("sensitive", False)]


def quick_run(files: list[dict], more_than: int = 0) -> list[dict]:
    """The most files opened within QUICK_MINUTES, if there are more than the given number."""
    best, first = [], 0
    for n, event in enumerate(files):
        while event["time"] - files[first]["time"] > timedelta(minutes=QUICK_MINUTES):
            first += 1
        if n + 1 - first > max(len(best), more_than):
            best = files[first:n + 1]
    return best


def summarise(day: list[dict]) -> DaySummary:
    return DaySummary(
        files=sum(e["type"] == "file_opened" for e in day),
        sensitive=sum(e["type"] == "file_opened" and e["details"].get("sensitive", False) for e in day),
        sent=sum(e["details"]["bytes_sent"] for e in day if e["type"] == "network_usage"),
        outside=outside_of(day),
        hours={e["time"].hour for e in day if e["type"] != "login_failed"},
        computers={e["computer"] for e in day if e["type"] != "login_failed"},
        copies=sum(e["type"] == "usb_copy" for e in day),
        sensitive_copies=sum(e["type"] == "usb_copy" and e["details"].get("sensitive", False) for e in day),
        plugged=sum(e["type"] == "usb_connected" for e in day),
        quickest=len(quick_run(sensitive_files(day))),
    )


def usual_hours_of(past: Iterable[DaySummary]) -> set[int]:
    past = list(past)
    counts = Counter(h for d in past for h in d.hours)
    return {h for h, n in counts.items() if n >= USUAL_HOUR_SHARE * len(past)}


def summarise_days(events: Iterable[dict]) -> list[tuple[date, DaySummary]]:
    """One summary per day with activity, for the dashboard."""
    days = groupby(in_office_time(events), key=lambda e: e["time"].date())
    return [(day, summary) for day, group in days if (summary := summarise(list(group))).hours]


def usual_day(days: list[tuple[date, DaySummary]]) -> dict | None:
    """What the rules compare the newest day with, or None while still learning."""
    past = [summary for _, summary in days[:-1]][-BASELINE_DAYS:]
    if len(past) < MIN_BASELINE_DAYS:
        return None
    return {"hours": describe_hours(usual_hours_of(past)), "files": median(d.files for d in past),
            "sent": median(d.sent for d in past), "computers": sorted(set().union(*(d.computers for d in past)))}


def split_days(events: Iterable[dict]) -> Iterator[tuple[date, list[dict]]]:
    """Each day with its events, in office time."""
    for day, group in groupby(in_office_time(events), key=lambda e: e["time"].date()):
        yield day, list(group)


@dataclass(frozen=True)
class Before:
    """All that the rules remember about earlier days. It never changes, so checking can restart from any day."""

    past: tuple[DaySummary, ...] = ()
    known_usb: frozenset[str] = frozenset()
    failures: tuple[dict, ...] = ()    # Kept across midnight
    days: tuple[date, ...] = ()        # The dates that belong to past
    programs: frozenset[str] = frozenset()


def check_day(before: Before, day: date, today: list[dict], department: str | None) -> tuple[list[Finding], Before]:
    """What stands out on one day, and what to remember for the next."""
    failures = deque(before.failures)
    findings = _check_failures(day, today, failures) + _check_outside_role(day, today, department)
    if len(before.past) >= MIN_BASELINE_DAYS:
        findings += _compare_with_usual(day, today, before.past, before.known_usb)
        findings += (_check_day_off(day, today, before) + _check_quick_files(day, today, before.past)
                     + _check_new_program(day, today, before) + _check_packed(day, today, before.past))
    plugged = {e["details"]["device_id"] for e in today if e["type"] == "usb_connected"}
    started = {e["details"]["program"].lower() for e in today if e["type"] == "program_started"}
    past, days = before.past, before.days
    if any(e["type"] != "login_failed" for e in today):
        past, days = (*past, summarise(today))[-BASELINE_DAYS:], (*days, day)[-BASELINE_DAYS:]
    known = before.known_usb if plugged <= before.known_usb else before.known_usb | plugged
    programs = before.programs if started <= before.programs else before.programs | started
    return findings, Before(past, known, tuple(failures), days, programs)


def in_order(findings: Iterable[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (f.time, f.rule))


def analyse(events: Iterable[dict], department: str | None) -> list[Finding]:
    """Check one person's whole history, day by day, and return what stands out."""
    before, findings = Before(), []
    for day, today in split_days(events):
        found, before = check_day(before, day, today, department)
        findings += found
    return in_order(findings)


def _finding(rule: str, day: date, events: list[dict], reason: str, since: datetime | None = None, **facts) -> Finding:
    return Finding(rule, f"{rule}:{day}", since or events[0]["time"], events[-1]["time"], reason,
                   events[-1]["computer"], facts, [e["event_id"] for e in events])


def _check_failures(day: date, today: list[dict], window: deque) -> list[Finding]:
    hit: dict[str, dict] = {}
    since = None
    for event in today:
        if event["type"] != "login_failed":
            continue
        window.append(event)
        while event["time"] - window[0]["time"] > timedelta(minutes=FAILED_MINUTES):
            window.popleft()
        if len(window) >= FAILED_COUNT:
            since = since or event["time"]
            hit |= {e["event_id"]: e for e in window}
    if not hit:
        return []
    events = list(hit.values())
    computers = sorted({e["computer"] for e in events})
    return [_finding("failed_logins", day, events,
                     f"{len(events)} wrong passwords in a short time on {', '.join(computers)}.",
                     since, count=len(events), computers=computers)]


def _check_outside_role(day: date, today: list[dict], department: str | None) -> list[Finding]:
    if not department:
        return []
    files = [e for e in today if e["type"] in ("file_opened", "usb_copy")
             and e["details"].get("sensitive", False)
             and file_department(e["details"]["path"]) not in ("", department)]
    if len(files) < MIN_OUTSIDE_FILES:
        return []
    owners = sorted({file_department(e["details"]["path"]) for e in files})
    return [_finding("outside_role", day, files,
                     f"Opened {len(files)} sensitive files belonging to {' and '.join(owners)}, but works in {department}.",
                     files[MIN_OUTSIDE_FILES - 1]["time"], count=len(files), owners=owners, department=department)]


def _usual_outside(past: Sequence[DaySummary]) -> float:
    return median(d.outside or 0 for d in past)


def passed(reports: list[dict], limit: float, detail: str = "outside_bytes") -> datetime:
    """When the data sent, by default only what left the company, went over a limit."""
    left = 0
    for event in reports:
        left += event["details"][detail]
        if left > limit:
            break
    return event["time"]


def visits(today: list[dict]) -> Iterator[tuple[timedelta, dict, list[dict]]]:
    """Finished visits of at most LONG_VISIT: how long, the logout and everything on that computer in between."""
    for login in (e for e in today if e["type"] == "login"):
        here = [e for e in today if e["computer"] == login["computer"] and login["time"] <= e["time"]]
        logout = next((e for e in here if e["type"] == "logout"), None)
        if logout and logout["time"] - login["time"] <= LONG_VISIT:
            yield logout["time"] - login["time"], logout, [e for e in here if e["time"] <= logout["time"]]


def _check_day_off(day: date, today: list[dict], before: Before) -> list[Finding]:
    """Files or data taken on a weekday they rarely work, compared also with their earlier visits on that weekday."""
    logins = [e for e in today if e["type"] == "login"]
    earlier = [summary for d, summary in zip(before.days, before.past) if d.weekday() == day.weekday()]
    chances = (day - before.days[0]).days // 7      # How often there was such a weekday. Few in someone's first weeks
    if not logins or len(earlier) > min(RARE_DAYS, chances - MIN_FREE):
        return []
    copies = [e for e in today if e["type"] == "usb_copy"]
    reports = [e for e in today if e["type"] == "network_usage"]
    most_copies = max([DAY_OFF_COPIES - 1, *(d.copies for d in earlier)])
    did, times = [], []
    if len(copies) > most_copies:
        secret = sum(bool(e["details"].get("sensitive")) for e in copies)
        size = megabytes(sum(e["details"]["size_bytes"] for e in copies))
        did.append(f"copied {len(copies)} files to USB ({f'{secret} sensitive, ' if secret else ''}{size})")
        times.append(copies[most_copies]["time"])
    else:
        copies = []

    outside, sent = outside_of(today) or 0, sum(e["details"]["bytes_sent"] for e in reports)
    limit = max(DAY_OFF_OUTSIDE, DAY_OFF_TIMES * _usual_outside(before.past), 2 * max((d.outside or 0 for d in earlier), default=0))
    all_limit = max(DAY_OFF_SENT, DAY_OFF_SENT_TIMES * median(d.sent for d in before.past))
    secret = sensitive_files(today)
    if outside > limit:
        did.append(f"sent {megabytes(outside)} to sites outside the company")
        times.append(passed(reports, limit))
    elif sent > all_limit and len(secret) >= DAY_OFF_SENSITIVE:   # It may have left through one of the company's services
        did.append(f"opened {len(secret)} sensitive files and sent {megabytes(sent)}")
        times.append(max(passed(reports, all_limit, "bytes_sent"), secret[DAY_OFF_SENSITIVE - 1]["time"]))
        reports = reports + secret
    else:
        usual_hour = median(d.sent / len(d.hours) for d in before.past if d.hours)
        reports = []
        for length, logout, during in visits(today):
            sending = [e for e in during if e["type"] == "network_usage"]
            sent_then, hours = sum(e["details"]["bytes_sent"] for e in sending), length / timedelta(hours=1)
            opened = sensitive_files(during)
            if length <= SHORT_VISIT and sent_then > max(SHORT_SENT, SHORT_TIMES * usual_hour):
                minutes = max(1, round(hours * 60))
                did.append(f"sent {megabytes(sent_then)} in a visit of {minutes} minute{'s' * (minutes != 1)}")
                reports = sending
            elif len(opened) >= LONG_SENSITIVE and sent_then > max(LONG_SENT, LONG_TIMES * usual_hour * max(hours, 1)):
                did.append(f"opened {len(opened)} sensitive files and sent {megabytes(sent_then)} in {hours:.1f} hours "
                           f"(usually about {megabytes(usual_hour * hours)} in that time)")
                reports = sending + opened
            if reports:
                times.append(logout["time"])
                break
    if not did:
        return []
    what = " and ".join(did)
    used = {e["event_id"] for e in logins + copies + reports}
    return [_finding("day_off", day, [e for e in today if e["event_id"] in used],
                     f"{what[0].upper()}{what[1:]} on a {day:%A}, a day they rarely work.",
                     min(times), weekday=f"{day:%A}", worked=len(earlier), copied=len(copies), outside=outside, sent=sent)]


def _check_quick_files(day: date, today: list[dict], past: Sequence[DaySummary]) -> list[Finding]:
    fastest = max(d.quickest for d in past)
    limit = max(TIMES_FASTEST * fastest, MIN_QUICK - 1)
    run = quick_run(sensitive_files(today), limit)
    if not run:
        return []
    return [_finding("quick_files", day, run,
                     f"Opened {len(run)} sensitive files within {QUICK_MINUTES} minutes. Before that, at most {fastest}.",
                     run[limit]["time"], count=len(run), fastest=fastest)]


def _check_new_program(day: date, today: list[dict], before: Before) -> list[Finding]:
    if len(before.past) < MIN_PROGRAM_DAYS:
        return []
    new = [e for e in today if e["type"] == "program_started" and e["details"]["program"].lower() not in before.programs]
    if not new:
        return []
    reports = [e for e in today if e["type"] == "network_usage" and e["time"] >= new[0]["time"]]
    outside, usual = outside_of(reports) or 0, _usual_outside(before.past)
    limit = max(PROGRAM_TIMES * usual, PROGRAM_OUTSIDE)
    if outside <= limit:
        return []
    names = ", ".join(dict.fromkeys(e["details"]["program"] for e in new))
    used = {e["event_id"] for e in new + reports}
    return [_finding("new_program", day, [e for e in today if e["event_id"] in used],
                     f"Started {names} for the first time, then sent {megabytes(outside)} to sites outside the company. "
                     f"A usual day is about {megabytes(usual)}.",
                     passed(reports, limit), outside=outside, usual_outside=usual)]


def _check_packed(day: date, today: list[dict], past: Sequence[DaySummary]) -> list[Finding]:
    usual = median(d.sensitive for d in past)
    secret = sensitive_files(today)
    for packed in today:
        if packed["type"] != "program_started" or packed["details"]["program"].lower() not in PACKERS:
            continue
        opened = [e for e in secret if e["time"] <= packed["time"]]
        copies = [e for e in today if e["type"] == "usb_copy"
                  and timedelta(0) < e["time"] - packed["time"] <= timedelta(hours=PACKED_HOURS)]
        if copies and len(opened) >= max(MIN_BEFORE_PACKING, usual):
            size = megabytes(sum(e["details"]["size_bytes"] for e in copies))
            return [_finding("packed_copy", day, [*opened, packed, *copies],
                             f"Opened {len(opened)} sensitive files, started a program that packs files, then copied "
                             f"{len(copies)} file{'s' * (len(copies) != 1)} to USB ({size}). A usual day is about {usual:.0f} sensitive files.",
                             copies[0]["time"], opened=len(opened), copied=len(copies), usual=usual)]
    return []


def _compare_with_usual(day: date, today: list[dict], past: Sequence[DaySummary], known_usb: frozenset[str]) -> list[Finding]:
    found = []

    # Login at an unusual time
    usual_hours = usual_hours_of(past)
    if usual_hours:
        far = [e for e in today if e["type"] in ("login", "usb_connected") and hours_from_usual(
            e["time"].hour + e["time"].minute / 60 + e["time"].second / 3600, usual_hours) > HOURS_OUTSIDE]
        odd = [e for e in far if e["type"] == "login"]
        drives = [e for e in far if e["type"] == "usb_connected"]
        usual = describe_hours(usual_hours)
        if odd:
            found.append(_finding("unusual_hours", day, far,
                                  f"Logged in at {odd[0]['time']:%H:%M}. Usually active {usual}.",
                                  odd[0]["time"], login=f"{odd[0]['time']:%H:%M}", usual=usual))
        elif drives:                   # They were still logged in from before. One night is one sign
            found.append(_finding("usb_odd_hours", day, drives,
                                  f"Connected a USB drive at {drives[0]['time']:%H:%M}. Usually active {usual}.",
                                  connected=f"{drives[0]['time']:%H:%M}", usual=usual))

    # Different computer
    computers = set().union(*(d.computers for d in past))
    if len(computers) < ROAMING_COMPUTERS:
        new = sorted({e["computer"] for e in today if e["type"] == "login"} - computers)
        if new:
            used = [e for e in today if e["computer"] in new and e["type"] != "login_failed"]
            found.append(_finding("different_computer", day, used,
                                  f"Used {', '.join(new)}, which they haven't used before.",
                                  computers=new, usual=sorted(computers)))

    # New USB device
    plugged = {e["details"]["device_id"]: e["details"]["device_name"] for e in today
               if e["type"] == "usb_connected" and e["details"]["device_id"] not in known_usb}
    if plugged:
        used = [e for e in today if e["details"].get("device_id") in plugged]
        copies = [e for e in used if e["type"] == "usb_copy"]
        size = sum(e["details"]["size_bytes"] for e in copies)
        first = not known_usb and len(past) >= MIN_USB_DAYS
        new = _finding("new_usb", day, used,
                       f"Connected a USB device never seen for them ({', '.join(plugged.values())}) and "
                       + (f"copied {len(copies)} files to it ({megabytes(size)})." if copies else "copied nothing to it yet.")
                       + (" They had never used a USB drive before." if first else ""),
                       devices=sorted(plugged), copied=len(copies), bytes=size)
        if first:
            new.points = FIRST_USB_POINTS
        found.append(new)

    # A drive they've used before, but hardly ever lately
    again = [e for e in today if e["type"] == "usb_connected" and e["details"]["device_id"] in known_usb]
    used_on = sum(d.plugged > 0 for d in past)
    if again and len(past) >= MIN_USB_DAYS and used_on <= RARE_USB_DAYS:
        used = [e for e in today if e in again or e["type"] == "usb_copy" and e["details"]["device_id"] in known_usb]
        found.append(_finding("rare_usb", day, used,
                              f"Connected a USB drive. In the {len(past)} working days before, they did so on "
                              + (f"{used_on} day{'s' * (used_on != 1)}." if used_on else "no day."), days=used_on))

    # Far more copied to a USB drive they already use
    copies = [e for e in today if e["type"] == "usb_copy" and e["details"]["device_id"] in known_usb]
    secret = [e for e in copies if e["details"].get("sensitive")]
    copy_days = [d for d in past if d.copies]
    usual_copies = median(d.copies for d in copy_days) if copy_days else 0
    limit = max(TIMES_COPIED * usual_copies, MIN_BIG_COPY - 1)
    secret_limit = max(TIMES_USUAL * median(d.sensitive_copies for d in copy_days) if copy_days else 0, MIN_BIG_SENSITIVE_COPY - 1)
    passed = [some[int(most)]["time"] for some, most in ((copies, limit), (secret, secret_limit)) if len(some) > most]
    if passed:
        size = megabytes(sum(e["details"]["size_bytes"] for e in copies))
        found.append(_finding("big_usb_copy", day, copies,
                              f"Copied {len(copies)} files to a USB drive they already use "
                              f"({f'{len(secret)} sensitive, ' if secret else ''}{size}). "
                              + (f"A usual day is about {usual_copies:.0f} when they copy." if copy_days
                                 else "They never copied files in the weeks before."),
                              min(passed), count=len(copies), sensitive=len(secret), usual=usual_copies))

    # Far more files than usual
    usual_files = median(d.files for d in past)
    files = [e for e in today if e["type"] == "file_opened"]
    limit = max(TIMES_USUAL * usual_files, MIN_FILES - 1)
    if len(files) > limit:
        found.append(_finding("many_files", day, files,
                              f"Opened {len(files)} files. A usual day is about {usual_files:.0f}.",
                              files[int(limit)]["time"], count=len(files), usual=usual_files))

    # Far more data sent than usual
    usual_sent = median(d.sent for d in past)
    limit = max(TIMES_USUAL * usual_sent, MIN_SENT)
    reports, total, since = [e for e in today if e["type"] == "network_usage"], 0, None
    for event in reports:
        total += event["details"]["bytes_sent"]
        if total > limit and since is None:
            since = event["time"]
    before = [d.outside for d in past if d.outside is not None]
    outside = outside_of(today) if len(before) >= MIN_BASELINE_DAYS else None
    usual_outside = median(before) if outside is not None else 0
    outside_limit = max(TIMES_OUTSIDE * usual_outside, MIN_OUTSIDE)
    if outside is not None and outside > outside_limit:
        left = 0
        for event in reports:
            left += event["details"]["outside_bytes"]
            if left > outside_limit:
                break
        found.append(_finding("much_sent", day, reports,
                              f"Sent {megabytes(outside)} to sites outside the company. A usual day is about {megabytes(usual_outside)}.",
                              event["time"], bytes=total, usual=usual_sent, outside=outside, usual_outside=usual_outside))
    elif since:
        sent = _finding("much_sent", day, reports,
                        f"Sent {megabytes(total)}. A usual day is about {megabytes(usual_sent)}.",
                        since, bytes=total, usual=usual_sent)
        sensitive, usual_sensitive = summarise(today).sensitive, median(d.sensitive for d in past)
        more_sensitive = sensitive >= max(MORE_SENSITIVE * usual_sensitive, MIN_SENSITIVE)
        if outside is None:
            serious = total >= FAR_MORE_SENT * usual_sent or more_sensitive
        else:
            serious = total >= max(HUGE_TIMES * usual_sent, HUGE) and more_sensitive
            sent.reason += f" Only {megabytes(outside)} left the company."
        if not serious:
            sent.points = FEWER_POINTS
        found.append(sent)
    return found
