"""Finds someone who takes a little at a time, by USB or by uploading, for weeks.

No single day looks strange, so these checks look at two or three weeks at once and compare
them with the weeks before.
"""

from dataclasses import dataclass
from datetime import date
from itertools import product
from math import comb
from statistics import median
from typing import Iterable

from .rules import BASELINE_DAYS, RULES, Finding, analyse, megabytes, outside_of, passed, split_days

MIN_BEFORE = 10            # Earlier working days needed to know what's usual
TIMES_USUAL = 2            # Copied at least this many times more often than before

# Copying almost every day
WINDOW = 10                # Working days looked at together: two weeks
MIN_COPY_DAYS = 8          # Copied on at least this many of them

# Copying a few times a week
LONG_WINDOW = 15           # Three weeks
MIN_LONG_COPY_DAYS = 6
MAX_CHANCE = 0.02          # The old habit would lead to this many copy days less often than 1 time in 50

# The same, counting only days with sensitive files. Used instead if the computers say which files are
SENSITIVE_WINDOW = 20      # Four weeks
MIN_SENSITIVE_COPIES = 2   # A day counts from this many sensitive files
MIN_SENSITIVE_DAYS = 5
MAX_SENSITIVE_CHANCE = 0.005

# Uploading more, day after day
MIN_UPLOAD_DAYS = 9        # Of the 10 days in WINDOW
HIGH_DAY = 0.6             # A high day is above this share of the earlier days
MORE_SENT = 1.3            # And the middle day is at least this many times the earlier middle day

# Uploading more to sites outside the company
OUTSIDE_WINDOW, MIN_OUTSIDE_DAYS = 7, 6
HIGH_OUTSIDE_DAY = 0.8
MORE_OUTSIDE = 3
MIN_OUTSIDE = 40_000_000   # A day below this is never high


# A lot copied in a few parts, compared with the most they copied before in as many days
PART_WINDOWS = (2, 3, 4, 5)            # Working days
MIN_PARTS, TIMES_MOST = 25, 1.5
MIN_SENSITIVE_PARTS, TIMES_MOST_SENSITIVE = 8, 2
COPY_RULES = {"big_usb_copy", "new_usb", "slow_theft"}   # Days that one of these reported aren't counted again

# A lot sent outside the company in parts. Counts unusually high days, because one earlier big day would hide a
# comparison of amounts. Each line: working days looked at, high days needed, and what makes a day high
SENT_IN_PARTS = ((10, 3, 30_000_000, 3), (5, 2, 60_000_000, 5))   # At least this much, and this many times the usual day
MIN_SENT_PARTS = 150_000_000           # On the high days together
SENT_RULES = {"much_sent", "new_program", "day_off", "slow_upload"}   # Days that one of these reported fully aren't counted again


# A drive connected more often than on any earlier day, or in any earlier week. Each line: working days looked at,
# at least this many times, and more than this many times the most before
OFTEN_CONNECTED = ((1, 5, 1), (5, 8, 1.25))


@dataclass(frozen=True, slots=True)
class Moved:
    """The files copied and the data sent on one working day."""

    day: date
    copies: list[dict]
    reports: list[dict]
    sent: int
    outside: int | None
    drives: list[dict]                 # Connected that day


def moved_on(day: date, today: list[dict]) -> Moved | None:
    """None if the day has nothing but wrong passwords, because then nobody was at work."""
    if all(e["type"] == "login_failed" for e in today):
        return None
    reports = [e for e in today if e["type"] == "network_usage"]
    return Moved(day, [e for e in today if e["type"] == "usb_copy"], reports,
                 sum(e["details"]["bytes_sent"] for e in reports), outside_of(reports),
                 [e for e in today if e["type"] == "usb_connected"])


def analyse_all(events: Iterable[dict], department: str | None) -> tuple[list[Finding], list[Finding]]:
    """Check one person's whole history: what the daily rules find, and what shows only over several days."""
    events = list(events)
    found = analyse(events, department)
    return found, find_slow_theft(events, found)


def find_slow_theft(events: Iterable[dict], found: Iterable[Finding] = ()) -> list[Finding]:
    return slow_theft_in([moved for day, today in split_days(events) if (moved := moved_on(day, today))], found)


def slow_theft_in(days: list[Moved], found: Iterable[Finding] = ()) -> list[Finding]:
    """found is what the daily rules found, so that one theft isn't counted twice."""
    slow = _slow_copying(days) + _slow_uploading(days)
    found = [*found, *slow]
    sent = [f for f in found if f.rule in SENT_RULES and f.points >= RULES[f.rule].points]
    # A slow upload is reported from the day it was noticed until it ends
    reported = {d.day for d in days for f in sent if f.time.date() <= d.day <= (f.end if f.rule == "slow_upload" else f.time).date()}
    return slow + _copied_in_parts(days, {f.time.date() for f in found if f.rule in COPY_RULES}) + _sent_in_parts(days, reported) + _often_connected(days)


def _often_connected(days: list[Moved]) -> list[Finding]:
    findings: list[Finding] = []
    times = [len(d.drives) for d in days]
    quiet_until = 0                    # One busy week is one finding
    for n in range(MIN_BEFORE, len(days)):
        if n < quiet_until or not times[n]:
            continue
        for length, at_least, more in OFTEN_CONNECTED:
            start = n - length + 1
            past = times[max(0, start - BASELINE_DAYS):start]
            if len(past) < MIN_BEFORE:
                continue
            most = max(sum(past[i:i + length]) for i in range(len(past) - length + 1))
            total = sum(times[start:n + 1])
            if total < at_least or total <= more * most:
                continue
            drives = [e for d in days[start:n + 1] for e in d.drives]
            during = "" if length == 1 else f" in {length} days"
            findings.append(Finding(
                "busy_usb", f"busy_usb:{days[n].day}", days[n].drives[-1]["time"], drives[-1]["time"],
                f"Connected a USB drive {total} times in {'one day' if length == 1 else f'{length} working days'}. "
                f"Before that, at most {most} time{'s' * (most != 1)}{during or ' a day'}.", drives[-1]["computer"],
                {"connected": total, "days": length, "most": most},
                [e["event_id"] for d in days[start:n + 1] for e in (*d.drives, *d.copies)]))
            quiet_until = n + max(length for length, _, _ in OFTEN_CONNECTED)
            break
    return findings


def _sent_in_parts(days: list[Moved], reported: set[date]) -> list[Finding]:
    findings: list[Finding] = []
    left = [d.outside or 0 for d in days]
    quiet_until = 0                    # One theft is one finding
    for n in range(MIN_BEFORE, len(days)):
        if n < quiet_until or not left[n] or days[n].day in reported:
            continue
        for length, needed, at_least, times in SENT_IN_PARTS:
            start = max(n - length + 1, MIN_BEFORE - 1)
            past = left[max(0, start - BASELINE_DAYS):start]
            usual = median(past)
            limit = max(at_least, times * usual)
            high = [i for i in range(start, n + 1) if left[i] > limit and days[i].day not in reported]
            before = [amount > limit for amount in past]
            most = max(sum(before[i:i + length]) for i in range(max(1, len(before) - length + 1)))
            total = sum(left[i] for i in high)
            if left[n] <= limit or len(high) < max(needed, most + 1) or total < MIN_SENT_PARTS:
                continue
            reports = [e for i in high for e in days[i].reports]
            findings.append(Finding(
                "sent_in_parts", f"sent_in_parts:{days[n].day}", passed(days[n].reports, limit), reports[-1]["time"],
                f"Sent {megabytes(total)} to sites outside the company on {len(high)} of {n - high[0] + 1} working days. "
                f"A usual day is about {megabytes(usual)}.", reports[-1]["computer"],
                {"outside": total, "high_days": len(high), "days": n - high[0] + 1, "usual_outside": usual},
                [e["event_id"] for e in reports]))
            quiet_until = n + length
            break
    return findings


def _copied_in_parts(days: list[Moved], reported: set[date]) -> list[Finding]:
    findings: list[Finding] = []
    copied = [len(d.copies) for d in days]
    private = [sum(bool(e["details"].get("sensitive")) for e in d.copies) for d in days]
    quiet_until = 0                    # One theft is one finding
    for n in range(MIN_BEFORE, len(days)):
        if n < quiet_until or not copied[n]:
            continue
        for length, (counts, least, times) in product(PART_WINDOWS, (
                (copied, MIN_PARTS, TIMES_MOST), (private, MIN_SENSITIVE_PARTS, TIMES_MOST_SENSITIVE))):
            start = n - length + 1
            if start < MIN_BEFORE - 1 or not counts[n] or days[n].day in reported:
                continue
            part = [i for i in range(start, n + 1) if days[i].day not in reported]
            most = max((sum(counts[i:i + length]) for i in range(max(0, start - BASELINE_DAYS), start - length + 1)), default=0)
            total = sum(counts[i] for i in part)
            if total < least or total <= times * most or sum(counts[i] > 0 for i in part) < 2:
                continue
            files = [e for i in part for e in days[i].copies]
            secret, size = sum(private[i] for i in part), megabytes(sum(e["details"]["size_bytes"] for e in files))
            kind = "sensitive files" if counts is private else "files"
            findings.append(Finding(
                "copied_in_parts", f"copied_in_parts:{days[n].day}", days[n].copies[-1]["time"], files[-1]["time"],
                f"Copied {len(files)} files to USB in {length} working days ({f'{secret} sensitive, ' if secret else ''}{size}). "
                f"Before that, at most {most} {kind} in {length} days.", files[-1]["computer"],
                {"copied": len(files), "sensitive": secret, "days": length, "most": most}, [e["event_id"] for e in files]))
            quiet_until = n + max(PART_WINDOWS)
            break
    return findings


def _chance(copy_days: int, days: int, rate: float) -> float:
    """How likely it is to copy on this many days or more, if nothing has changed."""
    return sum(comb(days, n) * rate ** n * (1 - rate) ** (days - n) for n in range(copy_days, days + 1))


def _slow_copying(all_days: list[Moved]) -> list[Finding]:
    days = [(d.day, d.copies) for d in all_days]
    marked = all("sensitive" in e["details"] for _, copies in days for e in copies)
    secret = lambda copies: [e for e in copies if e["details"].get("sensitive")]
    # Which days count for the longer check, and its limits
    counts = [len(secret(c)) >= MIN_SENSITIVE_COPIES if marked else bool(c) for _, c in days]
    long_window, long_days, max_chance = (
        (SENSITIVE_WINDOW, MIN_SENSITIVE_DAYS, MAX_SENSITIVE_CHANCE) if marked else (LONG_WINDOW, MIN_LONG_COPY_DAYS, MAX_CHANCE))
    findings: list[Finding] = []
    usual = None           # What was usual before a run. Fixed, so the theft itself can't become "usual"

    def seen(flags: list[bool], n: int, length: int, remember: int) -> tuple[int, int, int] | None:
        """Copy days in the last days, and the copy days and all days before them."""
        if n + 1 < MIN_BEFORE + length:
            return None
        before = flags[:n - length + 1][-remember:]
        return sum(flags[n - length + 1:n + 1]), sum(before), len(before)

    copied_on = [bool(c) for _, c in days]
    for n, (_, today) in enumerate(days):
        often, hit = False, None
        if found := seen(copied_on, n, WINDOW, 30):
            copied, k, total = found
            rate = usual["daily"] if usual else k / total
            often = copied >= MIN_COPY_DAYS
            if often and copied >= TIMES_USUAL * rate * WINDOW:
                hit = WINDOW
        if found := seen(counts, n, long_window, 60):
            copied, k, total = found
            if usual and usual["long"]:
                k, total = usual["long"]
            often = often or copied >= long_days
            if (not hit and counts[n] and copied >= long_days and copied >= TIMES_USUAL * k / total * long_window
                    and _chance(copied, long_window, (k + 1) / (total + 2)) < max_chance):
                hit = long_window
        if not hit or not today:
            if not hit and not often:
                usual = None
            continue
        if usual is None:
            _, k, total = seen(copied_on, n, hit, 30 if hit == WINDOW else 60)
            long = seen(counts, n, long_window, 60)
            usual = {"daily": k / total, "long": long and long[1:]}
            since = str(days[n - hit + 1][0])
            findings.append(Finding("slow_theft", f"slow_theft:{since}", today[-1]["time"], today[-1]["time"],
                                    "", today[-1]["computer"], {"since": since, "usual_share": round(k / total, 2)}))
        found = findings[-1]
        period = [(day, c) for day, c in days[:n + 1] if str(day) >= found.facts["since"]]
        copies = [e for _, c in period for e in c]
        used, private = sum(bool(c) for _, c in period), len(secret(copies))
        size = sum(e["details"]["size_bytes"] for e in copies)
        found.end, found.event_ids = copies[-1]["time"], [e["event_id"] for e in copies]
        found.facts |= {"copy_days": used, "days": len(period), "copied": len(copies), "bytes": size}
        if marked:
            found.facts["sensitive"] = private
        found.reason = (f"Copied files to USB on {used} of {len(period)} working days: {len(copies)} files in total ("
                        + (f"{private} sensitive, " if marked else "") + f"{megabytes(size)}). Before that, "
                        + (f"they did so on about {usual['daily']:.0%} of days." if usual["daily"] else "they never did."))
        if usual["daily"] and marked and usual["long"] and usual["long"][1]:
            share = usual["long"][0] / usual["long"][1]
            now = sum(c for (day, _), c in zip(days[:n + 1], counts) if str(day) >= found.facts["since"])
            if now > used / 2:
                found.reason += (f" {MIN_SENSITIVE_COPIES} or more sensitive files on {now} days; before, "
                                 + (f"on about {share:.0%} of days." if share else "never."))
    return findings


def _slow_uploading(all_days: list[Moved]) -> list[Finding]:
    days = [(d.day, d.reports) for d in all_days]
    sent, outside = [d.sent for d in all_days], [d.outside for d in all_days]
    found = _more_each_day(days, outside, OUTSIDE_WINDOW, MIN_OUTSIDE_DAYS, HIGH_OUTSIDE_DAY, MORE_OUTSIDE, MIN_OUTSIDE,
                           "outside_bytes", "to sites outside the company")
    covered = {event_id for f in found for event_id in f.event_ids}   # One theft is one finding
    return found + [f for f in _more_each_day(days, sent, WINDOW, MIN_UPLOAD_DAYS, HIGH_DAY, MORE_SENT, 0, "bytes_sent", "")
                    if covered.isdisjoint(f.event_ids)]


def _more_each_day(days: list, amounts: list[int | None], length: int, min_days: int, high_day: float,
                   times: float, at_least: int, detail: str, where: str) -> list[Finding]:
    """Runs of days on which clearly more was sent than before."""
    known = [i for i, amount in enumerate(amounts) if amount is not None]
    days, sent = [days[i] for i in known], [amounts[i] for i in known]
    findings: list[Finding] = []
    usual = None           # (a high day, the middle day) before a run, fixed like above
    for n in range(MIN_BEFORE + length - 1, len(days)):
        before = sorted(sent[:n - length + 1][-30:])
        high, middle = usual or (max(before[int(high_day * len(before))], at_least), median(before))
        window = sent[n - length + 1:n + 1]
        if sum(s > high for s in window) < min_days or median(window) < times * middle:
            usual = None
            continue
        if not days[n][1]:
            continue
        if usual is None:
            usual = high, middle
            total = 0
            for report in days[n][1]:   # The moment today passed the limit, or the last report if it didn't
                total += report["details"][detail]
                if total > high:
                    break
            since = str(days[n - length + 1][0])
            findings.append(Finding("slow_upload", f"slow_upload:{since}", report["time"], report["time"],
                                    "", report["computer"], {"since": since}))
        found = findings[-1]
        period = [i for i in range(n + 1) if str(days[i][0]) >= found.facts["since"]]
        more = sum(sent[i] > high for i in period)
        daily = median(sent[i] for i in period)
        reports = [e for i in period for e in days[i][1]]
        found.end, found.event_ids = reports[-1]["time"], [e["event_id"] for e in reports]
        found.facts |= {"high_days": more, "days": len(period), "daily": daily, "usual": middle, "outside": bool(where)}
        found.reason = (f"Sent more than usual{' ' + where if where else ''} on {more} of {len(period)} working days: "
                        f"about {megabytes(daily)} a day. Before that, about {megabytes(middle)}.")
    return findings
