"""The final test's own bookkeeping, on a company used only for tests."""

import json

from simulator.history import build_history
from simulator.score import LAST_DAY, fingerprint, report


def test_fresh_attacks_are_only_added_when_asked():
    plain, fresh = build_history(300, LAST_DAY), build_history(300, LAST_DAY, fresh=True)
    new = [i for i in fresh.incidents if i not in plain.incidents]
    assert {i["story"] for i in new} == {"split_copy", "unmarked_copy"} and all(i["held_back"] and i["period"] == "test" for i in new)
    added = {e for i in new for e in i["event_ids"]}
    assert [e for e in fresh.events if e["event_id"] not in added] == plain.events


def test_final_score_uses_the_final_days_and_saves_every_result(tmp_path):
    text = report(range(300, 301), "test", tmp_path / "result.json")
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    attacks = [story for story, _, _ in saved["companies"]["300"]["everything"]["attacks"]]
    assert len(attacks) == 8 and attacks.count("quiet_insider") == attacks.count("upload_before_leaving") == 2
    assert saved["period"] == "test" and saved["days"] == 25 and saved["detection_code"] == fingerprint()
    assert "'test'" in text and "of 8" in text
