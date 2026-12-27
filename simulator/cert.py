"""Tests InsiderWatch on the CERT Insider Threat dataset, releases 4.2 and 5.2 (Carnegie Mellon University).

    python -m simulator.cert convert DATASET_FOLDER
    python -m simulator.cert score DATASET_FOLDER [--vortex PATH_TO_VORTEX] [--half practice|final] [--save FILE]

Add --release 5.2 to both for that release. The rest of this text is about 4.2, and 5.2 is described at the end.

The people and the attacks were made by others. These rules were written before the first result was seen:

- Logon and logoff become login and logout. A drive that is connected becomes usb_connected. The dataset doesn't
  say which drive it is, so everyone has one drive: only their first use of any drive is new.
- A row in file.csv is a file copied to a removable drive, so it becomes usb_copy. Its size isn't known, and
  whether it's sensitive isn't known either.
- An email becomes network_usage with its size, counted as sent outside if anyone outside the company gets it.
- Web visits are left out. InsiderWatch has no such event, and the dataset doesn't say how much was sent.
- InsiderWatch is made for about 20 people, so the 1,000 users are divided at random into 50 teams of 20.
- The first 45 days are for learning, as in the simulator. All later days count.
- An attack is caught if a Medium or High alert contains one of its events. The answers list when a thief's drive was
  connected but not always the files, so files copied while it was connected belong to the attack too.

Added after the first result, because the answers leave out the first nights of many attacks: "in time" also counts an
attack if the person got a Medium or High alert at any moment from 14 days before its listed start until its end.
That's easier, also by chance, so compare it with the random flags.

After the first result InsiderWatch was changed, using only the teams with an even number ("practice"). The teams with an
odd number ("final") are for testing that change once.

Release 5.2 has 2,000 users (100 teams) and 99 attacks, and was never used to change anything. Its files have more columns.
These rules were also written before its first result:

- file.csv also has files that were opened. A file written or copied to a removable drive becomes usb_copy, and an opened one becomes
  file_opened, not sensitive because that isn't known. Deleting a file is left out.
- email.csv also has emails that were received or read. Only sent ones count. The size includes the attachments.
- Everything else is the same as for 4.2, and all 100 teams count.
"""

import argparse
import csv
import json
import pickle
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from types import SimpleNamespace

from server.alerts import MEDIUM, group
from server.model import Model, person_days
from server.rules import OFFICE_TZ
from server.slow_theft import analyse_all
from server.weak_signs import with_weak_signs

from .score import _mark, fingerprint

COMPANY = "@dtaa.com"
TEAM, LEARNING_DAYS = 20, 45
EARLY = timedelta(days=14)
STORIES = {"1": "wikileaks_at_night", "2": "leaving_with_data", "3": "angry_admin", "4": "searches_colleagues"}
TEAMS_IN = {"4.2": "teams", "5.2": "teams-5.2"}       # The folder with the converted teams


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%m/%d/%Y %H:%M:%S")


def convert_row(kind: str, row: dict) -> dict | None:
    """One row of the dataset as an InsiderWatch event, or None if there is nothing like it."""
    if kind == "logon":
        what, details = ("login" if row["activity"] == "Logon" else "logout"), {}
    elif kind == "device":
        if row["activity"] != "Connect":
            return None
        what, details = "usb_connected", {"device_id": f"{row['user']}-drive", "device_name": "Removable drive"}
    elif kind == "file":
        if row.get("activity") == "File Delete":
            return None
        if row.get("to_removable_media", "True") != "True":
            if row["activity"] != "File Open":
                return None
            return _event(kind, row, "file_opened", {"path": row["filename"], "sensitive": False})
        what, details = "usb_copy", {"device_id": f"{row['user']}-drive", "path": row["filename"], "size_bytes": 0}
    else:
        if row.get("activity", "Send") != "Send":
            return None
        people = [a.strip().lower() for part in (row["to"], row["cc"], row["bcc"]) for a in (part or "").split(";") if a.strip()]
        size = int(row["size"])
        what, details = "network_usage", {
            "bytes_sent": size, "outside_bytes": size if any(not a.endswith(COMPANY) for a in people) else 0}
    return _event(kind, row, what, details)


def _event(kind: str, row: dict, what: str, details: dict) -> dict:
    return {"event_id": f"{kind}-{row['id']}",        # IDs may repeat between the files
            "computer": row["pc"], "user": row["user"], "type": what, "details": details,
            "time": _time(row["date"]).strftime("%Y-%m-%dT%H:%M:%S+05:30")}


def divide(users: list[str]) -> list[list[str]]:
    """Teams of 20, at random but always the same."""
    users = sorted(users)
    random.Random(42).shuffle(users)
    return [users[n:n + TEAM] for n in range(0, len(users), TEAM)]


def read_attacks(folder: Path, release: str = "4.2") -> list[dict]:
    """The attacks in one release, with the IDs of their rows."""
    attacks = []
    with open(folder / "answers" / "insiders.csv", newline="") as file:
        for row in csv.DictReader(file):
            if row["dataset"] != release:
                continue
            with open(folder / "answers" / f"r{release}-{row['scenario']}" / row["details"], newline="", encoding="utf-8") as details:
                parts = list(csv.reader(details))
            attacks.append({
                "story": STORIES[row["scenario"]], "user": row["user"], "is_attack": True, "period": "test",
                "start": _time(row["start"]), "end": _time(row["end"]), "event_ids": [f"{p[0]}-{p[1]}" for p in parts],
                "connected": [_time(p[2]) for p in parts if p[0] == "device" and p[-1] == "Connect" and p[3] == row["user"]]})
    return attacks


def _rows(folder: Path, release: str):
    for kind in ("logon", "device", "file", "email"):
        with open(folder / f"r{release}" / f"{kind}.csv", newline="", encoding="utf-8") as file:
            for row in csv.DictReader(file):
                yield kind, row


def convert(folder: Path, release: str = "4.2") -> None:
    """Writes one file per team. Never keeps more than one team in memory."""
    out = folder / TEAMS_IN[release]
    out.mkdir(exist_ok=True)
    teams = divide(list({row["user"] for _, row in _rows(folder, release)}))
    number = {user: n for n, team in enumerate(teams) for user in team}
    unplugged, counts = defaultdict(list), Counter()
    parts = [open(out / f"{n:02}.jsonl", "w", encoding="utf-8") for n in range(len(teams))]
    for kind, row in _rows(folder, release):
        if kind == "device" and row["activity"] == "Disconnect":
            unplugged[row["user"]].append(_time(row["date"]))
        if event := convert_row(kind, row):
            parts[number[row["user"]]].write(json.dumps(event) + "\n")
            counts[event["type"]] += 1
    for part in parts:
        part.close()
    attacks = {a["user"]: a for a in read_attacks(folder, release)}
    for n, team in enumerate(teams):
        events = defaultdict(list)
        with open(out / f"{n:02}.jsonl", encoding="utf-8") as file:
            for line in file:
                event = json.loads(line)
                events[event["user"]].append(event)
        own = [attacks[u] for u in team if u in attacks]
        for attack in own:
            ids = set(attack["event_ids"])
            for start in attack.pop("connected"):
                end = min((t for t in unplugged[attack["user"]] if t >= start), default=start.replace(hour=23, minute=59))
                ids |= {e["event_id"] for e in events[attack["user"]] if e["type"] == "usb_copy"
                        and start <= datetime.fromisoformat(e["time"]).replace(tzinfo=None) <= end}
            attack["event_ids"] = sorted(ids)
        with open(out / f"{n:02}.pkl", "wb") as file:
            pickle.dump((dict(events), own), file)
        (out / f"{n:02}.jsonl").unlink()
    print(f"{len(number)} users in {len(teams)} teams, {len(attacks)} attacks, events: {dict(counts)}")


def flagged_in_time(attack: dict, alerts: list) -> bool:
    start, end = (attack[k].replace(tzinfo=OFFICE_TZ) for k in ("start", "end"))
    return any(user == attack["user"] and alert.score >= MEDIUM and alert.start <= end and alert.end >= start - EARLY
               for user, alert in alerts)


def score_team(folder: Path, vortex: str | None, number: int, release: str = "4.2") -> dict:
    with open(folder / TEAMS_IN[release] / f"{number:02}.pkl", "rb") as file:
        events, attacks = pickle.load(file)
    days = sorted({e["time"][:10] for own in events.values() for e in own})
    start = date.fromisoformat(days[0]) + timedelta(days=LEARNING_DAYS)
    counted = (date.fromisoformat(days[-1]) - start).days + 1
    history = SimpleNamespace(periods={"test": (start.isoformat(), days[-1])}, incidents=attacks)

    def mark(alerts: list) -> dict:
        return _mark(history, "test", alerts) | {"in_time": [a["story"] for a in attacks if flagged_in_time(a, alerts)]}

    unusual = Model().find(d for user, own in events.items() for d in person_days(user, own, None))
    alerts = [(user, alert) for user, own in events.items()
              for alert in group(with_weak_signs(sum(analyse_all(own, None), []) + unusual.get(user, [])))]
    result = {"InsiderWatch": mark(alerts)}
    if vortex:
        from .compare import BEST, CONVERSIONS, _alerts, run_vortex, vortex_records
        for own in events.values():        # VORTEX's records need to know this for every file
            for e in own:
                if e["type"] in ("usb_copy", "file_opened"):
                    e["details"].setdefault("sensitive", False)
        data = run_vortex([r for own in events.values() for r in vortex_records(own, *CONVERSIONS[BEST])], vortex)
        flagged = data["anomaly_score"] > 0
        result["VORTEX, normal setting"] = mark(_alerts(data, flagged))
        for share in (0.03, 0.02, 0.01, 0.005, 0.003):
            result[f"VORTEX, top {share:.1%}"] = mark(
                _alerts(data, data["anomaly_score"] >= data["anomaly_score"].quantile(1 - share)))
        chance = flagged.tolist()
        random.Random(number).shuffle(chance)
        result["Random flags, as many as VORTEX"] = mark(_alerts(data, chance))
    return {"days": counted, "marks": result}


def report(folder: Path, vortex: str | None, half: str | None, save: Path | None, release: str = "4.2") -> str:
    teams = {"practice": range(0, 50, 2), "final": range(1, 50, 2), None: range(len(list((folder / TEAMS_IN[release]).glob("*.pkl"))))}[half]
    with ProcessPoolExecutor(2) as pool:
        results = list(pool.map(partial(score_team, folder, vortex, release=release), teams))
    days = sum(r["days"] for r in results)
    stories = sorted({a[0] for r in results for a in r["marks"]["InsiderWatch"]["attacks"]}, key=list(STORIES.values()).index)
    lines = [f"CERT r{release}: {len(teams)} teams of {TEAM}, {days} team-days", f"{'':<34}{'false/day':>10}{'low/day':>9}{'ALL':>9}"
             + "".join(f"{s:>21}" for s in stories)]
    saved = {"detection_code": fingerprint(), "release": release, "half": half, "team_days": days, "systems": {}}
    for name in results[0]["marks"]:
        marks = [r["marks"][name] for r in results]
        attacks = [a for m in marks for a in m["attacks"]]
        total, caught = Counter(s for s, _, _ in attacks), Counter(s for s, score, _ in attacks if score >= 30)
        in_time = Counter(s for m in marks for s in m["in_time"])
        wrong = sum((m["wrong"] for m in marks), Counter())
        lines.append(f"{name:<34}{sum(wrong.values()) / days:>10.2f}{sum(m['low'] for m in marks) / days:>9.2f}"
                     f"{f'{sum(caught.values())}/{len(attacks)}':>9}" + "".join(f"{f'{caught[s]}/{total[s]}':>21}" for s in stories))
        lines.append(f"{'  in time':<53}{f'{sum(in_time.values())}/{len(attacks)}':>9}" + "".join(f"{f'{in_time[s]}/{total[s]}':>21}" for s in stories))
        saved["systems"][name] = {"caught": caught, "in_time": in_time, "total": total, "high": sum(score >= 60 for _, score, _ in attacks),
                                  "false_alarms": sum(wrong.values())}
        if name == "InsiderWatch":
            common = [f"{count:6}  {level:<7}{rules}" for (_, level, rules), count in wrong.most_common(12)]
    if save:
        save.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    return "\n".join([*lines, "", "InsiderWatch's most common false alarms:", *common])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("convert", "score"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--vortex")
    parser.add_argument("--half", choices=("practice", "final"))
    parser.add_argument("--save", type=Path)
    parser.add_argument("--release", choices=TEAMS_IN, default="4.2")
    args = parser.parse_args()
    if args.half and args.release != "4.2":
        parser.error("only 4.2 has a practice and a final half")
    if args.what == "convert":
        convert(args.folder, args.release)
    else:
        print(report(args.folder, args.vortex and str(Path(args.vortex).resolve()), args.half, args.save, args.release))
