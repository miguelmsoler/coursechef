"""events.jsonl: append-only, validated, ids and time assigned by the script."""
import json

from conftest import as_json, item


def test_add_assigns_ids_time_session_and_unit(course, run, clock):
    _, out = run("events", "add", data=[item(1, 1, True), item(1, 2, False, tags=["empty_set"])])
    assert as_json(out)["ids"] == ["20260302-002", "20260302-003"]   # 001 is the generation note
    last = json.loads(course.events.read_text(encoding="utf-8").strip().split("\n")[-1])
    assert last["t"] == "2026-03-02 10:00" and last["session"] == "2026-03-02" and last["unit"] == "01"
    assert last["scores"] is True and last["attempt"] == 1


def test_identifiers_are_normalised_to_text(run):
    """Found by a behavioural eval: the model logged "exercise": 1 and the score lookups missed it."""
    run("events", "add", data=[item(1, 1, True), {"type": "item", "source": "exercise", "exercise": 1, "item": 2,
                                                   "response": "x", "key": "y", "correct": False}])
    _, out = run("events", "query", "--type", "item")
    rows = [json.loads(line) for line in out.strip().split("\n")]
    assert [(r["exercise"], r["item"]) for r in rows] == [("1", "1"), ("1", "2")]
    _, out = run("stats", "report", "--json")
    assert as_json(out)["criteria"][0]["total"] == 2


def test_all_or_nothing(course, run):
    before = course.events.read_bytes()
    run("events", "add", data=[item(1, 1, True), item(1, 2, False, tags=["not_a_tag"])], expect=3)
    run("events", "add", data=[item(1, 1, True), {"type": "item", "source": "exercise"}], expect=3)
    run("events", "add", data=item(1, 1, True, id="20260302-999"), expect=3)   # ids are not accepted
    assert course.events.read_bytes() == before


def test_closed_domains(run):
    run("events", "add", data=item(1, 1, True, source="homework"), expect=3)
    run("events", "add", data=item(1, 1, None), expect=3)                       # scoring needs a verdict
    run("events", "add", data=item(1, 1, False, scores=False), expect=3)        # exclusion needs a reason
    run("events", "add", data=item(1, 1, False, scores=False, reason="induced"))
    run("events", "add", data={"type": "review", "card": "C001", "result": "pass"}, expect=3)
    run("events", "add", data={"type": "note", "kind": "gossip", "text": "x"}, expect=3)
    run("events", "add", data={"type": "question", "text": "why?", "level": 9, "status": "open"}, expect=3)
    run("events", "add", data=item(1, 1, True, unit="77"), expect=3)
    run("events", "add", data={"type": "card", "prompt": "no gap here", "answer": "a", "origin": "o"}, expect=3)


def test_append_only_and_corrections_are_events(course, run):
    run("events", "add", data=[item(1, 1, False, tags=["empty_set"]), item(1, 2, True)])
    before = course.events.read_bytes()
    run("events", "add", data={"type": "void", "ref": ["20260302-002"], "reason_code": "induced",
                               "reason": "my hint gave a wrong lead"})
    run("events", "add", data={"type": "amend", "ref": "20260302-003", "changes": {"correct": False},
                               "reason": "misread the key"})
    assert course.events.read_bytes().startswith(before)       # nothing rewritten
    _, out = run("events", "query", "--type", "item")
    rows = [json.loads(line) for line in out.strip().split("\n")]
    assert rows[0]["scores"] is False and rows[0]["reason"] == "induced" and rows[1]["correct"] is False
    run("events", "add", data={"type": "void", "ref": ["20260302-777"], "reason_code": "induced",
                               "reason": "x"}, expect=3)
    run("events", "add", data={"type": "amend", "ref": "20260302-002", "changes": {"id": "z"},
                               "reason": "x"}, expect=3)


def test_validate_log_detects_damage(course, run):
    run("events", "add", data=item(1, 1, True))
    run("events", "validate")
    lines = course.events.read_text(encoding="utf-8").strip().split("\n")
    damaged = lines + [lines[-1], lines[0].replace("2026-03-02 10:00", "2026-03-01 09:00").replace("-001", "-050")]
    course.events.write_text("\n".join(damaged) + "\n", encoding="utf-8")
    _, out = run("events", "validate", expect=3)
    problems = " ".join(as_json(out)["problems"])
    assert "duplicate id" in problems and "time goes backwards" in problems


def test_clock_behind_log_is_refused(run, clock):
    run("events", "add", data=item(1, 1, True))
    clock("2026-03-01 08:00")
    run("events", "add", data=item(1, 2, True), expect=3)


def test_non_ascii_survives(course, run):
    text = "\u2205 \u2014 na\u00efve r\u00e9sum\u00e9 \u65e5\u672c \u0639\u0631\u0628\u064a"   # symbols, accents, CJK, Arabic
    run("events", "add", data=item(2, 3, False, response="{0}", key=text, tags=["empty_set"]))
    assert text in course.events.read_text(encoding="utf-8")


def test_note_command_feeds_the_journal(course, run):
    run("note", "step", "section 1.1 read \u2014 na\u00efve r\u00e9sum\u00e9")
    run("derive")
    journal = (course.progress / "journal.md").read_text(encoding="utf-8")
    assert "section 1.1 read \u2014 na\u00efve r\u00e9sum\u00e9" in journal and journal.startswith("<!-- GENERATED")
