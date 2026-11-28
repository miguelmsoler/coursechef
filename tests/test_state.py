"""state.yaml: closed schema, written only through validated commands."""
import pytest

from conftest import as_json
from coursechef import state as state_mod
from coursechef.io import StudyError, load_yaml


def test_new_state_is_valid():
    assert state_mod.validate(state_mod.new_state("01", "1.1"), ["01", "02"]) == []


@pytest.mark.parametrize("mutate, fragment", [
    (lambda s: s.update(phase="reading"), "phase must be one of"),
    (lambda s: s.update(mood="tired"), "unknown field 'mood'"),
    (lambda s: s.pop("review_queue"), "missing field 'review_queue'"),
    (lambda s: s.update(unit_current="99"), "not in the unit index"),
    (lambda s: s.update(unit_days=["yesterday"]), "unit_days"),
    (lambda s: s["special_lesson"].update(scheduled="soon"), "special_lesson.scheduled"),
    (lambda s: s.update(session_plan={"date": "2026-03-02", "status": "maybe", "steps": []}), "status"),
])
def test_closed_domains_are_enforced(mutate, fragment):
    s = state_mod.new_state("01")
    mutate(s)
    problems = state_mod.validate(s, ["01", "02"])
    assert any(fragment in p for p in problems), problems


def test_invalid_write_changes_nothing(course):
    before = course.state.read_bytes()
    s = state_mod.load(course)
    s["phase"] = "nonsense"
    with pytest.raises(StudyError):
        state_mod.save(course, s, ["01", "02"])
    assert course.state.read_bytes() == before


def test_set_only_whitelisted_fields(run):
    run("state", "set", "phase", "close")
    run("state", "set", "phase", "nonsense", expect=1)
    run("state", "set", "session_plan", "null", expect=2)
    run("state", "set", "special_lesson.scheduled", "2026-03-05")
    run("state", "set", "special_lesson.scheduled", "null")
    run("state", "set", "modules.languages.voice", "anna")
    _, out = run("state", "show", "--json")
    s = as_json(out)
    assert s["phase"] == "close" and s["special_lesson"]["scheduled"] is None
    assert s["modules"] == {"languages": {"voice": "anna"}}


def test_file_roundtrips_and_has_header(course, run):
    run("state", "set", "phase", "close")
    text = course.state.read_text(encoding="utf-8")
    assert text.startswith("# Learner state. Written ONLY by")
    assert load_yaml(course.state)["phase"] == "close"
    assert "\r\n" not in text


def test_plan_is_a_contract(run):
    _, out = run("plan", "propose", "--write")
    plan = as_json(out)
    assert plan["written"] and [s["n"] for s in plan["steps"]] == [1, 2, 3]
    run("step", "start", 2, expect=1)                       # out of order is refused
    run("step", "start", 1)
    _, out = run("step", "done", 1)
    assert as_json(out)["next_step"]["n"] == 2
    run("plan", "propose", "--write")                       # an open plan is resumed, not replaced
    _, out = run("state", "show", "--json")
    s = as_json(out)
    assert s["session_plan"]["steps"][0]["status"] == "done"
    assert s["protocol_done"] == ["study/1.1/input"]


def test_partial_step_is_resumable(run):
    run("plan", "propose", "--write")
    run("step", "partial", 1, expect=1)                     # needs --detail
    run("step", "partial", 1, "--detail", "read half of it")
    _, out = run("brief")
    b = as_json(out)
    assert b["next_step"]["n"] == 1 and b["step_in_progress"]["detail"] == "read half of it"


def test_replan_must_be_explicit_and_is_recorded(run):
    run("plan", "propose", "--write")
    new = {"steps": [{"n": 1, "what": "only review cards today", "min": 10, "kind": "cards"}]}
    run("plan", "create", data=new, expect=1)
    run("plan", "create", "--replace", "--reason", "the learner has 10 minutes", data=new)
    _, out = run("events", "query", "--type", "note")
    assert "the learner has 10 minutes" in out
    _, out = run("state", "show", "--json")
    assert as_json(out)["session_plan"]["status"] == "replanned"


def test_lists_have_required_fields(run):
    run("state", "list-add", "criteria_pending", data={"criterion": "exercises"}, expect=3)
    run("state", "list-add", "criteria_pending",
        data={"criterion": "exercises", "detail": "82 %", "retry": "2026-03-03"})
    run("state", "list-remove", "criteria_pending", "criterion=exercises")
    run("state", "list-add", "unit_days", data={"x": 1}, expect=2)


def test_dry_run_writes_nothing(course, run):
    before = course.state.read_bytes()
    run("state", "set", "phase", "close", "--dry-run")
    assert course.state.read_bytes() == before
