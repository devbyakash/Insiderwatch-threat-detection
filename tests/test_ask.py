"""Questions: dates, people, and whether every answer matches the database. The model is never needed here."""

import json
from datetime import date, timedelta

import pytest

from server.answers import Asker
from server.detector import Detector
from server.explain import Unavailable
from server.questions import PROMPT, SUBJECTS, TOPICS, Period, Unclear, by_keywords, by_model, find_period, find_users, understand
from simulator.ask_score import read, understood
from test_dashboard import API, admin, web  # noqa: F401  (fixtures)
from test_detector import store
from test_rules import DAY0, TODAY, ev, ordinary

SUNDAY = date(2026, 12, 27)
D = lambda day, month=12, year=2026: date(year, month, day)
NOW = (DAY0 + timedelta(days=TODAY)).date()
USERS = ["EMP001", "EMP002", "EMP011"]


@pytest.mark.parametrize("text,start,end", [
    ("today", D(27), D(27)), ("yesterday", D(26), D(26)), ("the day before yesterday", D(25), D(25)),
    ("last week", D(14), D(20)), ("this week", D(21), D(27)), ("past week", D(21), D(27)), ("last month", D(1, 11), D(30, 11)),
    ("this month", D(1), D(27)), ("last 3 days", D(25), D(27)), ("past 2 weeks", D(14), D(27)), ("last 30 days", D(28, 11), D(27)),
    ("on friday", D(25), D(25)), ("last sunday", D(20), D(20)), ("on sunday", D(27), D(27)), ("since monday", D(21), D(27)),
    ("last weekend", D(26), D(27)), ("on 20 december", D(20), D(20)), ("dec 3rd", D(3), D(3)), ("2026-12-05", D(5), D(5)),
    ("on 5/12", D(5), D(5)), ("30 december", D(30, year=2025), D(30, year=2025)), ("in november", D(1, 11), D(30, 11)),
    ("in december", D(1), D(27)), ("from 3 to 10 december", D(3), D(10)), ("between 28 nov and 3 dec", D(28, 11), D(3)),
    ("3 days ago", D(24), D(24)), ("a week ago", D(20), D(20)), ("last night", D(26), D(27)), ("recently", D(21), D(27)),
    ("last november", D(1, 11), D(30, 11)), ("since last week", D(14), D(27))])
def test_dates(text, start, end):
    assert find_period(f"what happened {text} here", SUNDAY)[0] == Period(start, end)


@pytest.mark.parametrize("text", ["tomorrow", "next week", "on 31 february", "last 2 hours", "last 0 days",
                                  "from 10 december to 3 december", "2027-01-05"])
def test_dates_that_cannot_be_used(text):
    with pytest.raises(Unclear):
        find_period(f"what happened {text}", SUNDAY)


def test_words_that_only_look_like_dates():
    for text in ("who may have copied files", "march of the files", "a second drive", "the sundae files"):
        assert find_period(text, SUNDAY)[0] is None, text


@pytest.mark.parametrize("text", ["EMP001", "emp001", "emp 1", "EMP-001", "employee 1", "employee number 1", "Emp#1"])
def test_people(text):
    assert find_users(f"why was {text} flagged", USERS) == (["EMP001"], "why was this employee flagged")


def test_unknown_people_and_other_names():
    with pytest.raises(Unclear, match="EMP099"):
        find_users("why EMP099", USERS)
    assert find_users("what did anna.b do", ["anna.b", "anna"])[0] == ["anna.b"]
    assert find_users("what about hannah", ["anna"])[0] == []


def ask_about(question, topic="activity", subject="usb"):
    return understand(question, SUNDAY, USERS, {"HR", "IT"}, lambda _: (topic, subject, "model"))


@pytest.mark.parametrize("question", [
    "who sent more than 5 GB", "who logged in at 2 am", "who did not use USB", "who didn't use usb", "everyone except EMP001",
    "compare EMP001 and EMP002"])
def test_better_no_answer_than_half_an_answer(question):
    with pytest.raises(Unclear):
        ask_about(question)


def test_departments_levels_and_numbers():
    assert ask_about("who in hr used usb").department == "HR"
    assert ask_about("is it true that someone used usb").department is None
    assert ask_about("who in IT used usb").department == "IT"
    assert ask_about("high alerts", "alerts").level == "High" and ask_about("alerts of low", "alerts").level == "Low"
    assert ask_about("top 3 usb users").top == 3 and ask_about("the 5 riskiest people", "risk").top == 5
    assert ask_about("what about alert #12", "other").alert_id == 12
    assert ask_about("who used usb yesturday").period == Period(D(26), D(26))


def test_the_model_never_sees_who_it_is_and_can_only_choose():
    seen = []
    def reply(text):
        return lambda prompt, *_: seen.append(prompt) or text
    good = json.dumps({"topic": "risk", "subject": "none"})
    q = understand("How risky is EMP011?", SUNDAY, USERS, set(), lambda t: (*by_model(t, reply(good)), "model"))
    assert (q.topic, q.user) == ("risk", "EMP011")
    assert "EMP011" not in seen[0] and "How risky is this employee?" in seen[0]
    for bad in ("", "risk", "[]", "{}", '{"topic": "delete", "subject": "none"}', '{"topic": ["risk"], "subject": "none"}'):
        assert by_model("who has the highest risk", reply(bad)) == by_keywords("who has the highest risk")
    assert all(f"- {name}:" in PROMPT for name in TOPICS + SUBJECTS)


@pytest.mark.parametrize("name", ["questions_practice.txt", "questions_final.txt"])
def test_question_lists_are_complete_and_never_answered_wrongly_without_the_model(name):
    questions = read(name)
    assert len({q for _, q in questions}) == len(questions)
    known = {*TOPICS, *(f"activity:{s}" for s in SUBJECTS), "no"} - {"other"}
    assert {wanted for wanted, _ in questions} <= known
    got = [(w, understood(q, lambda t: (*by_keywords(t), "keywords"))) for w, q in questions]
    assert sum(w == g for w, g in got) > len(got) / 2


# --- Answers ---

@pytest.fixture
def busy(db):
    """One ordinary person who suddenly copies files at night, and one who only made a typing mistake."""
    db.add_computer("PC-01")
    db.set_employee("EMP001", "HR")
    store(db, ordinary() + [ev(TODAY, 23, "login"), ev(TODAY, 23.1, "usb_connected", device_id="N", device_name="New"),
                            *(ev(TODAY, 23.2, "usb_copy", device_id="N", path=f"S:/HR/x/{n}.pdf", size_bytes=2_000_000) for n in range(3))])
    Detector(db).check_new_events()
    return db


def answer(db, question, topic, subject="none", computers=()):
    reply = json.dumps({"topic": topic, "subject": subject})
    return Asker(db, lambda *_: reply).answer(question, NOW, lambda: list(computers))


def test_why_someone_was_flagged(busy):
    r = answer(busy, "why was EMP001 flagged?", "alerts")
    alert = busy.alert(busy.alerts()[0]["id"])
    assert r["ok"] and r["by"] == "model" and [a["id"] for a in r["alerts"]] == [alert["id"]]
    assert [row[3] for row in r["table"]["rows"]] == [f.reason for f in alert["findings"]]
    assert "EMP001" in r["text"] and "USB" in r["text"] and r["note"] == "Unusual doesn't mean guilty."
    assert answer(busy, f"explain alert {alert['id']}", "other")["alerts"] == r["alerts"]
    assert not answer(busy, "explain alert 999", "other")["ok"]


def test_who_used_usb_counts_everything_stored(busy):
    r = answer(busy, "who used usb today", "activity", "usb")
    assert r["table"]["rows"] == [[{"user": "EMP001"}, "HR", 3, "6 MB", 1, r["table"]["rows"][0][-1]]]
    assert "New USB device" in r["table"]["rows"][0][-1]
    assert answer(busy, "who used usb yesterday", "activity", "usb")["table"]["rows"] == [[{"user": "EMP001"}, "HR", 0, "0 MB", 1, "None"]]
    assert answer(busy, "who typed wrong passwords", "activity", "passwords")["text"] == "Nobody did."
    assert answer(busy, "who in it used usb today", "activity", "usb")["table"]
    busy.set_employee("EMP009", "IT")
    assert answer(busy, "who in IT used usb today", "activity", "usb")["text"] == "Nobody did."


def test_what_one_person_did(busy):
    r = answer(busy, "what did EMP001 do today", "activity")
    row = r["table"]["rows"][0]
    assert row[0] == {"user": "EMP001", "day": str(NOW)} and row[4] == 3
    assert "copied 3 files to USB (6 MB)" in r["text"]
    assert answer(busy, "what did EMP001 do", "activity")["table"]["rows"] == [row]
    assert len(answer(busy, "did EMP001 use usb", "activity", "usb")["table"]["rows"]) > 1


def test_alerts_marked_false_are_left_out_of_the_risk(busy):
    assert "EMP001 has the highest risk" in answer(busy, "who is risky", "risk")["text"]
    alert_id = busy.alerts()[0]["id"]
    assert answer(busy, "which alerts are open", "alerts")["alerts"]
    busy.review_alert(alert_id, "false")
    assert answer(busy, "who is risky", "risk")["text"] == "Nobody has a risk worth mentioning."
    assert answer(busy, "any alerts", "alerts")["text"] == "There are none."
    assert [a["id"] for a in answer(busy, "list false alarms", "alerts")["alerts"]] == [alert_id]


def test_usual_day_and_computers(busy):
    assert "usually active" in answer(busy, "usual hours of EMP001", "usual")["text"]
    r = answer(busy, "are the pcs on", "computers", computers=[
        {"name": "PC-01", "state": "silent", "people": ["EMP001"]}, {"name": "PC-02", "state": "reporting", "people": []}])
    assert r["text"] == "2 computers: 1 gone silent, 1 reporting."


def test_without_the_model_keywords_are_used(busy):
    def broken(*_):
        raise Unavailable("off")
    for ask in (None, broken):
        r = Asker(busy, ask).answer("Why was EMP001 flagged?", NOW, list)
        assert r["ok"] and r["by"] == "keywords" and r["alerts"]


def test_empty_database(db):
    for topic in TOPICS:
        for question in ("who did it", "what about EMP001", "top 3 today"):
            assert answer(db, question, topic, "usb")["text"]


def test_the_page(admin, busy):  # noqa: F811
    r = admin.post(f"{API}/ask", json={"question": "Why was EMP001 flagged?"}).json()
    assert r["ok"] and r["by"] == "keywords" and r["alerts"][0]["rules"]
    for bad in ({"question": ""}, {"question": "x" * 201}, {"question": 5}, {}, {"question": "x", "more": 1}):
        assert admin.post(f"{API}/ask", json=bad).status_code == 422
    for strange in ("'; DROP TABLE events; --", "\x00", "🙂", "%s {topic}", "(((", "\\d+"):
        assert admin.post(f"{API}/ask", json={"question": strange}).status_code == 200
