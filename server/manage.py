"""Admin commands: python -m server.manage add PC-01"""

import argparse
import getpass
import sys
from datetime import datetime

from .auth import MIN_PASSWORD, hash_password
from .config import DB_PATH, LLM, OFFICE_TZ
from .database import Database
from .explain import Explainer
from .rules import RULES


def office_time(text: str) -> str:
    return datetime.fromisoformat(text).astimezone(OFFICE_TZ).strftime("%d %b %Y %H:%M")


def show_alerts(database: Database, everything: bool, limit: int) -> None:
    levels = ("Low", "Medium", "High") if everything else ("Medium", "High")
    alerts = database.alerts(levels, limit)
    for a in alerts:
        rules = ", ".join(dict.fromkeys(RULES[f.rule].title for f in database.alert(a["id"])["findings"]))
        print(f"#{a['id']:<5} {a['level']:<6} {a['score']:>3} points  {a['user']:<14} {office_time(a['start'])}  {rules}")
    if not alerts:
        print("No alerts.")


def show_alert(database: Database, alert_id: int) -> None:
    alert = database.alert(alert_id)
    if alert is None:
        raise ValueError(f"there is no alert {alert_id}")
    department = database.department(alert["user"])
    print(f"Alert #{alert['id']}: {alert['level']}, {alert['score']} points\n"
          f"{alert['user']}{f' ({department})' if department else ''}, "
          f"{office_time(alert['start'])} to {office_time(alert['end'])}\n\n"
          f"{Explainer(database, None, LLM).explain(alert)['text']}\n")
    for f in alert["findings"]:
        print(f"  +{f.points}  {f.time:%d %b %H:%M}  {RULES[f.rule].title}\n       {f.reason}")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m server.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add", help="register a computer and show its key").add_argument("name")
    commands.add_parser("revoke", help="stop accepting a computer's key").add_argument("name")
    commands.add_parser("list", help="show all computers")
    commands.add_parser("events", help="show the latest events").add_argument(
        "--limit", type=int, default=20)
    alerts = commands.add_parser("alerts", help="show the latest Medium and High alerts")
    alerts.add_argument("--all", action="store_true", help="include Low alerts")
    alerts.add_argument("--limit", type=int, default=20)
    commands.add_parser("alert", help="show why an alert was raised").add_argument("id", type=int)
    employee = commands.add_parser("employee", help="say which department someone works in")
    employee.add_argument("user")
    employee.add_argument("department")
    commands.add_parser("password", help="set the dashboard password")
    args = parser.parse_args()
    database = Database(DB_PATH)

    try:
        if args.command == "add":
            key = database.add_computer(args.name)
            print(f"Added {args.name}. Its key is shown only once, so save it now:\n{key}")
        elif args.command == "revoke":
            database.revoke_computer(args.name)
            print(f"{args.name} can no longer send events.")
        elif args.command == "list":
            for c in database.computers():
                state = "active" if c["active"] else "revoked"
                print(f"{c['name']:<12} {state:<8} {c['events']:>7} events   last seen {c['last_seen'] or 'never'}")
        elif args.command == "password":
            password = getpass.getpass(f"New password (at least {MIN_PASSWORD} characters, not shown): ")
            if getpass.getpass("Again: ") != password:
                raise ValueError("the two passwords are different, so nothing was changed")
            database.set_password_hash(hash_password(password))
            print("Password saved. Anyone who was logged in must log in again.")
        elif args.command == "alerts":
            show_alerts(database, args.all, args.limit)
        elif args.command == "alert":
            show_alert(database, args.id)
        elif args.command == "employee":
            database.set_employee(args.user, args.department)
            print(f"{args.user} works in {args.department}.")
        else:
            for e in database.recent_events(args.limit):
                print(f"{e['time'][:19]}  {e['computer']:<8} {e['user']:<10} {e['type']:<16} {e['details'] or ''}")
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
