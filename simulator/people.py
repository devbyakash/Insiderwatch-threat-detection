"""The 20 employees (IDs, never real names), their jobs and their personal habits."""

from dataclasses import dataclass
from datetime import date
from random import Random

ORDINARY, SENSITIVE = 0, 1
FOLDERS = {
    "Development": (["projects", "docs", "designs"], ["source_code", "api_keys"]),
    "HR": (["policies", "recruitment", "training"], ["salaries", "reviews"]),
    "Finance": (["invoices", "budgets", "reports"], ["bank_details", "payroll"]),
    "Sales": (["leads", "presentations", "quotes"], ["contracts", "customer_list"]),
    "IT": (["manuals", "tickets", "inventory"], ["server_passwords", "network_maps"]),
}


@dataclass(frozen=True)
class Role:
    code: str
    files: float          # Usual files opened per day
    sensitive: float      # Share of those that are sensitive
    upload_mb: float      # Usual data sent per day
    usb: float            # Chance that someone in this job has their own USB drive
    programs: tuple[str, ...]


ROLES = {
    "Development": Role("DEV", 40, 0.25, 180, 0.5, ("code.exe", "chrome.exe", "git.exe", "python.exe", "slack.exe", "7z.exe")),
    "HR": Role("HR", 22, 0.30, 50, 0.4, ("winword.exe", "excel.exe", "outlook.exe", "chrome.exe", "teams.exe")),
    "Finance": Role("FIN", 30, 0.35, 60, 0.4, ("excel.exe", "outlook.exe", "chrome.exe", "sap.exe", "acrobat.exe")),
    "Sales": Role("SAL", 18, 0.20, 140, 0.6, ("powerpnt.exe", "outlook.exe", "chrome.exe", "teams.exe", "zoom.exe")),
    "IT": Role("IT", 25, 0.30, 220, 1.0, ("powershell.exe", "mstsc.exe", "chrome.exe", "putty.exe", "7z.exe")),
}

STAFF = {
    "Development": ["EMP001", "EMP002", "EMP003", "EMP004", "EMP005"],
    "HR": ["EMP006", "EMP007", "EMP008"],
    "Finance": ["EMP009", "EMP010", "EMP011", "EMP012"],
    "Sales": ["EMP013", "EMP014", "EMP015", "EMP016", "EMP017"],
    "IT": ["EMP018", "EMP019", "EMP020"],
}
NIGHT_SHIFT = "EMP019"  # For this person, being at work at 2 AM is completely normal

USB_MODELS = ("SanDisk 32GB", "SanDisk 64GB", "Kingston 64GB", "HP 32GB", "Samsung 128GB", "Seagate 1TB", "WD 1TB")
HOLIDAYS = {(1, 1), (1, 26), (5, 1), (8, 15), (10, 2), (12, 25)}


@dataclass(frozen=True)
class Usb:
    device_id: str
    name: str


@dataclass(frozen=True)
class Person:
    name: str
    department: str
    computer: str
    start_hour: float
    start_spread: float
    work_hours: float
    files: float
    sensitive: float
    upload_mb: float
    late_chance: float
    weekend_chance: float
    usb: Usb | None
    usb_chance: float
    outside_share: float  # Usual share of sent data that goes to sites outside the company

    @property
    def role(self) -> Role:
        return ROLES[self.department]

    @property
    def night_shift(self) -> bool:
        return self.name == NIGHT_SHIFT


def new_usb(rng: Random) -> Usb:
    return Usb(f"USB-{rng.getrandbits(32):08X}", rng.choice(USB_MODELS))


def hire_everyone(seed: int) -> list[Person]:
    """Create the employees. The same seed always gives the same people."""
    people = []
    for department, names in STAFF.items():
        role = ROLES[department]
        for number, name in enumerate(names, 1):
            rng = Random(f"{seed}|person|{name}")
            night = name == NIGHT_SHIFT
            people.append(Person(
                name=name,
                department=department,
                computer=f"{role.code}-PC{number}",
                start_hour=22.0 if night else rng.uniform(8.2, 10.3),
                start_spread=rng.uniform(0.15, 0.6),
                work_hours=rng.uniform(7.8, 9.5),
                files=role.files * rng.uniform(0.6, 1.5),
                sensitive=role.sensitive * rng.uniform(0.6, 1.4),
                upload_mb=role.upload_mb * rng.uniform(0.6, 1.6),
                late_chance=rng.uniform(0.01, 0.12),
                weekend_chance=rng.choice([0.0, 0.0, 0.03, 0.08]),
                usb=new_usb(rng) if rng.random() < role.usb else None,
                usb_chance=rng.uniform(0.08, 0.35),
                outside_share=rng.uniform(0.02, 0.12),
            ))
    return people


def works_on(seed: int, person: Person, day: date, office_open: bool = False) -> bool:
    """Weekends, holidays, sick days and weeks of leave.

    office_open makes a weekend or holiday an ordinary working day.
    """
    rng = Random(f"{seed}|attendance|{person.name}|{day}")
    if day.weekday() >= 5 and not office_open:
        return rng.random() < person.weekend_chance
    week = day.isocalendar()
    on_leave = Random(f"{seed}|leave|{person.name}|{week.year}-{week.week}").random() < 0.04
    holiday = (day.month, day.day) in HOLIDAYS and not office_open
    return not holiday and not on_leave and rng.random() > 0.02
