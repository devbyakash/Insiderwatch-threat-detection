"""Run it: python -m simulator history, then python -m simulator live"""

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx2
import uvicorn

from server.config import DB_PATH
from server.database import Database

from .activity import Company
from .config import CONTROL_PORT, DEFAULT_SEED, OFFICE_TZ, SERVER_URL, SIM_DIR
from .control import create_control
from .history import build_history
from .live import Live
from .score import report
from .sender import Sender, ServerRefused, ServerUnreachable
from .store import SimError, Store


def send_history(store: Store, seed: int | None, lifelike: bool = False) -> None:
    saved = store.settings()
    if saved and lifelike and not store.lifelike():
        raise SimError("This folder's company was made without --lifelike. Use a new database (INSIDERWATCH_DB) "
                       "and a new simulator folder (INSIDERWATCH_SIM_DIR).")
    lifelike = lifelike or store.lifelike()
    if saved and seed is not None and seed != saved[0]:
        raise SimError(f"This folder already belongs to seed {saved[0]}. For another company, use a new "
                       "database (INSIDERWATCH_DB) and a new simulator folder (INSIDERWATCH_SIM_DIR).")
    yesterday = datetime.now(OFFICE_TZ).date() - timedelta(days=1)
    seed, last_day = saved or (DEFAULT_SEED if seed is None else seed, yesterday)

    with httpx2.Client(base_url=SERVER_URL, timeout=30) as client:
        try:
            client.get("/health")
        except httpx2.TransportError:
            raise SimError("The server isn't running. Start it first: python -m server") from None

        print(f"Creating 90 days up to {last_day}...")
        history = build_history(seed, last_day, lifelike=lifelike)
        keys = store.register_computers(Company(seed), Database(DB_PATH))
        store.save_settings(seed, last_day, lifelike)
        path = store.save_answer_key(history.answer_key())

        sender = Sender(client, keys)
        for event in history.events:
            sender.add(event)
        for attempt in range(10):
            try:
                sender.flush()
                break
            except ServerUnreachable:
                print(f"Server not answering, {sender.waiting:,} events waiting. Trying again...")
                time.sleep(2)
        else:
            raise SimError("Gave up. Run the same command again: nothing will be stored twice.")

    attacks = sum(i["is_attack"] for i in history.incidents)
    print(f"Saved {sender.saved:,} events ({sender.duplicates:,} were already there, {len(sender.rejected)} refused).")
    print(f"Hidden inside: {attacks} attacks and {len(history.incidents) - attacks} harmless lookalikes.")
    print(f"Answer key (no peeking while building the detection): {path}")


def office_clock(start_at: str | None, now: datetime) -> timedelta:
    """How far the pretend clock is from the real one. The date is always today."""
    if start_at is None:
        return timedelta()
    try:
        wanted = datetime.strptime(start_at, "%H:%M")
    except ValueError:
        raise SimError("Write the time like 15:00") from None
    return now.replace(hour=wanted.hour, minute=wanted.minute, second=0, microsecond=0) - now


def go_live(store: Store, start_at: str | None) -> None:
    saved = store.settings()
    if saved is None:
        raise SimError("Create the history first: python -m simulator history")
    seed, last_day = saved
    now = datetime.now(OFFICE_TZ)
    offset = office_clock(start_at, now)
    company = Company(seed, store.lifelike())
    if start_at:
        company.open_days.add(now.date())
    keys = store.register_computers(company, Database(DB_PATH))
    with httpx2.Client(base_url=SERVER_URL, timeout=10) as client:
        live = Live(company, Sender(client, keys), store, last_day, lambda: datetime.now(OFFICE_TZ) + offset)
        print(f"Open the attack buttons at http://127.0.0.1:{CONTROL_PORT}  (Ctrl+C to stop)")
        uvicorn.run(create_control(live), host="127.0.0.1", port=CONTROL_PORT, log_level="warning")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m simulator")
    commands = parser.add_subparsers(dest="command", required=True)
    history = commands.add_parser("history", help="create and send 90 days of activity")
    history.add_argument("--seed", type=int, help="another number gives another company")
    history.add_argument("--lifelike", action="store_true", help="add more unusual but honest work, such as weekends")
    commands.add_parser("live", help="work in real time, with attack buttons").add_argument(
        "--start-at", metavar="HH:MM", help="pretend it's this time on a working day")
    score = commands.add_parser("score", help="measure the detection on simulated companies")
    score.add_argument("--companies", type=int, default=10)
    score.add_argument("--first-seed", type=int, default=100)
    score.add_argument("--final", action="store_true", help="use the final test days and held-back attacks. "
                       "Never change the detection because of what this shows")
    score.add_argument("--fresh", action="store_true", help="with --final: add the newest held-back attacks")
    score.add_argument("--lifelike", action="store_true", help="use companies with more unusual but honest work, "
                       "and the attacks made for them")
    score.add_argument("--packing", action="store_true", help="like --lifelike, and people also pack files")
    score.add_argument("--weekends", action="store_true", help="like --packing, and people also send much on weekends")
    score.add_argument("--splits", action="store_true", help="like --weekends, and people also send much over several days")
    score.add_argument("--visits", action="store_true", help="like --splits, and people also drop in on weekends")
    score.add_argument("--copying", action="store_true", help="like --visits, and people also copy many ordinary files at once")
    score.add_argument("--syncing", action="store_true", help="like --copying, and people also send much to company services on weekends")
    score.add_argument("--save", type=Path, metavar="FILE", help="also save every result as JSON")
    args = parser.parse_args()
    if args.command == "score":
        level = 7 if args.syncing else 6 if args.copying else 5 if args.visits else 4 if args.splits else 3 if args.weekends else 2 if args.packing else 1 if args.lifelike else 0
        print(report(range(args.first_seed, args.first_seed + args.companies),
                     "test" if args.final else "tune", args.save, args.final and args.fresh, level >= 1, level >= 2, level >= 3, level >= 4, level >= 5, level >= 6, level >= 7))
        return 0
    store = Store(SIM_DIR)
    try:
        if args.command == "history":
            send_history(store, args.seed, args.lifelike)
        else:
            go_live(store, args.start_at)
    except (SimError, ServerRefused) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
