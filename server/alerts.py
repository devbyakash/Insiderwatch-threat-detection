"""Joins related findings into one alert and gives it a level."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from .rules import Finding

MEDIUM, HIGH = 30, 60
RELATED = timedelta(hours=24)      # Points add up within 24 hours
LONGEST = timedelta(days=7)        # After a week, a new alert starts


@dataclass
class Alert:
    findings: list[Finding]

    @property
    def start(self) -> datetime:
        return self.findings[0].time

    @property
    def end(self) -> datetime:
        return max(f.end for f in self.findings)

    @property
    def score(self) -> int:
        """The most points within any 24 hours. The same rule counts only once."""
        best = 0
        for first in self.findings:
            points: dict[str, int] = {}
            for f in self.findings:
                if first.time <= f.time <= first.time + RELATED:
                    points[f.rule] = max(points.get(f.rule, 0), f.points)
            best = max(best, sum(points.values()))
        return best

    @property
    def level(self) -> str:
        return level_for(self.score)


def level_for(score: int) -> str:
    return "High" if score >= HIGH else "Medium" if score >= MEDIUM else "Low"


def group(findings: list[Finding]) -> list[Alert]:
    """Findings about one person belong together until 24 quiet hours have passed."""
    alerts: list[Alert] = []
    for finding in sorted(findings, key=lambda f: (f.time, f.rule)):
        last = alerts[-1] if alerts else None
        if last and finding.time - last.end <= RELATED and finding.time - last.start <= LONGEST:
            last.findings.append(finding)
        else:
            alerts.append(Alert([finding]))
    return alerts
