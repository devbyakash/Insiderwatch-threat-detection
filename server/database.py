"""SQLite storage for computers and their events."""

import hashlib
import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from pydantic import TypeAdapter, ValidationError

from .alerts import group
from .config import OFFICE_TZ
from .events import Event, Name
from .rules import Finding

SCHEMA = """
CREATE TABLE IF NOT EXISTS computers (
    name       TEXT PRIMARY KEY,
    key_hash   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen  TEXT,
    active     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS events (
    computer    TEXT NOT NULL REFERENCES computers(name),
    event_id    TEXT NOT NULL,
    user        TEXT NOT NULL,
    time        TEXT NOT NULL,
    type        TEXT NOT NULL,
    details     TEXT NOT NULL,
    received_at TEXT NOT NULL,
    PRIMARY KEY (computer, event_id)
);
CREATE INDEX IF NOT EXISTS events_by_user_time ON events(user, time);
CREATE INDEX IF NOT EXISTS events_by_time ON events(time);
CREATE INDEX IF NOT EXISTS events_by_computer_time ON events(computer, time);
CREATE TABLE IF NOT EXISTS employees (
    user       TEXT PRIMARY KEY,
    department TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user       TEXT NOT NULL,
    start      TEXT NOT NULL,
    end        TEXT NOT NULL,
    score      INTEGER NOT NULL,
    level      TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS alerts_by_user ON alerts(user);
CREATE TABLE IF NOT EXISTS findings (
    user      TEXT NOT NULL,
    key       TEXT NOT NULL,
    alert_id  INTEGER NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    rule      TEXT NOT NULL,
    points    INTEGER NOT NULL,
    time      TEXT NOT NULL,
    end       TEXT NOT NULL,
    computer  TEXT NOT NULL,
    reason    TEXT NOT NULL,
    facts     TEXT NOT NULL,
    event_ids TEXT NOT NULL,
    PRIMARY KEY (user, key)
);
CREATE INDEX IF NOT EXISTS findings_by_alert ON findings(alert_id);
CREATE TABLE IF NOT EXISTS explanations (
    alert_id INTEGER PRIMARY KEY REFERENCES alerts(id) ON DELETE CASCADE,
    mark     TEXT NOT NULL,       -- Changes when the alert's facts change
    text     TEXT                 -- Empty if the model's text failed the checks
);
CREATE TABLE IF NOT EXISTS admin (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    expires_at TEXT NOT NULL
);
"""

# Added after the first version, so older databases need them too
NEWER_COLUMNS = [
    ("computers", "last_heartbeat", "TEXT"),
    ("alerts", "verdict", "TEXT"),            # The admin's answer: real or false
    ("alerts", "reviewed_at", "TEXT"),
    ("alerts", "reviewed_score", "INTEGER"),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def as_utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def hash_key(key: str) -> str:
    # Keys are long and random, so a plain SHA-256 is enough (unlike for passwords)
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")  # Allows reading while writing
            db.executescript(SCHEMA)
            for table, column, kind in NEWER_COLUMNS:
                if column not in {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """Save everything inside the block, or nothing if it fails."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    # --- Computers ---

    def add_computer(self, name: str) -> str:
        """Register a computer and return its key. Only a hash of the key is kept."""
        try:
            TypeAdapter(Name).validate_python(name)
        except ValidationError:
            raise ValueError("a computer name must have 1 to 100 normal characters") from None
        key = secrets.token_urlsafe(32)
        with self._transaction() as db:
            try:
                db.execute(
                    "INSERT INTO computers (name, key_hash, created_at) VALUES (?, ?, ?)",
                    (name, hash_key(key), now()),
                )
            except sqlite3.IntegrityError:
                raise ValueError(f"{name} already exists") from None
        return key

    def revoke_computer(self, name: str) -> None:
        with self._transaction() as db:
            if db.execute("UPDATE computers SET active = 0 WHERE name = ?", (name,)).rowcount == 0:
                raise ValueError(f"{name} doesn't exist")

    def computer_for_key(self, key: str) -> str | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT name FROM computers WHERE key_hash = ? AND active = 1", (hash_key(key),)
            ).fetchone()
        return row["name"] if row else None

    def mark_seen(self, name: str) -> None:
        with self._transaction() as db:
            moment = now()
            db.execute("UPDATE computers SET last_seen = ?, last_heartbeat = ? WHERE name = ?", (moment, moment, name))

    def computers(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT name, active, last_seen, last_heartbeat, "
                "(SELECT COUNT(*) FROM events WHERE computer = name) AS events "
                "FROM computers ORDER BY name"
            ).fetchall()
        return [dict(row) for row in rows]

    # --- Events ---

    def save_events(self, computer: str, events: list[Event]) -> int:
        """Save events and return how many were new. Repeats are ignored."""
        received = now()
        saved = 0
        with self._transaction() as db:
            for e in events:
                saved += db.execute(
                    "INSERT INTO events (computer, event_id, user, time, type, details, received_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (computer, event_id) DO NOTHING",
                    (computer, e.event_id, e.user, e.time, e.type, json.dumps(e.details), received),
                ).rowcount
            db.execute("UPDATE computers SET last_seen = ? WHERE name = ?", (received, computer))
        return saved

    def recent_events(self, limit: int = 20) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM events ORDER BY time DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(row), "details": json.loads(row["details"])} for row in rows]

    # --- Employees ---

    def set_employee(self, user: str, department: str) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO employees VALUES (?, ?) ON CONFLICT (user) DO UPDATE SET department = excluded.department",
                (user, department))

    def department(self, user: str) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT department FROM employees WHERE user = ?", (user,)).fetchone()
        return row["department"] if row else None

    def departments(self) -> dict[str, str]:
        with self._connect() as db:
            return {row["user"]: row["department"] for row in db.execute("SELECT * FROM employees")}

    # --- Reading for the detector ---

    def users_with_new_events(self, after: int) -> tuple[int, dict[str, str]]:
        """The newest row, and each person with events after the given row, with the earliest time among them."""
        """Who has events stored after row number `after`, and the newest row number."""
        with self._connect() as db:
            newest = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM events").fetchone()[0]
            rows = db.execute("SELECT user, MIN(time) AS first FROM events WHERE rowid > ? AND rowid <= ? GROUP BY user",
                              (after, newest))
            return newest, {row["user"]: row["first"] for row in rows}

    def events_of(self, user: str, since: datetime | None = None) -> list[dict]:
        """All events of one person, or only those from a moment onward."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT event_id, computer, user, time, type, details FROM events WHERE user = ? AND time >= ? ORDER BY time",
                (user, as_utc(since) if since else "")).fetchall()
        return [{**dict(row), "details": json.loads(row["details"])} for row in rows]

    def computers_with_heartbeat(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT name, last_seen FROM computers WHERE active = 1 AND last_heartbeat IS NOT NULL ORDER BY name")
            return [dict(row) for row in rows]

    def logged_in(self, computer: str) -> dict[str, str]:
        """People whose latest activity in the computer's last 24 hours isn't a logout, with its time."""
        with self._connect() as db:
            newest = db.execute("SELECT MAX(time) FROM events WHERE computer = ?", (computer,)).fetchone()[0]
            if newest is None:
                return {}
            since = as_utc(datetime.fromisoformat(newest) - timedelta(hours=24))
            rows = db.execute(
                "SELECT user, type, time FROM events WHERE computer = ? AND time >= ? "
                "AND type NOT IN ('login_failed', 'network_usage') ORDER BY time, rowid", (computer, since))
            latest = {row["user"]: row for row in rows}
        return {user: row["time"] for user, row in latest.items() if row["type"] != "logout"}

    # --- Findings and alerts ---

    def save_findings(self, user: str, findings: list[Finding], replace: set[str]) -> None:
        """Store findings and rebuild this person's alerts. An alert keeps its number when it grows.

        `replace` names the rules that were checked again. Findings of other rules are kept.
        """
        with self._transaction() as db:
            stored = [self._read_finding(row) for row in db.execute("SELECT * FROM findings WHERE user = ?", (user,))]
            kept = [f for f in stored if f.rule not in replace]
            known = {f.key for f in kept}
            wanted = kept + [f for f in findings if f.key not in known]
            order = lambda f: f.key
            if sorted(wanted, key=order) == sorted(stored, key=order):
                return

            old = [dict(row) for row in db.execute("SELECT * FROM alerts WHERE user = ? ORDER BY start", (user,))]
            db.execute("DELETE FROM findings WHERE user = ?", (user,))
            for alert in group(wanted):
                start, end = as_utc(alert.start), as_utc(alert.end)
                same = next((a for a in old if a["start"] <= end and start <= a["end"]), None)
                if same:
                    old.remove(same)
                    alert_id = same["id"]
                    db.execute("UPDATE alerts SET start = ?, end = ?, score = ?, level = ? WHERE id = ?",
                               (start, end, alert.score, alert.level, alert_id))
                else:
                    alert_id = db.execute(
                        "INSERT INTO alerts (user, start, end, score, level, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (user, start, end, alert.score, alert.level, now())).lastrowid
                db.executemany("INSERT INTO findings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                    (user, f.key, alert_id, f.rule, f.points, as_utc(f.time), as_utc(f.end), f.computer,
                     f.reason, json.dumps(f.facts), json.dumps(f.event_ids)) for f in alert.findings])
            db.executemany("DELETE FROM alerts WHERE id = ?", [(a["id"],) for a in old])

    @staticmethod
    def _read_finding(row: sqlite3.Row) -> Finding:
        local = lambda text: datetime.fromisoformat(text).astimezone(OFFICE_TZ)
        return Finding(row["rule"], row["key"], local(row["time"]), local(row["end"]), row["reason"],
                       row["computer"], json.loads(row["facts"]), json.loads(row["event_ids"]), row["points"])

    def alerts(self, levels: tuple[str, ...] = ("Low", "Medium", "High"), limit: int = 1000) -> list[dict]:
        """Newest alerts first, without their findings."""
        with self._connect() as db:
            marks = ",".join("?" * len(levels))
            rows = db.execute(
                f"SELECT * FROM alerts WHERE level IN ({marks}) ORDER BY end DESC, id DESC LIMIT ?", (*levels, limit))
            return [dict(row) for row in rows]

    def alert(self, alert_id: int) -> dict | None:
        """One alert with its findings, oldest first."""
        with self._connect() as db:
            row = db.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone()
            if row is None:
                return None
            found = db.execute("SELECT * FROM findings WHERE alert_id = ? ORDER BY time, rule", (alert_id,))
            return {**dict(row), "findings": [self._read_finding(f) for f in found]}

    def explanation(self, alert_id: int, mark: str) -> dict | None:
        """What the model wrote about these exact facts."""
        with self._connect() as db:
            row = db.execute("SELECT text FROM explanations WHERE alert_id = ? AND mark = ?", (alert_id, mark)).fetchone()
        return dict(row) if row else None

    def save_explanation(self, alert_id: int, mark: str, text: str | None) -> None:
        with self._transaction() as db:   # The alert may have disappeared while the model was writing
            db.execute("INSERT INTO explanations SELECT id, ?2, ?3 FROM alerts WHERE id = ?1 "
                       "ON CONFLICT (alert_id) DO UPDATE SET mark = excluded.mark, text = excluded.text",
                       (alert_id, mark, text))

    # --- For the dashboard ---

    def alert_list(self, user: str | None = None, alert_id: int | None = None) -> list[dict]:
        """All alerts, newest first, with their rules and whether they still need a look.

        A reviewed alert opens again if it has gained points since.
        """
        with self._connect() as db:
            rows = db.execute(
                "SELECT a.*, e.department, (SELECT json_group_array(rule) FROM "
                "(SELECT rule FROM findings WHERE alert_id = a.id ORDER BY time, rule)) AS rules "
                "FROM alerts a LEFT JOIN employees e ON e.user = a.user "
                "WHERE (?1 IS NULL OR a.user = ?1) AND (?2 IS NULL OR a.id = ?2) ORDER BY a.end DESC, a.id DESC",
                (user, alert_id)).fetchall()
        return [{**dict(row), "rules": list(dict.fromkeys(json.loads(row["rules"]))),
                 "open": row["verdict"] is None or row["score"] > row["reviewed_score"]} for row in rows]

    def review_alert(self, alert_id: int, verdict: str | None) -> bool:
        with self._transaction() as db:
            return db.execute(
                "UPDATE alerts SET verdict = ?1, reviewed_at = iif(?1 IS NULL, NULL, ?2), "
                "reviewed_score = iif(?1 IS NULL, NULL, score) WHERE id = ?3", (verdict, now(), alert_id)).rowcount == 1

    def findings_of(self, user: str) -> list[Finding]:
        with self._connect() as db:
            return [self._read_finding(row) for row in db.execute("SELECT * FROM findings WHERE user = ?", (user,))]

    def findings_between(self, start: datetime, end: datetime) -> list[dict]:
        """Who had which sign in a period."""
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT user, rule FROM findings WHERE time < ? AND end >= ? ORDER BY time",
                                                    (as_utc(end), as_utc(start)))]

    def findings_that_count(self, user: str | None = None) -> dict[str, list[Finding]]:
        """Each person's findings, without alerts the admin called false (unless they gained points since)."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT f.* FROM findings f JOIN alerts a ON a.id = f.alert_id WHERE (?1 IS NULL OR f.user = ?1) "
                "AND (a.verdict IS NOT 'false' OR a.score > a.reviewed_score) ORDER BY f.time", (user,))
            found: dict[str, list[Finding]] = {}
            for row in rows:
                found.setdefault(row["user"], []).append(self._read_finding(row))
            return found

    def users(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT u.user, e.department, u.last_active FROM "
                "(SELECT user, MAX(time) AS last_active FROM events GROUP BY user) u "
                "LEFT JOIN employees e ON e.user = u.user ORDER BY u.user")
            return [dict(row) for row in rows]

    def events_between(self, user: str, start: datetime, end: datetime) -> list[dict]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT event_id, computer, user, time, type, details FROM events "
                "WHERE user = ? AND time >= ? AND time < ? ORDER BY time, event_id", (user, as_utc(start), as_utc(end)))
            return [{**dict(row), "details": json.loads(row["details"])} for row in rows]

    def totals_by_user(self, start: datetime, end: datetime) -> list[dict]:
        """What each person did in a period, one row for each kind of event."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT user, type, COUNT(*) AS count, SUM(json_extract(details, '$.bytes_sent')) AS sent, "
                "SUM(json_extract(details, '$.outside_bytes')) AS outside, SUM(json_extract(details, '$.size_bytes')) AS copied, "
                "SUM(json_extract(details, '$.sensitive')) AS sensitive "
                "FROM events WHERE time >= ? AND time < ? GROUP BY user, type", (as_utc(start), as_utc(end)))
            return [{k: row[k] or 0 for k in row.keys()} for row in rows]

    def count_events(self, start: datetime, end: datetime) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM events WHERE time >= ? AND time < ?",
                              (as_utc(start), as_utc(end))).fetchone()[0]

    def newest_event_time(self) -> str | None:
        with self._connect() as db:
            return db.execute("SELECT MAX(time) FROM events").fetchone()[0]

    # --- Admin password and sessions ---

    def set_password_hash(self, password_hash: str) -> None:
        """Change the password and log everyone out."""
        with self._transaction() as db:
            db.execute("INSERT INTO admin VALUES (1, ?) ON CONFLICT (id) DO UPDATE "
                       "SET password_hash = excluded.password_hash", (password_hash,))
            db.execute("DELETE FROM sessions")

    def password_hash(self) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT password_hash FROM admin").fetchone()
        return row["password_hash"] if row else None

    def new_session(self, length: timedelta) -> str:
        """Create a session and return its token. Only a hash of the token is kept."""
        token = secrets.token_urlsafe(32)
        with self._transaction() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now(),))
            db.execute("INSERT INTO sessions VALUES (?, ?)",
                       (hash_key(token), as_utc(datetime.now(timezone.utc) + length)))
        return token

    def session_is_valid(self, token: str) -> bool:
        with self._connect() as db:
            return db.execute("SELECT 1 FROM sessions WHERE token_hash = ? AND expires_at > ?",
                              (hash_key(token), now())).fetchone() is not None

    def end_session(self, token: str) -> None:
        with self._transaction() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_key(token),))
