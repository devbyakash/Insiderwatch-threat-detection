"""Puts an alert's signs in order, to show how a possible attack went. Only for display: it never
creates or changes an alert.

An attack usually goes: get in, collect files, take them out, disappear. A chain needs at least two
unusual signs from different steps, in that order and within 24 hours. Ordinary actions that fit in
between, such as opening sensitive files during an odd login, are shown but don't count as a sign.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .rules import (
    MIN_OUTSIDE, PACKERS, Finding, file_department, in_office_time, megabytes, outside_of,
)

WITHIN = timedelta(hours=24)
LONGEST_VISIT = timedelta(hours=8)     # If nobody logs out
BEFORE_LOGIN = timedelta(minutes=15)   # Wrong passwords this close before an odd login belong to it
# These are often harmless, so they only belong to a chain if its next step follows soon
NEXT_WITHIN = {"passwords": timedelta(hours=1), "packed": timedelta(hours=2)}
MIN_SENSITIVE_FILES = 3
MIN_SIGNS = 2

# The order in an attack. Files can leave in two ways, in any order
ORDER = {"passwords": 0, "login": 1, "files": 2, "packed": 3, "usb": 4, "sent": 4, "silent": 5}


@dataclass(frozen=True)
class Step:
    kind: str
    time: datetime
    text: str
    signs: int                         # 0 means it isn't unusual by itself


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def find_chain(findings: list[Finding], events: list[dict]) -> dict | None:
    """The clearest chain in one alert, or None. Give it all events of that person."""
    if len(findings) < MIN_SIGNS:
        return None
    first = min(f.time for f in findings) - WITHIN
    last = max(f.end for f in findings) + WITHIN
    near = in_office_time(e for e in events if first <= datetime.fromisoformat(e["time"]) <= last)
    steps = best_order(steps_of(findings, near))
    if steps is None:
        return None
    return {"title": title_of({s.kind for s in steps}),
            "steps": [{"kind": s.kind, "time": s.time.isoformat(timespec="seconds"), "text": s.text,
                       "unusual": s.signs > 0} for s in steps]}


def title_of(kinds: set[str]) -> str:
    if {"passwords", "login"} <= kinds:
        return "Possible stolen account"
    if kinds & {"usb", "sent"}:
        return "Possible data theft"
    return "Possible snooping"


def best_order(steps: list[Step]) -> list[Step] | None:
    """The steps within 24 hours that fit the order of an attack, with the most signs."""
    steps = sorted(steps, key=lambda s: (s.time, ORDER[s.kind]))
    best: tuple[Step, ...] = ()

    def worth(chain: tuple[Step, ...]) -> tuple[int, int]:
        return sum(s.signs for s in chain), len(chain)

    for n, start in enumerate(steps):
        ending: list[tuple[Step, ...]] = []     # The best chain that ends with each later step
        for step in steps[n:]:
            if step.time - start.time > WITHIN:
                break
            before = [c for c in ending if follows(step, c)]
            ending.append((*max(before, key=worth, default=()), step))
        best = max([best, *(c for c in ending if c[-1].kind not in NEXT_WITHIN)], key=worth)
    return list(best) if sum(s.signs for s in best) >= MIN_SIGNS and len({ORDER[s.kind] for s in best}) > 1 else None


def follows(step: Step, chain: tuple[Step, ...]) -> bool:
    last = chain[-1]
    if last.kind in NEXT_WITHIN and step.time - last.time > NEXT_WITHIN[last.kind]:
        return False
    if {last.kind, step.kind} == {"usb", "sent"}:
        return step.kind not in {s.kind for s in chain}
    return ORDER[last.kind] < ORDER[step.kind]


def steps_of(findings: list[Finding], events: list[dict]) -> list[Step]:
    by_id = {e["event_id"]: e for e in events}
    steps: list[Step] = []
    visits: dict[tuple[datetime, str], list[str]] = {}   # Odd logins, and what was odd about each

    for f in findings:
        own = [by_id[i] for i in f.event_ids if i in by_id]
        if f.rule == "failed_logins" and own:
            steps.append(Step("passwords", own[0]["time"], plural(len(own), "wrong password"), 1))
        elif f.rule == "unusual_hours":
            for e in (e for e in own if e["type"] == "login"):
                visits.setdefault((e["time"], e["computer"]), []).append("at an unusual time")
        elif f.rule == "different_computer":
            started = {}
            for e in own:
                started.setdefault(e["computer"], e["time"])
            for computer, time in started.items():
                visits.setdefault((time, computer), []).append(f"on {computer}, which they hadn't used before")
        elif f.rule == "day_off":
            for e in own:
                if e["type"] == "login":
                    visits.setdefault((e["time"], e["computer"]), []).append("on a day they rarely work")
        elif f.rule == "quick_files" and own:
            steps.append(Step("files", own[0]["time"], f"Opened {len(own)} sensitive files within minutes", 1))
        elif f.rule == "new_program":
            steps.append(Step("sent", f.time, "Sent much data outside the company after starting a new program", 1))
        elif f.rule == "sent_in_parts":
            steps.append(Step("sent", f.time, "Sent much data outside the company on several days", 1))
        elif f.rule == "packed_copy":
            files = [e for e in own if e["type"] == "file_opened"]
            copies = [e for e in own if e["type"] == "usb_copy"]
            if files and copies:
                steps.append(Step("files", files[0]["time"], f"Opened {plural(len(files), 'sensitive file')} before packing", 0))
                steps.append(Step("usb", copies[0]["time"], f"Copied {plural(len(copies), 'file')} to USB after packing", 1))
        elif f.rule == "copied_in_parts":
            steps.append(Step("usb", f.time, f"Copied files to USB for several days ({len(own)} in all)", 1))
        elif f.rule == "outside_role":
            files = [e for e in own if e["type"] == "file_opened"]
            if files:
                owners = sorted({file_department(e["details"]["path"]) for e in files})
                steps.append(Step("files", files[0]["time"],
                                  f"Opened {plural(len(files), 'sensitive file')} of {' and '.join(owners)}", 1))
        elif f.rule == "many_files":
            steps.append(Step("files", f.time, f"Opened far more files than usual ({len(own)} that day)", 1))
        elif f.rule in ("new_usb", "big_usb_copy", "rare_usb"):
            copies = [e for e in own if e["type"] == "usb_copy"]
            if copies:                 # A drive that was only plugged in took nothing
                size = megabytes(sum(e["details"]["size_bytes"] for e in copies))
                drive = {"new_usb": "a new USB drive", "rare_usb": "a USB drive they rarely use"}.get(f.rule, "their usual USB drive")
                steps.append(Step("usb", copies[0]["time"], f"Copied {plural(len(copies), 'file')} to {drive} ({size})", 1))
        elif f.rule == "much_sent":
            outside = outside_of(own)
            if outside is None:
                steps.append(Step("sent", f.time, "Sent far more data than usual", 1))
            elif outside >= MIN_OUTSIDE:   # Otherwise it went to the company's own services
                steps.append(Step("sent", f.time, f"Sent {megabytes(outside)} outside the company that day", 1))
        elif f.rule == "computer_silent":
            steps.append(Step("silent", f.time, "The computer stopped reporting", 1))

    for (start, computer), odd in visits.items():
        steps.append(Step("login", start, "Logged in " + " and ".join(odd), len(odd)))
        here = [e for e in events if e["computer"] == computer]
        end = next((e["time"] for e in here if e["type"] == "logout" and e["time"] > start), start + LONGEST_VISIT)
        files = [e for e in here if e["type"] == "file_opened" and e["details"].get("sensitive")
                 and start <= e["time"] <= min(end, start + LONGEST_VISIT)]
        if len(files) >= MIN_SENSITIVE_FILES:
            steps.append(Step("files", files[0]["time"], f"Opened {plural(len(files), 'sensitive file')}", 0))
        wrong = [e for e in here if e["type"] == "login_failed" and start - BEFORE_LOGIN <= e["time"] <= start]
        if wrong:
            steps.append(Step("passwords", wrong[0]["time"], plural(len(wrong), "wrong password"), 0))
    steps += [Step("packed", e["time"], f"Packed files with {e['details']['program']}", 0) for e in events
              if e["type"] == "program_started" and e["details"]["program"].lower() in PACKERS]
    return steps
