"""The conversion of the CERT dataset, checked on a few made-up rows in its format."""

from datetime import datetime, timedelta
from types import SimpleNamespace

from server.events import check_event
from server.rules import OFFICE_TZ
from simulator.cert import convert_row, divide, flagged_in_time

ROW = {"id": "{A1}", "date": "01/02/2010 07:21:06", "user": "ABC0001", "pc": "PC-1"}
MAIL = {**ROW, "cc": "", "bcc": "", "from": "a@dtaa.com", "size": "25000", "attachments": "1", "content": "words"}


def test_every_kind_becomes_a_valid_event():
    rows = [("logon", {**ROW, "activity": "Logon"}, "login"), ("logon", {**ROW, "activity": "Logoff"}, "logout"),
            ("device", {**ROW, "activity": "Connect"}, "usb_connected"),
            ("file", {**ROW, "filename": "X.doc", "content": "words"}, "usb_copy"), ("email", {**MAIL, "to": "b@dtaa.com"}, "network_usage")]
    for kind, row, expected in rows:
        event = convert_row(kind, row)
        assert event["type"] == expected and check_event(event, "PC-1")[1] is None
        assert datetime.fromisoformat(event["time"]).hour == 7 and "words" not in str(event)
    assert convert_row("device", {**ROW, "activity": "Disconnect"}) is None


def test_rows_of_release_5():
    file = {**ROW, "filename": "R:\\a\\X.doc", "content": "words"}
    kinds = {(did, to): (convert_row("file", {**file, "activity": did, "to_removable_media": to, "from_removable_media": "False"}) or {}).get("type")
             for did in ("File Open", "File Write", "File Copy", "File Delete") for to in ("True", "False")}
    assert kinds == {("File Open", "True"): "usb_copy", ("File Open", "False"): "file_opened", ("File Write", "True"): "usb_copy",
                     ("File Write", "False"): None, ("File Copy", "True"): "usb_copy", ("File Copy", "False"): None,
                     ("File Delete", "True"): None, ("File Delete", "False"): None}
    opened = convert_row("file", {**file, "activity": "File Open", "to_removable_media": "False", "from_removable_media": "True"})
    assert check_event(opened, "PC-1")[1] is None
    mail = {**MAIL, "to": "x@gmail.com"}
    assert convert_row("email", {**mail, "activity": "Send"})["details"]["outside_bytes"] == 25000
    assert convert_row("email", {**mail, "activity": "Receive"}) is convert_row("email", {**mail, "activity": "View"}) is None


def test_only_mail_to_others_leaves_the_company():
    outside = lambda **to: convert_row("email", {**MAIL, "to": "b@dtaa.com", **to})["details"]["outside_bytes"]
    assert outside() == 0 and outside(to="b@dtaa.com;c@dtaa.com") == 0
    assert outside(to="b@dtaa.com;x@gmail.com") == outside(cc="x@gmail.com") == outside(bcc="x@gmail.com") == 25000


def test_teams_are_always_the_same():
    users = [f"U{n}" for n in range(45)]
    teams = divide(users)
    assert teams == divide(users[::-1]) and [len(t) for t in teams] == [20, 20, 5]
    assert sorted(u for t in teams for u in t) == sorted(users)


def test_in_time_is_from_14_days_before_until_the_end():
    start = datetime(2010, 9, 20, 1)
    attack = {"user": "A", "start": start, "end": start + timedelta(days=3)}

    def hit(days, user="A", score=30):
        moment = start.replace(tzinfo=OFFICE_TZ) + timedelta(days=days)
        return flagged_in_time(attack, [(user, SimpleNamespace(start=moment, end=moment, score=score))])

    assert hit(-14) and hit(0) and hit(3)
    assert not (hit(-14.1) or hit(3.1) or hit(0, user="B") or hit(0, score=20))
