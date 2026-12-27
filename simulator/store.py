"""The simulator's own files: settings, computer keys and answer keys."""

import json
import os
from datetime import date
from pathlib import Path

from server.database import Database

from .activity import Company


class SimError(Exception):
    """A problem the user can fix. Shown without a traceback."""


class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _read(self, name: str, default):
        path = self.folder / name
        return json.loads(path.read_text("utf-8")) if path.exists() else default

    def _write(self, name: str, data) -> None:
        temporary = self.folder / (name + ".tmp")  # A crash can't leave half a file
        temporary.write_text(json.dumps(data, indent=1), "utf-8")
        os.replace(temporary, self.folder / name)

    def settings(self) -> tuple[int, date] | None:
        saved = self._read("settings.json", None)
        return (saved["seed"], date.fromisoformat(saved["last_day"])) if saved else None

    def lifelike(self) -> bool:
        """Folders from before this setting don't have it, and stay as they are."""
        return self._read("settings.json", {}).get("lifelike", False)

    def save_settings(self, seed: int, last_day: date, lifelike: bool = False) -> None:
        self._write("settings.json", {"seed": seed, "last_day": str(last_day)} | ({"lifelike": True} if lifelike else {}))

    def save_answer_key(self, key: dict) -> Path:
        self._write("answer_key.json", key)
        return self.folder / "answer_key.json"

    def add_live_incident(self, incident: dict) -> None:
        self._write("answer_key_live.json", self._read("answer_key_live.json", []) + [incident])

    def register_computers(self, company: Company, database: Database) -> dict[str, str]:
        """Tell the server about all 20 employees and computers, and return the keys."""
        for person in company.people:
            if database.department(person.name) != person.department:
                database.set_employee(person.name, person.department)
        keys = self._read("keys.json", {})
        for person in company.people:
            name = person.computer
            if name in keys and database.computer_for_key(keys[name]) == name:
                continue
            try:
                keys[name] = database.add_computer(name)
            except ValueError:
                raise SimError(
                    f"The server already knows {name}, but its key isn't in {self.folder}. "
                    "Use the matching sim_data folder, or start with a new database.") from None
            self._write("keys.json", keys)
        return keys
