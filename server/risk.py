"""How each person's risk changes over time. Only for display: it never creates or changes an alert.

Every sign adds its points on the day it appears. After that, they halve every 7 days, so
several signs close together build up, and old ones fade.
"""

from datetime import date, timedelta
from typing import Iterable

from .rules import Finding

HALF_LIFE = 7                          # Days
COMPARED_WITH = 7                      # The trend compares today with this many days ago
CLEAR_CHANGE = 10                      # A smaller change is "steady"
ALMOST_NOTHING = 5


def risk_on(findings: Iterable[Finding], day: date) -> float:
    strongest: dict[tuple[str, date], float] = {}
    for f in findings:
        first, last = f.time.date(), f.end.date()
        if first > day:
            continue
        # A sign that goes on for days, such as slow theft, only starts to fade when it stops
        points = f.points * 0.5 ** (max((day - last).days, 0) / HALF_LIFE)
        key = f.rule, first            # The same sign counts once a day, like in an alert
        strongest[key] = max(strongest.get(key, 0), points)
    return sum(strongest.values())


def trend_of(findings: list[Finding], today: date) -> dict:
    now, before = risk_on(findings, today), risk_on(findings, today - timedelta(days=COMPARED_WITH))
    if max(now, before) < ALMOST_NOTHING:
        trend = "none"
    elif abs(now - before) < CLEAR_CHANGE:
        trend = "steady"
    else:
        trend = "rising" if now > before else "falling"
    return {"now": round(now), "before": round(before), "trend": trend}


def risk_history(findings: list[Finding], today: date, days: int) -> list[dict]:
    return [{"day": str(day), "risk": round(risk_on(findings, day), 1)}
            for day in (today - timedelta(days=n) for n in reversed(range(days)))]
