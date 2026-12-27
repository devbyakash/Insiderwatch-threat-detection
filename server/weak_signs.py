"""Joins small signs that are spread over many days.

Points only add up within 24 hours, so someone who does one odd thing at a time stays Low.
This looks at the Low alerts of two weeks together.
"""

from datetime import timedelta
from typing import Iterable

from .alerts import group
from .rules import RULES, Finding

PERIOD = timedelta(days=14)
MIN_SIGNS = 3                          # Different kinds of signs, each on another day


def find_weak_signs(findings: Iterable[Finding]) -> list[Finding]:
    """Give it everything else that was found for one person."""
    low = sorted((f for alert in group(list(findings)) if alert.level == "Low" for f in alert.findings),
                 key=lambda f: (f.time, f.rule))
    found, waiting = [], []
    for sign in low:
        waiting = [f for f in waiting if sign.time - f.time <= PERIOD] + [sign]
        kinds = {f.rule: f for f in waiting}   # The newest of each kind
        if min(len(kinds), len({f.time.date() for f in waiting})) < MIN_SIGNS:
            continue
        signs = sorted(kinds.values(), key=lambda f: f.time)
        listed = ", ".join(f"{RULES[f.rule].title.lower().replace('usb', 'USB')} ({f.time:%d %b})" for f in signs)
        found.append(Finding(
            "weak_signs", f"weak_signs:{sign.time.date()}", sign.time, sign.end,
            f"{len(signs)} different small signs within {(sign.time.date() - signs[0].time.date()).days + 1} days: {listed}.",
            sign.computer, {"signs": [f.rule for f in signs]}, list(dict.fromkeys(e for f in waiting for e in f.event_ids))))
        waiting = []                   # A new warning needs new signs
    return found


def with_weak_signs(findings: list[Finding]) -> list[Finding]:
    return findings + find_weak_signs(findings)
