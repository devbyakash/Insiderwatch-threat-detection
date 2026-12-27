"""Runs VORTEX's own code and InsiderWatch on the same simulated companies.

    python -m simulator.compare PATH_TO_VORTEX [--companies 20] [--first-seed 700]

VORTEX's files are only read. It uses the tuning days, or the final test days with --final.
"""

import argparse
import contextlib
import io
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from itertools import groupby
from pathlib import Path

from server.alerts import group
from server.model import Model, person_days
from server.rules import Finding, in_office_time
from server.slow_theft import analyse_all
from server.weak_signs import with_weak_signs

from .activity import Company
from .config import TEST, TUNE
from .history import build_history
from .score import LAST_DAY, _mark

OUTSIDE_LIMIT = 20_000_000 # A record with more than this sent outside the company has an outside connection
ALERT_RATE = 0.05          # VORTEX's own setting: about 5% of its records are flagged
# How to turn events into VORTEX's records: (minutes per record, count sensitive files or only
# say yes or no, treat USB use as an outside connection). VORTEX gets the one that suits it best
CONVERSIONS = {
    "30 min": (30, False, False), "30 min, USB": (30, False, True), "30 min, USB, count": (30, True, True),
    "60 min, USB": (60, False, True), "60 min, USB, count": (60, True, True),
}
BEST = "30 min, USB, count"


def vortex_records(events: list[dict], minutes: int, count_sensitive: bool, usb_outside: bool) -> list[dict]:
    """One person's events as VORTEX records. Data copied to USB counts as data leaving."""
    records = []
    slot = lambda e: (e["time"].date(), (e["time"].hour * 60 + e["time"].minute) // minutes)
    for _, part in groupby(in_office_time(events), key=slot):
        part = list(part)
        files = [e for e in part if e["type"] == "file_opened"]
        copies = [e for e in part if e["type"] == "usb_copy"]
        sensitive = sum(e["details"]["sensitive"] for e in files)
        out = sum(e["details"].get("bytes_sent", 0) + e["details"].get("size_bytes", 0) for e in part)
        records.append({
            "event_id": part[0]["event_id"], "timestamp": part[0]["time"].replace(tzinfo=None), "user_id": part[0]["user"],
            "file_access_count": len(files) + len(copies),
            "sensitive_file_access": sensitive if count_sensitive else int(sensitive > 0),
            "upload_size_mb": out / 1e6,
            "external_ip_connection": int((usb_outside and any(e["type"].startswith("usb") for e in part))
                                          or sum(e["details"].get("outside_bytes", 0) for e in part) > OUTSIDE_LIMIT),
            "anomaly_flag_truth": 0, "ids": [e["event_id"] for e in part], "end": part[-1]["time"], "computer": part[0]["computer"],
        })
    return records


def run_vortex(records: list[dict], vortex: str):
    """VORTEX's features and model, unchanged. It learns from all records, including those it scores."""
    if vortex not in sys.path:
        sys.path.append(vortex)
    import pandas
    from src import feature_engineer, model_train
    model_train.ANOMALY_RATE = ALERT_RATE
    with contextlib.redirect_stdout(io.StringIO()):
        data = feature_engineer.create_temporal_features(pandas.DataFrame(records))
        data = feature_engineer.normalize_features(feature_engineer.create_aggregated_features(data))
        features = data[model_train.MODEL_FEATURES].fillna(0)
        data["anomaly_score"] = -model_train.train_isolation_forest(features).decision_function(features)
    return data


def _alerts(data, flagged) -> list:
    """Flagged records joined into alerts exactly like InsiderWatch's own."""
    found = defaultdict(list)
    for r in data[flagged].itertuples():
        start = r.end.replace(hour=r.timestamp.hour, minute=r.timestamp.minute, second=r.timestamp.second)
        found[r.user_id].append(Finding("unusual_day", r.event_id, start, r.end, "", r.computer, {}, r.ids, 30))
    return [(user, alert) for user, own in found.items() for alert in group(own)]


def _chains(data) -> object:
    """Which records belong to an attack chain, according to VORTEX."""
    from src.event_chains import EventChainDetector
    low, high = data["anomaly_score"].quantile(0.80), data["anomaly_score"].quantile(0.95)
    data = data.assign(risk_level=["High" if s >= high else "Medium" if s >= low else "Low" for s in data["anomaly_score"]])
    ids = {e["event_id"] for user, own in data.groupby("user_id")
           for chain in EventChainDetector(user, own.drop(columns=["ids", "end", "computer"])).get_chains() for e in chain["events"]}
    return data["event_id"].isin(ids)


def compare_company(seed: int, vortex: str, conversions: list[str], period: str = "tune",
                    lifelike: bool = False, packing: bool = False, weekends: bool = False,
                    splits: bool = False, visits: bool = False, copying: bool = False,
                    syncing: bool = False) -> dict[str, dict]:
    history = build_history(seed, LAST_DAY, practice=period == "tune", fresh=lifelike and period == "test", lifelike=lifelike,
                            packing=packing, weekends=weekends, splits=splits, visits=visits, copying=copying, syncing=syncing)
    departments = {p.name: p.department for p in Company(seed).people}
    last = history.periods[period][1]
    events = defaultdict(list)
    for event in history.events:
        if event["time"][:10] <= last:
            events[event["user"]].append(event)
    mark = lambda alerts: _mark(history, period, alerts)

    unusual = Model().find(d for user, own in events.items() for d in person_days(user, own, departments[user]))
    result = {"InsiderWatch": mark([
        (user, alert) for user, own in events.items()
        for alert in group(with_weak_signs(sum(analyse_all(own, departments[user]), []) + unusual.get(user, [])))])}
    for name in conversions:
        data = run_vortex([r for own in events.values() for r in vortex_records(own, *CONVERSIONS[name])], vortex)
        flagged = data["anomaly_score"] > 0
        result[f"VORTEX ({name})"] = mark(_alerts(data, flagged))
        if len(conversions) == 1:
            result["VORTEX, stricter"] = {share: mark(_alerts(data, data["anomaly_score"] >= data["anomaly_score"].quantile(1 - share)))
                                          for share in (0.03, 0.02, 0.01, 0.005, 0.003, 0.002, 0.001)}
            result["VORTEX, chains only"] = mark(_alerts(data, _chains(data)))
            chance = flagged.tolist()
            random.Random(seed).shuffle(chance)
            result["Random flags, as many"] = mark(_alerts(data, chance))
    return result


def summary(marks: list[dict], days: int = len(TUNE)) -> tuple[Counter, Counter, float]:
    """Caught and total per attack, and false alarms per day."""
    attacks = [a for m in marks for a in m["attacks"]]
    return (Counter(story for story, score, _ in attacks if score >= 30), Counter(story for story, _, _ in attacks),
            sum(sum(m["wrong"].values()) for m in marks) / (len(marks) * days))


def report(seeds: range, vortex: str, conversions: list[str], period: str = "tune", lifelike: bool = False,
           packing: bool = False, weekends: bool = False, splits: bool = False,
           visits: bool = False, copying: bool = False, syncing: bool = False) -> str:
    days = len(TEST if period == "test" else TUNE)
    with ProcessPoolExecutor(2) as pool:
        results = list(pool.map(compare_company, seeds, [vortex] * len(seeds), [conversions] * len(seeds), [period] * len(seeds),
                                [lifelike] * len(seeds), [packing] * len(seeds),
                                [weekends] * len(seeds), [splits] * len(seeds), [visits] * len(seeds), [copying] * len(seeds),
                                [syncing] * len(seeds)))
    columns = {name: [r[name] for r in results] for name in results[0] if name != "VORTEX, stricter"}
    if "VORTEX, stricter" in results[0]:
        for share in results[0]["VORTEX, stricter"]:
            columns[f"VORTEX, top {share:.1%}"] = [r["VORTEX, stricter"][share] for r in results]
    totals = summary(next(iter(columns.values())))[1]
    lines = [f"{len(seeds)} companies, {'final test' if period == 'test' else 'tuning'} days", f"{'':<28}{'false/day':>10}{'ALL':>10}" + "".join(f"{s[:14]:>16}" for s in totals)]
    for name, marks in columns.items():
        caught, total, wrong = summary(marks, days)
        lines.append(f"{name:<28}{wrong:>10.2f}{f'{sum(caught.values())}/{sum(total.values())}':>10}"
                     + "".join(f"{f'{caught[s]}/{total[s]}':>16}" for s in totals))
    return "\n".join(lines)


def on_vortex_data(vortex: str, people: int = 20, days: int = 90, learning: int = 45) -> str:
    """The other way round: both systems on VORTEX's own generated data.

    Its suspicious records are single events, so this counts person-days: was a day with a
    suspicious record flagged, and was a day without one left alone?
    """
    import pandas
    raw = pandas.read_csv(Path(vortex) / "data" / "raw_behavior_logs.csv", parse_dates=["timestamp"])
    first = raw["timestamp"].min().normalize()
    raw = raw[raw["user_id"].isin(sorted(raw["user_id"].unique())[:people]) & (raw["timestamp"] < first + timedelta(days=days))]
    raw = raw.sort_values(["user_id", "timestamp"]).reset_index(drop=True)
    raw["event_id"] = [f"v{n}" for n in range(len(raw))]   # Its own IDs aren't always unique
    data = run_vortex(raw.to_dict("records"), vortex)
    truth, all_days, flagged = set(), set(), {"VORTEX": set(), "InsiderWatch": set()}
    events = defaultdict(list)
    for r in data.itertuples():
        day = (r.user_id, r.timestamp.date())
        all_days.add(day)
        if r.anomaly_flag_truth:
            truth.add(day)
        if r.anomaly_score > 0:
            flagged["VORTEX"].add(day)
        add = lambda second, kind, **details: events[r.user_id].append({
            "event_id": f"{r.event_id}-{len(events[r.user_id])}", "computer": "PC", "user": r.user_id, "type": kind, "details": details,
            "time": (r.timestamp + timedelta(seconds=second)).strftime("%Y-%m-%dT%H:%M:%S+05:30")})
        add(0, "login")
        for n in range(int(r.file_access_count)):
            add(0, "file_opened", path="S:/x/x/x.pdf", sensitive=bool(r.sensitive_file_access))
        add(0, "network_usage", bytes_sent=int(r.upload_size_mb * 1e6))
    unusual = Model().find(d for user, own in events.items() for d in person_days(user, own, None))
    for user, own in events.items():
        for alert in group(with_weak_signs(sum(analyse_all(own, None), []) + unusual.get(user, []))):
            if alert.level != "Low":
                flagged["InsiderWatch"] |= {(user, f.time.date()) for f in alert.findings}
    start = first.date() + timedelta(days=learning)
    counted = {d for d in all_days if d[1] >= start}
    bad, records = truth & counted, data[data["timestamp"] >= first + timedelta(days=learning)]
    hit = records[records["anomaly_flag_truth"] == 1]["anomaly_score"] > 0
    lines = ["", f"VORTEX's own data: {people} people, days {learning + 1} to {days}, {len(bad)} suspicious and {len(counted - bad)} normal person-days",
             f"(VORTEX by its own measure: {hit.mean():.0%} of suspicious records flagged)"]
    for name, days_flagged in flagged.items():
        wrong = len(days_flagged & counted - bad)
        lines.append(f"{name:<28}caught {len(days_flagged & bad) / len(bad):.0%}   wrongly flagged {wrong / len(counted - bad):.1%} of normal days")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m simulator.compare")
    parser.add_argument("vortex", type=Path, help="the VORTEX folder")
    parser.add_argument("--companies", type=int, default=20)
    parser.add_argument("--first-seed", type=int, default=700)
    parser.add_argument("--vortex-data", action="store_true", help="use VORTEX's own data instead")
    parser.add_argument("--conversions", action="store_true", help="try every way to convert the data")
    parser.add_argument("--final", action="store_true", help="use the final test days and held-back attacks")
    parser.add_argument("--lifelike", action="store_true", help="use the harder companies, with every held-back attack if --final")
    parser.add_argument("--packing", action="store_true", help="like --lifelike, and people also pack files")
    parser.add_argument("--weekends", action="store_true", help="like --packing, and people also send much on weekends")
    parser.add_argument("--splits", action="store_true", help="like --weekends, and people also send much over several days")
    parser.add_argument("--visits", action="store_true", help="like --splits, and people also drop in on weekends")
    parser.add_argument("--copying", action="store_true", help="like --visits, and people also copy many ordinary files at once")
    parser.add_argument("--syncing", action="store_true", help="like --copying, and people also send much to company services on weekends")
    args = parser.parse_args()
    level = 7 if args.syncing else 6 if args.copying else 5 if args.visits else 4 if args.splits else 3 if args.weekends else 2 if args.packing else 1 if args.lifelike else 0
    if not (args.vortex / "src" / "feature_engineer.py").exists():
        parser.error(f"{args.vortex} isn't the VORTEX folder")
    if args.vortex_data:
        print(on_vortex_data(str(args.vortex.resolve())))
        sys.exit()
    print(report(range(args.first_seed, args.first_seed + args.companies), str(args.vortex.resolve()),
                 list(CONVERSIONS) if args.conversions else [BEST], "test" if args.final else "tune", level >= 1, level >= 2, level >= 3, level >= 4, level >= 5, level >= 6, level >= 7))
