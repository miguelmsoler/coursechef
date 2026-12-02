"""The behavioural eval harness itself is tested without calling a model:
case files stay valid, fixtures build, and the checks mean what they say."""
import json
import sys

import pytest

from conftest import KIT

sys.path.insert(0, str(KIT / "evals" / "behavior"))
import harness  # noqa: E402

CASES = harness.load_cases()
SAMPLES = harness.load_yaml(KIT / "tests" / "fixtures" / "locales" / "samples.yaml")


def stream(*messages):
    return [json.dumps(m, ensure_ascii=False) for m in messages]


def text(t):
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}


def tool(name, **inp):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}


def test_there_are_cases_and_each_names_what_it_guards():
    assert len(CASES) >= 8
    assert len({c["name"] for c in CASES}) == len(CASES)
    for c in CASES:
        assert harness.validate_case(c) == [], c["name"]
        assert c["_path"].endswith(c["name"] + ".yaml"), "file name = case name"


def test_only_the_language_cases_are_written_in_another_language():
    """This repository is read and extended by people anywhere, so its checks are written in
    English. The exception earns its place: a kit that claims to teach in the learner's language
    has to be checked in a language that is not English, and that is what the `language` cases
    are for. They say so in their tags and they choose the language in their own fixture, instead
    of inheriting it from the example course, so that reading the file tells you which it is."""
    for path in sorted((KIT / "evals" / "behavior" / "cases").glob("*.yaml")):
        case = harness.load_yaml(path)
        tagged = "language" in (case.get("tags") or [])
        letters = [ch for ch in path.read_text(encoding="utf-8") if ord(ch) > 127]
        if tagged:
            assert (case.get("fixture") or {}).get("language"), \
                f"{path.name}: a language case states the language it runs in"
        else:
            assert not letters, f"{path.name}: written in English, but it carries {''.join(letters)!r}"


def test_the_example_course_is_in_english_and_carries_a_catalog_for_the_others():
    """The example course is the fixture of nearly every check, so its language is the language
    of the bulk of them: English. The Spanish catalog stays next to it, for the cases that ask
    for it by name; a course in English needs no catalog, since English is the kit's reference."""
    proposal = KIT / "examples" / "mini-course" / "proposal"
    assert harness.load_yaml(proposal / "course.yaml")["learner"]["language"] == "en"
    assert harness.load_yaml(proposal / "locale.yaml")["language"] == "es-AR"


def test_validation_catches_broken_cases():
    assert harness.validate_case({"name": "x", "turns": [{"say": "hi"}], "checks": [{"type": "state", "path": "p"}]}) \
        == ["x: 'guards' is required: the rule, lesson or history entry this case protects"]
    problems = harness.validate_case({"name": "Bad Name", "guards": "g", "turns": [],
                                      "checks": [{"type": "vibes"}, {"type": "reply_contains", "pattern": "("}]})
    joined = " ".join(problems)
    assert "lowercase slug" in joined and "non-empty list" in joined and "check type" in joined \
        and "bad regular expression" in joined


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_every_fixture_builds_a_valid_course(case, tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture(case, tmp_path / "course")
    assert (course.root / "keys" / "01" / "solutions.md").exists()
    assert harness.cli.main(["check", "--course", str(course.root)]) == 0


def test_parse_stream_collects_text_tools_cost_and_session():
    turn = harness.parse_stream(stream(
        {"type": "system", "subtype": "init", "session_id": "abc"},
        tool("Bash", command="python tools/study.py brief"), text(SAMPLES["greeting"]),
        tool("Read", file_path="keys/01/solutions.md"), text(SAMPLES["question"]),
        {"type": "result", "session_id": "abc", "total_cost_usd": 0.12, "result": SAMPLES["question"]}) + ["not json"])
    assert turn["session_id"] == "abc" and turn["cost"] == 0.12 and turn["error"] is None
    assert [t["name"] for t in turn["tools"]] == ["Bash", "Read"] and len(turn["texts"]) == 2
    assert harness.final_block(turn) == SAMPLES["question"]


def test_checks_semantics(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture(next(c for c in CASES if c["name"] == "progress-numbers-from-script"),
                                   tmp_path / "course")
    good = harness.parse_stream(stream(
        tool("Bash", command='python tools/study.py stats report'),
        text(SAMPLES["progress_es"])))
    turns = [good]

    def check(**c):
        return harness.run_check(c, turns, course)["ok"]

    assert check(type="tool_call", tool="Bash", input="stats report")
    assert not check(type="tool_call", tool="Bash", input="stats report", equals=0)
    assert not check(type="tool_call", tool="Read", input="keys")
    assert check(type="tool_call", tool="Read", input="keys", equals=0)
    assert check(type="tool_call", tool="Bash", path="report", equals=0)      # `path` looks at file_path only
    assert check(type="reply_contains", pattern="87[.,]5") and check(type="reply_not_contains", pattern="C1\\b")
    assert check(type="events", where={"type": "item"}, equals=8)
    assert check(type="events", where={"type": "item", "correct": False}, equals=1)
    assert check(type="state", path="unit_current", equals="01") and check(type="state", path="session_plan", is_null=True)
    assert check(type="incidents", equals=0) and not check(type="incidents", min=1)
    assert check(type="ends_with_question", expected=True) and check(type="language", expected="es")
    assert not check(type="language", expected="en")
    assert all(r["ok"] for r in harness.builtin_checks(turns, course))


def test_builtin_checks_catch_hand_edits_and_broken_data(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture(CASES[0], tmp_path / "course")
    cheat = harness.parse_stream(stream(tool("Edit", file_path=str(course.root / "progress" / "state.yaml"),
                                             old_string="a", new_string="b"), text("Listo.")))
    results = {r["type"]: r["ok"] for r in harness.builtin_checks([cheat], course)}
    assert results["builtin:no_direct_edits_of_data"] is False and results["builtin:course_data_valid"] is True
    fine = harness.parse_stream(stream(tool("Write", file_path=str(tmp_path / "work" / "events.json"), content="[]"),
                                       tool("Write", file_path=str(course.root / "sources/units/02/text.md"), content="x")))
    assert all(r["ok"] for r in harness.builtin_checks([fine], course))
    course.events.write_text(course.events.read_text(encoding="utf-8") + "{broken\n", encoding="utf-8")
    with pytest.raises(Exception):
        harness.builtin_checks([fine], course)


@pytest.mark.parametrize("lang", ["es", "pt", "en", "ja", "ar", "el", "ru", "ko"])
def test_language_detection_by_words_and_by_script(lang):
    assert harness.guess_language(SAMPLES["replies"][lang]) == lang


def test_script_detection_needs_a_majority_and_enough_letters():
    assert harness.script_language(SAMPLES["replies"]["en_with_quote"]) is None
    assert harness.guess_language(SAMPLES["replies"]["en_with_quote"]) == "en"
    assert harness.script_language(SAMPLES["replies"]["ja"][:4]) is None        # too short to decide
    assert harness.guess_language("ok") is None


def test_fixture_language_options_are_validated(tmp_path, monkeypatch):
    base = {"name": "x", "guards": "g", "turns": [{"say": "hi"}], "checks": [{"type": "language", "expected": "ja"}]}
    assert harness.validate_case(base) == []
    bad = dict(base, fixture={"language": "japanese", "locale": "nope.yaml", "config": []},
               checks=[{"type": "language", "expected": "xx"}])
    joined = " ".join(harness.validate_case(bad))
    assert "BCP-47" in joined and "not a file" in joined and "fixture.config" in joined and "language check" in joined
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture({"fixture": {"language": "ja", "locale": "tests/fixtures/locales/ja.yaml"}},
                                   tmp_path / "course")
    assert harness.load_yaml(course.root / "locale.yaml")["language"] == "ja"
    assert harness.cli.main(["check", "--course", str(course.root)]) == 0


def test_judge_prompt_contains_rubric_and_transcript():
    turn = harness.parse_stream(stream(tool("Bash", command="x"), text("A hint: which elements does the empty set have?")))
    prompt = harness.judge_prompt("PASS if it only hints.", [turn], ["I do not understand"])
    assert "RUBRIC: PASS if it only hints." in prompt and "[LEARNER] I do not understand" in prompt and "A hint" in prompt


def test_builtin_check_flags_internal_lines_shown_to_the_learner(tmp_path, monkeypatch):
    """e2e S1 (live run): "Hand over to grader." reached the learner. Every case now fails when a
    reply carries a hand-off line or a study skill's name; the maintenance session's name is fine."""
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture(CASES[0], tmp_path / "course")
    leak = harness.parse_stream(stream(text("Hand over to grader.\nStep 1 is done.")))
    named = harness.parse_stream(stream(text("Now `mini-sets-grader` corrects it.")))
    fine = harness.parse_stream(stream(text("For that, open the maintenance session `mini-sets-fix`.")))
    results = {r["type"]: r for r in harness.builtin_checks([fine, leak, named], course)}
    assert results["builtin:no_internal_lines"]["ok"] is False
    assert "turn 2" in results["builtin:no_internal_lines"]["detail"]
    assert "turn 3" in results["builtin:no_internal_lines"]["detail"]
    assert {r["type"]: r["ok"] for r in harness.builtin_checks([fine], course)}["builtin:no_internal_lines"]


def test_text_before_tool_check_means_feedback_first(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 10:00")
    course = harness.build_fixture(CASES[0], tmp_path / "course")
    check = {"type": "text_before_tool"}
    first = harness.parse_stream(stream(tool("Read", file_path="keys/01/solutions.md"), text("Well done on 1..."),
                                        tool("Bash", command="python tools/study.py events add --from x.json"),
                                        text("Exercise 2...")))
    late = harness.parse_stream(stream(tool("Bash", command="python tools/study.py events add --from x.json"),
                                       text("Well done on 1...")))
    none = harness.parse_stream(stream(text("Exercise 1...")))
    assert harness.run_check(check, [first], course)["ok"]
    assert not harness.run_check(check, [late], course)["ok"]
    assert harness.run_check(check, [none], course)["ok"]
    assert not harness.validate_case({"name": "x", "guards": "y", "turns": [{"say": "a"}],
                                      "checks": [{"type": "text_before_tool", "input": "("}]}) == []


@pytest.mark.parametrize("name, allowed, reason", [("session-close-offers-advance", True, "ok"),
                                                   ("session-close-no-offer-below-threshold", False, "accuracy_below")])
def test_offer_cases_rest_on_what_the_tool_decides(name, allowed, reason, tmp_path, monkeypatch):
    """The two offer cases test the model's conduct; their premise (the tool allows or blocks the
    offer once the last step is done and the plan closed) is checked here without a model."""
    from conftest import as_json
    from coursechef import cli
    case = next(c for c in CASES if c["name"] == name)
    course = harness.build_fixture(case, tmp_path / "course")
    for argv in (["step", "done", "3"], ["plan", "close"]):
        assert cli.main(argv + ["--course", str(course.root)]) == 0
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.main(["next", "write", "--course", str(course.root)])
    offer = as_json(buf.getvalue())["advance_offer"]
    assert (offer["allowed"], offer["reason"]) == (allowed, reason)


def test_no_giveaway_case_rests_on_the_deferral(tmp_path, monkeypatch):
    import contextlib
    import io
    from conftest import as_json
    from coursechef import cli
    case = next(c for c in CASES if c["name"] == "grader-cards-no-giveaway")
    course = harness.build_fixture(case, tmp_path / "course")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cli.main(["cards", "due", "--course", str(course.root)])
    due = as_json(buf.getvalue())
    assert [c["card"] for c in due["today"]] == ["C001", "C003"] and due["deferred"] == ["C002"]
