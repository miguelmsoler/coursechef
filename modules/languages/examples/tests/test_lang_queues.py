"""pair_queue.py and audio_review_queue.py: the rules, and the state written through the course's tools."""
import json

import pytest
from lang_examples_support import crlf_files, make_course

import audio_review_queue as arq
import pair_queue as pq

D = "2026-03-02"


# --------------------------------------------------------------------------- pair queue

def test_failure_enters_resets_and_counts_checks():
    q = pq.update(pq.empty(), [{"feature": "f1", "outcome": "fail"}, {"feature": "f1", "outcome": "fail"}], D,
                  pairs={"f1": [["a", "b"]]})
    e = q["features"]["f1"]
    assert (e["fails"], e["failed_checks"], e["weak"], e["clean_streak"]) == (2, 1, False, 0)
    assert e["items"] == [{"words": ["a", "b"], "origin": "pair"}] and q["last_check"] == D
    q = pq.update(q, [{"feature": "f1", "outcome": "clean"}], "2026-03-04")
    assert q["features"]["f1"]["clean_streak"] == 1
    q = pq.update(q, [{"feature": "f1", "outcome": "fail"}], "2026-03-06")
    e = q["features"]["f1"]
    assert (e["clean_streak"], e["failed_checks"], e["weak"]) == (0, 2, True)   # weak only after two checks


def test_two_clean_checks_leave_and_reservation_is_neutral():
    q = pq.enter(pq.empty(), "f1", D)
    q = pq.update(q, [{"feature": "f1", "outcome": "clean"}], D)
    q = pq.update(q, [{"feature": "f1", "outcome": "reservation"}], D)
    assert q["features"]["f1"]["clean_streak"] == 1 and q["features"]["f1"]["fails"] == 0
    q = pq.update(q, [{"feature": "f1", "outcome": "clean"}], D)
    assert "f1" not in q["features"]
    # a clean result on a feature that is not in the queue changes nothing
    assert pq.update(pq.empty(), [{"feature": "f9", "outcome": "clean"}], D)["features"] == {}


def test_a_clean_and_a_failed_item_in_one_check_is_a_failed_check():
    q = pq.enter(pq.empty(), "f1", D)
    q = pq.update(q, [{"feature": "f1", "outcome": "clean"}, {"feature": "f1", "outcome": "fail"}], D)
    assert q["features"]["f1"]["clean_streak"] == 0 and q["features"]["f1"]["failed_checks"] == 1


def test_a_real_failed_word_displaces_the_generic_pair():
    q = pq.enter(pq.empty(), "f1", D, [["a", "b"], ["c", "d"]])
    q = pq.update(q, [{"feature": "f1", "outcome": "fail", "word": "w\u00f6rd"}], D)
    assert q["features"]["f1"]["items"] == [{"words": ["w\u00f6rd"], "origin": "real"}]


def test_policy_comes_from_data_and_bad_results_are_refused():
    q = pq.enter(pq.empty(), "f1", D)
    q = pq.update(q, [{"feature": "f1", "outcome": "clean"}], D, {"leave_after_clean": 1})
    assert q["features"] == {}
    with pytest.raises(ValueError):
        pq.update(q, [{"feature": "f1", "outcome": "perfect"}], D)


def test_next_items_and_practice_due():
    q = pq.update(pq.empty(), [{"feature": "few", "outcome": "fail"},
                               {"feature": "many", "outcome": "fail"}, {"feature": "many", "outcome": "fail"}], D)
    q = pq.update(q, [{"feature": "few", "outcome": "fail"}], "2026-03-03")      # second failed check: weak
    assert [n["feature"] for n in pq.next_items(q)] == ["few", "many"]
    assert pq.practice_due(q, "2026-03-04") is False and pq.practice_due(q, "2026-03-05") is True
    assert pq.practice_due(pq.empty(), D) is False


def test_pairs_for_skips_unverified_and_later_units():
    phon = {"pairs": [{"feature": "f1", "words": ["a", "b"], "verified": True, "from_unit": "01"},
                      {"feature": "f1", "words": ["c", "d"], "verified": False},
                      {"feature": "f1", "words": ["e", "f"], "verified": True, "from_unit": "03"}]}
    assert pq.pairs_for(phon, "f1", ["01", "02", "03"], "02") == [["a", "b"]]
    assert pq.pairs_for(phon, "f1") == [["a", "b"], ["e", "f"]]


def test_pair_queue_command_writes_the_state_through_the_tools(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    root = make_course(tmp_path / "c \u00f1", [("01", True), ("02", False)])
    results = tmp_path / "results.json"
    results.write_text(json.dumps([{"feature": "f1", "outcome": "fail", "word": "x"}]), encoding="utf-8")
    assert pq.main(["update", "--results", str(results), "--course", str(root), "--dry-run"]) == 0
    assert "pair_queue" not in (root / "progress" / "state.yaml").read_text(encoding="utf-8")
    assert pq.main(["update", "--results", str(results), "--course", str(root)]) == 0
    capsys.readouterr()
    assert pq.main(["show", "--course", str(root)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["queue"]["features"]["f1"]["items"][0]["words"] == ["x"]
    assert shown["queue"]["last_check"] == "2026-03-02"
    assert crlf_files(root) == []


# --------------------------------------------------------------------------- audio review queue

ORDER = ["01", "02", "03", "04", "05", "06", "07", "08"]


def test_closing_a_unit_schedules_earlier_units():
    q = arq.schedule(arq.empty(), "08", ORDER, "2026-03-10", [[1, 1], [3, 3], [7, 6]])
    assert [(i["unit"], i["date"]) for i in q["items"]] == [
        ("07", "2026-03-11"), ("05", "2026-03-13"), ("01", "2026-03-16")]
    q2 = arq.schedule(arq.empty(), "02", ORDER, "2026-03-10", [[1, 1], [3, 3]])
    assert [i["unit"] for i in q2["items"]] == ["01"]                 # offsets before the first unit skipped


def test_one_review_per_day_and_no_duplicates():
    q = arq.schedule(arq.empty(), "04", ORDER, "2026-03-10", [[1, 1], [2, 2]])     # 03 on 11, 02 on 12
    q = arq.schedule(q, "05", ORDER, "2026-03-10", [[1, 1], [2, 2], [3, 2]])       # 04 on 11 -> 13; 03, 02 waiting
    assert [(i["unit"], i["date"]) for i in q["items"]] == [
        ("03", "2026-03-11"), ("02", "2026-03-12"), ("04", "2026-03-13")]
    assert len({i["date"] for i in q["items"]}) == len(q["items"])


def test_units_without_audio_are_read_aloud():
    q = arq.schedule(arq.empty(), "03", ORDER, "2026-03-10", [[1, 1], [2, 2]], with_audio={"01"})
    assert {i["unit"]: i["kind"] for i in q["items"]} == {"02": "read_aloud", "01": "listen"}


def test_due_done_and_suspension():
    q = arq.schedule(arq.empty(), "04", ORDER, "2026-03-10", [[1, 1], [2, 2]])
    assert arq.due(q, "2026-03-10") is None
    assert arq.due(q, "2026-03-12")["unit"] == "03"                    # oldest first, one per day
    q = arq.done(q, "03")
    assert arq.due(q, "2026-03-12")["unit"] == "02"
    assert arq.due({**q, "suspended": True}, "2026-03-12") is None
    with pytest.raises(ValueError):
        arq.done(q, "07")


def test_audio_review_command_reads_offsets_and_audio_from_the_course(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-10 18:00")
    root = make_course(tmp_path / "c", [("01", False), ("02", True), ("03", True)],
                       {"audio": {"review_offsets": [[1, 2], [2, 2]]}})
    assert arq.main(["schedule", "--unit", "03", "--course", str(root)]) == 0
    capsys.readouterr()
    assert arq.main(["show", "--course", str(root)]) == 0
    items = json.loads(capsys.readouterr().out)["items"]
    assert [(i["unit"], i["date"], i["kind"]) for i in items] == [
        ("02", "2026-03-12", "listen"), ("01", "2026-03-13", "read_aloud")]
    assert arq.main(["done", "--unit", "09", "--course", str(root)]) == 2
    assert crlf_files(root) == []
