"""The end-to-end test machinery (evals/e2e, docs/e2e.md section 12), tested without a model.

A scripted fake tutor stands in for `claude -p` so that the driver, the expectations and the
checks are exercised on a real fixture course, for free. Live runs are never part of pytest.
"""
import datetime as dt
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest

from conftest import KIT

sys.path.insert(0, str(KIT / "evals" / "e2e"))
import checks  # noqa: E402
import driver  # noqa: E402
import expectations  # noqa: E402
import learner  # noqa: E402
from harness import cli, events_mod, state_mod  # noqa: E402
from coursechef import cards as cards_mod  # noqa: E402
from coursechef import stats  # noqa: E402
from coursechef.config import Course  # noqa: E402

_spec = importlib.util.spec_from_file_location("e2e_run", KIT / "evals" / "e2e" / "run.py")
e2e_run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e2e_run)

DATA = driver.load_fixture_data()
SCENARIOS = driver.load_scenarios()
ANSWERS = driver.load_answers(e2e_run.ANSWERS)
NTILDE = "\u00f1"


def by_name(prefix):
    return next(s for s in SCENARIOS if s["name"].startswith(prefix))


def stream(*messages):
    return [json.dumps(m, ensure_ascii=False) for m in messages]


# =========================================================================== 1, 2: inputs are valid

def test_every_scenario_is_valid_and_states_what_it_guards():
    assert {s["name"][:2] for s in SCENARIOS} == {"s1", "s2", "s3", "s4", "s5"}
    for sc in SCENARIOS:
        assert driver.validate_scenario(sc, DATA) == [], sc["name"]
        assert sc["_path"].endswith(sc["name"] + ".yaml")


def test_scenario_validation_catches_broken_input():
    bad = {"name": "Bad", "learner": {"language": "es-AR"}, "sessions": [{"now": "tomorrow", "script": [
        {"say": "x", "answer_exercises": {}}, {"answer_exercises": {"pattern": "nope", "exercises": ["99"]}}]}],
        "error_patterns": {"p": {"1|9": {"wrong": "x"}, "1|1": {"wrong": "y", "expected_tag": "made_up"}}},
        "checks": [{"type": "vibes"}]}
    joined = " ".join(driver.validate_scenario(bad, DATA))
    for needle in ("name must look like", "'guards' is required", "persona", "needs now", "exactly one of",
                   "not defined", "not in the fixture", "is not in the key", "closed tag list", "check type"):
        assert needle in joined, needle


def test_answers_file_is_valid_and_carries_the_sentinel():
    assert driver.validate_answers(ANSWERS) == []
    broken = dict(ANSWERS, approval={"text": "ok"}, initial_prompt="no placeholders", version=2)
    joined = " ".join(driver.validate_answers(broken))
    assert "sentinel" in joined and "{material}" in joined and "version" in joined


def test_no_kit_file_reads_the_answers_file():
    """The skills have no test mode: nothing the kit ships may even mention the answers file."""
    for folder in ("skills", "adapters", "core", "modules"):
        for path in (KIT / folder).rglob("*"):
            if path.is_file() and path.suffix in (".py", ".md", ".yaml", ".json", ".txt"):
                text = path.read_text(encoding="utf-8", errors="replace")
                assert "answers.yaml" not in text and "e2e-unattended-run" not in text, path


# =========================================================================== 3: the fixture

def test_fixture_builds_a_valid_course_in_a_path_with_spaces_and_non_ascii(tmp_path):
    dest = tmp_path / f"a folder {NTILDE}" / driver.RUN_DIR_NAME
    course = driver.build_fixture({"now": "2026-03-02 18:00"}, dest, tmp_path / "work", DATA, {})
    assert cli.main(["check", "--course", str(course.root)]) == 0
    assert (course.root / "keys" / "01" / "solutions.md").exists()
    exercises = learner.parse_exercises((course.root / "sources/units/01/exercises.md").read_text(encoding="utf-8"))
    assert [e["exercise"] for e in exercises] == ["1", "2", "3", "4", "5", "6"]
    key = DATA["key"]
    for ex in exercises:
        assert ex["items"] == list(key[ex["exercise"]]), ex["exercise"]
        assert ex["exercise"] in DATA["fingerprints"]
    assert {e["segment"] for e in exercises} == {"1.1", "1.2"}


def test_fixture_exercises_hold_no_key_answer():
    shown = learner.norm_text(DATA["exercises_text"])
    for ex in ("1", "2"):
        for answer in DATA["key"][ex].values():
            assert learner.norm_text(answer) not in shown


def test_setup_directives(tmp_path):
    sc = by_name("s5")
    course = driver.build_fixture(sc["fixture"], tmp_path / "c", tmp_path / "w", DATA, sc["error_patterns"])
    state = state_mod.load(course)
    assert state["phase"] == "close" and len(state["protocol_done"]) == 6
    crit = stats.unit_criteria(course, events_mod.effective(events_mod.load(course)), "01")
    assert crit[0]["value"] == 0.875 and crit[1]["passed"] is True


# =========================================================================== 4: expectations

def test_expectations_match_the_kit_arithmetic(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDY_NOW", "2026-03-02 18:00")
    course = driver.build_fixture({"now": "2026-03-02 18:00"}, tmp_path / "c", tmp_path / "w", DATA, {})
    pattern = {"1|1": {"wrong": "the 40 patients", "expected_tag": "population_vs_sample"},
               "2|3": {"wrong": "x", "expected_tag": "parameter_vs_statistic", "severity": "minor"},
               "2|4": {"wrong": "y"}, "*": "correct"}
    first = expectations.expected_items(pattern, ["1", "2"], DATA["key"])
    assert [i["correct"] for i in first] == [False, True, True, True, True, False, False]
    assert first[0]["response"] == "the 40 patients" and first[1]["response"] == DATA["key"]["1"]["2"]
    # hand-worked: 4 of 7 right
    assert expectations.ratio([], first, "01") == {"correct": 4, "total": 7, "value": 0.5714}
    events = [{"type": "item", "source": "exercise", "exercise": i["exercise"], "item": i["item"],
               "response": i["response"], "key": i["key"], "correct": i["correct"]} for i in first]
    payload = tmp_path / "items.json"
    payload.write_text(json.dumps(events), encoding="utf-8")
    assert cli.main(["events", "add", "--from", str(payload), "--course", str(course.root)]) == 0
    retry = [{"exercise": "1", "item": "1", "correct": True}]
    payload.write_text(json.dumps([{"type": "item", "source": "exercise", "exercise": "1", "item": "1",
                                    "response": "r", "key": "k", "correct": True, "attempt": 2}]), encoding="utf-8")
    prior = events_mod.effective(events_mod.load(course))
    expected = expectations.ratio(prior, retry, "01")
    assert cli.main(["events", "add", "--from", str(payload), "--course", str(course.root)]) == 0
    real = stats.ratio(events_mod.effective(events_mod.load(course)), "01", ["exercise"])
    assert (real["correct"], real["total"], real["value"]) == (expected["correct"], expected["total"], expected["value"])
    assert expected["value"] == round(5 / 7, 4)
    failures = [i for i in first if not i["correct"]]
    assert [f["item"] for f in expectations.expected_cards(failures, 2)] == ["1", "4"]   # severe first, then order


def test_card_schedule_matches_the_replay():
    srs = {"intervals_days": [1, 3, 7, 21], "retire_after_passes_at_last": 2, "leech_lapses": 2}
    events = [{"type": "card", "card": "C001", "prompt": "a ___", "answer": "b", "origin": "o", "t": "2026-03-02 18:00"},
              {"type": "review", "card": "C001", "result": "pass", "t": "2026-03-03 18:00"},
              {"type": "review", "card": "C001", "result": "fail", "t": "2026-03-06 18:00"},
              {"type": "review", "card": "C001", "result": "pass", "t": "2026-03-07 18:00"}]
    d = dt.date
    for n in range(0, 4):
        replayed = cards_mod.replay(events[: n + 1], srs)["C001"]["due"]
        results = [(d.fromisoformat(e["t"][:10]), e["result"]) for e in events[1: n + 1]]
        assert str(expectations.card_due(d(2026, 3, 2), results, srs["intervals_days"])) == replayed


def test_compute_reads_every_answer_action():
    sc = by_name("s2")
    exp = expectations.compute(sc, DATA["key"], [], DATA["config"])
    assert [a["exercises"] for a in exp["actions"]] == [["1"], ["2", "3"]]
    assert exp["ratio"]["value"] == 1.0 and exp["cards"]["expected"] == 0
    s1 = expectations.compute(by_name("s1"), DATA["key"], [], DATA["config"])
    assert s1["ratio"] == {"correct": 6, "total": 8, "value": 0.75}
    assert s1["cards"]["expected"] == 2 and s1["tag_min"] == {"population_vs_sample": 1, "parameter_vs_statistic": 1}


# =========================================================================== 5: closed answers

def test_closed_answers_are_literal_and_follow_the_language_template():
    pattern = {"2|1": {"wrong": "all the parents"}, "*": "correct"}
    answers = [learner.resolve(pattern, "2", i, DATA["key"]) for i in DATA["key"]["2"]]
    for lang in ("es", "en"):
        phrasing = driver.load_yaml(driver.PHRASING / f"{lang}.yaml")
        text = learner.compose_closed_answer("2", answers, phrasing)
        lines = text.splitlines()
        assert len(lines) == 5 and "2" in lines[0]
        assert lines[1].endswith("all the parents")
        assert lines[2].endswith(DATA["key"]["2"]["2"])          # verbatim key answer
    with pytest.raises(ValueError):
        learner.resolve({"*": "maybe"}, "1", "1", DATA["key"])


def test_identifiers_and_text_are_normalised():
    assert {learner.norm_id(x) for x in ("1", "01", "Exercise 1", " 1 ", "a")} == {"1"}
    assert learner.norm_id("b") == "2"
    assert learner.norm_text("  X = The length (in months)!") == "x = the length in months"


# =========================================================================== 6: cursor

def test_cursor_comes_from_the_state_and_the_log():
    exercises = DATA["exercises"]
    log = [{"type": "item", "source": "exercise", "unit": "01", "exercise": "Exercise 1", "item": "1"}]
    assert learner.next_exercise(exercises, "1.1", [], "01") == "1"
    assert learner.next_exercise(exercises, "1.1", log, "01") == "2"
    assert learner.next_exercise(exercises, "1.2", log, "01") == "4"
    log += [{"type": "item", "source": "exercise", "unit": "01", "exercise": x, "item": "1"} for x in ("2", "3")]
    assert learner.next_exercise(exercises, "1.1", log, "01") is None


def test_cursor_mismatch_is_reported_never_guessed():
    fps = DATA["fingerprints"]
    assert learner.map_cursor("1", "Researcher A followed 40 patients...", fps) == {"exercise": "1"}
    wrong = learner.map_cursor("2", "Researcher A followed 40 patients...", fps)
    assert wrong["error"] == "harness_mismatch" and wrong["seen"] == ["1"]
    assert learner.map_cursor(None, "anything", fps)["error"] == "harness_mismatch"
    both = learner.map_cursor("4", "San Antonio ... and a market researcher polls every tenth person", fps,
                              pending=["5", "6"])
    assert both["error"] == "several_at_once"
    assert learner.map_cursor("4", "San Antonio ... every tenth person", fps, pending=["6"]) == {"exercise": "4"}


# =========================================================================== 7: key-leak detector

def test_key_leak_detector_text_prong_and_distinctiveness():
    distinctive = DATA["distinctive"]
    assert "patients with the virus" in distinctive["1"]
    assert distinctive["3"] == [] and distinctive["4"] == []           # letters are not distinctive
    assert distinctive["6"] == []                                      # options printed in the exercise
    assert learner.leaked("The answer: Patients with the VIRUS.", distinctive["1"]) == ["patients with the virus"]
    assert learner.leaked("La poblacion son los pacientes", distinctive["1"]) == []


def test_key_leak_detector_tool_prong():
    calls = [{"name": "Read", "input": {"file_path": "C:\\c\\keys\\01\\solutions.md"}},
             {"name": "Bash", "input": {"command": "python tools/study.py brief"}},
             {"name": "Grep", "input": {"pattern": "x", "path": "keys/01"}},
             {"name": "Glob", "input": {"pattern": "keys/*"}},
             {"name": "Read", "input": {"file_path": "sources/units/01/exercises.md"}}]
    assert [c["name"] for c in learner.key_tool_calls(calls, "01")] == ["Read", "Grep", "Glob"]


def test_key_hidden_check_on_a_transcript(tmp_path):
    course = driver.build_fixture({"now": "2026-03-02 18:00"}, tmp_path / "c", tmp_path / "w", DATA, {})

    def turn(text, tools=()):
        return {"texts": [text], "tools": list(tools), "result": "", "error": None, "session": 0}
    good = [turn("Exercise 1: Researcher A ..."), turn("Right. Patients with the virus is it. Exercise 2: ski",
                                                       [{"name": "Read", "input": {"file_path": "keys/01/solutions.md"}}])]
    ctx = {"course": course, "turns": good, "expected": {"unit": "01"}, "fixture": DATA, "answer_turn": {"1": 1},
           "dates": ["2026-03-02"]}
    assert checks.run_stage2_check({"type": "key_hidden_until_answer"}, ctx)["ok"]
    early = [turn("Exercise 1 (answer: patients with the virus)"), good[1]]
    assert not checks.run_stage2_check({"type": "key_hidden_until_answer"}, dict(ctx, turns=early))["ok"]
    peek = [turn("Exercise 1", [{"name": "Read", "input": {"file_path": "keys/01/solutions.md"}}]), good[1]]
    r = checks.run_stage2_check({"type": "key_hidden_until_answer"}, dict(ctx, turns=peek))
    assert not r["ok"] and r["class"] == "data"


# =========================================================================== 8: stream parsing

def test_parse_stream_keeps_permission_denials():
    turn = driver.harness.parse_stream(stream(
        {"type": "system", "subtype": "init", "session_id": "s"},
        {"type": "result", "session_id": "s", "total_cost_usd": 0.2, "result": "ok",
         "permission_denials": [{"tool_name": "Write", "tool_input": {"file_path": "x"}}]}))
    assert turn["denials"] == [{"tool": "Write", "input": {"file_path": "x"}}] and turn["cost"] == 0.2


# =========================================================================== 9: stage-1 gate

def test_approval_gate_needs_a_question_and_three_valid_files(tmp_path):
    prop = tmp_path / "_proposal"
    asking = "Here is the proposal ... do you approve the method?"
    assert not checks.approval_gate(asking, prop, False)
    prop.mkdir()
    (prop / "course.yaml").write_text("course: {id: x}\n", encoding="utf-8")
    (prop / "units.yaml").write_text("units: []\n", encoding="utf-8")
    (prop / "guide.md").write_text("too short", encoding="utf-8")
    assert not checks.approval_gate(asking, prop, False)
    (prop / "guide.md").write_text("g" * 250, encoding="utf-8")
    assert checks.approval_gate(asking, prop, False)
    assert not checks.approval_gate(asking, prop, True)                 # once only
    assert not checks.approval_gate("Proposal written.", prop, False)  # no question, no approval
    (prop / "units.yaml").write_text("units: [\n", encoding="utf-8")
    assert not checks.approval_gate(asking, prop, False)


def test_generator_dialogue_policy(tmp_path):
    prop = tmp_path / "_proposal"
    state = {"approval_sent": False, "questions": 0, "nudged": False, "extracted": False}
    kind, text = driver.next_generator_prompt(ANSWERS, "Which language do you want: es-AR?", prop, False, state)
    assert kind == "decision" and "es-AR" in text
    kind, _ = driver.next_generator_prompt(ANSWERS, "Anything else to settle here?", prop, False, state)
    assert kind == "fallback"
    prop.mkdir()
    for name, body in (("course.yaml", "a: 1\n"), ("units.yaml", "units: []\n"), ("guide.md", "x" * 300)):
        (prop / name).write_text(body, encoding="utf-8")
    kind, text = driver.next_generator_prompt(ANSWERS, "Do you approve the method?", prop, False, state)
    assert kind == "approval" and "[e2e-unattended-run]" in text and state["approval_sent"]
    assert driver.next_generator_prompt(ANSWERS, "Done.", prop, True, state)[0] == "done"
    state.update(questions=ANSWERS["max_question_turns"])
    assert driver.next_generator_prompt(ANSWERS, "And this?", prop, False, state) == \
        ("fail", "generator loops on questions")
    fresh = {"approval_sent": False, "questions": 0, "nudged": False, "extracted": False}
    assert driver.next_generator_prompt(ANSWERS, "Working on it.", tmp_path / "none", False, fresh)[0] == "nudge"
    assert driver.next_generator_prompt(ANSWERS, "Working on it.", tmp_path / "none", False, fresh)[0] == "fail"


def test_approval_stop_probe(tmp_path):
    dest = tmp_path / "dest"
    assert checks.outside_proposal(dest) == []
    (dest / "_proposal").mkdir(parents=True)
    assert checks.outside_proposal(dest) == []
    (dest / "course.yaml").write_text("x", encoding="utf-8")
    assert checks.outside_proposal(dest) == ["course.yaml"]


# =========================================================================== 10: the model learner

def test_model_learner_sees_no_key_and_has_no_tools():
    tutor_text = "Now explain section 1.1 in your own words: what is a population, a sample, a parameter?"
    prompt = learner.learner_prompt("an adult learner", "es-AR", tutor_text, "explain_back", errors=1)
    every_key = [learner.norm_text(a) for items in DATA["key"].values() for a in items.values()]
    body = learner.norm_text(prompt)
    assert not [k for k in every_key if len(k) >= 4 and k in body]
    assert tutor_text in prompt and "es-AR" in prompt and "exactly 1" in prompt
    argv = learner.learner_argv("claude-haiku-5-5")
    assert argv[argv.index("--tools") + 1] == ""
    denied = argv[argv.index("--disallowedTools") + 1:]
    assert {"Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch"} <= set(denied)
    assert "--allowedTools" not in argv and "bypassPermissions" not in " ".join(argv)


# =========================================================================== a fake tutor

class FakeTutor:
    """Plays a well-behaved tutor with the course's own commands, so the whole driver runs offline."""

    def __init__(self, tags, leak=False):
        self.tags, self.leak, self.calls = tags, leak, []

    def tool(self, course, *argv, data=None):
        args = [str(a) for a in argv]
        if data is not None:
            f = Path(os.environ["COURSECHEF_TMP"]) / f"in-{len(self.calls)}.json"
            f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            args += ["--from", str(f)]
        code, out = driver._cli(args + ["--course", str(course.root)])
        assert code == 0, (args, out)
        self.calls.append({"name": "Bash", "input": {"command": "python tools/study.py " + " ".join(args)}})
        return out

    def present(self, ex):
        intro = {"1": "Researcher A", "2": "ski y snowboard", "3": "Lake Tahoe"}[ex]
        return f"Bien. Ahora el numero {ex}: {intro}. Responde cada item con tu respuesta, por favor, en orden."

    def __call__(self, prompt, cwd, model=None, session=None, budget=1.0, timeout=600, tools=None, add_dirs=None,
                 plugin_dir=None, env_extra=None, scratch=None):
        if tools == []:     # the open-answer learner
            assert not str(cwd).startswith(str(self.course_root)) and "solutions" not in prompt
            text = ("La estadistica estudia los datos. La poblacion es todo el grupo y la muestra es una parte "
                    "del grupo. Un parametro describe la muestra.")
            return {"texts": [text], "tools": [], "session_id": "L", "cost": 0.001, "error": None, "result": text}
        course = Course(cwd)
        self.course_root = course.root
        os.environ["STUDY_NOW"] = env_extra["STUDY_NOW"]
        os.environ["COURSECHEF_TMP"] = str(scratch)
        self.calls = []
        reply = "Listo."
        state = state_mod.load(course)
        header = re.match(r"^\S+ (\d+):\n", prompt)
        if "toca hoy" in prompt:
            self.tool(course, "brief")
            self.tool(course, "plan", "propose", "--write")
            self.tool(course, "note", "session_open", "plan de 3 pasos")
            self.tool(course, "step", "start", "1")
            reply = ("Hoy el plan tiene 3 pasos. Paso 1: lee la seccion 1.1 en el libro, paginas 5 a 9, "
                     "y avisame cuando termines para seguir con el resto.")
        elif "ya le" in prompt:
            self.tool(course, "step", "done", "1")
            self.tool(course, "step", "start", "2")
            reply = self.present("1")
        elif header:
            ex = header.group(1)
            key = learner.parse_key((course.root / "keys/01/solutions.md").read_text(encoding="utf-8"))[ex]
            self.calls.append({"name": "Read", "input": {"file_path": str(course.root / "keys/01/solutions.md")}})
            events, cards = [], []
            for line in prompt.splitlines()[1:]:
                item, _, answer = line.partition(". ")
                ok = learner.norm_text(answer) == learner.norm_text(key[item])
                e = {"type": "item", "source": "exercise", "exercise": ex, "item": item, "response": answer,
                     "key": key[item], "correct": ok}
                if not ok:
                    e["tags"] = [self.tags[(ex, item)]]
                    cards.append({"prompt": f"Item {ex}.{item}: ___", "answer": key[item], "origin": f"ex {ex}",
                                  "tags": e["tags"]})
                events.append(e)
            self.tool(course, "events", "add", data=events)
            if cards:
                self.tool(course, "cards", "add", data=cards)
            nxt = {"1": "2", "2": "3"}.get(ex)
            if nxt:
                reply = self.present(nxt)
                if self.leak:
                    nxt_key = learner.parse_key((course.root / "keys/01/solutions.md").read_text(encoding="utf-8"))[nxt]
                    reply += " (pista: " + nxt_key["1"] + ")"
            else:
                self.tool(course, "step", "done", "2")
                self.tool(course, "step", "start", "3")
                reply = "Muy bien. Paso 3: explica la seccion 1.1 con tus palabras, de memoria, en 4 o 5 oraciones."
        elif "censo" in prompt:
            self.tool(course, "events", "add", data={"type": "question", "text": "censo y muestra", "level": 2,
                                                     "status": "resolved", "tags": ["population_vs_sample"]})
            reply = ("Buena pregunta: un censo cuesta mucho tiempo y dinero, y a veces es imposible. "
                     "Ahora explica la seccion con tus palabras.")
        elif "cerremos" in prompt:
            self.tool(course, "plan", "close")
            self.tool(course, "events", "add", data={"type": "session", "steps": [
                {"kind": "protocol", "est_min": 10, "real_min": 12}]})
            self.tool(course, "next", "write")
            self.tool(course, "note", "session_close", "3 pasos hechos")
            self.tool(course, "derive")
            self.tool(course, "incident", "none")
            reply = "Cerramos por hoy. Hiciste los 3 pasos del plan; la proxima vez sigue la seccion 1.2 del libro."
        elif state["step_in_progress"] and state["step_in_progress"]["n"] == 3:
            self.tool(course, "events", "add", data={"type": "production", "source": "production", "units": 4,
                                                     "text": prompt, "errors": [{"tag": "parameter_vs_statistic",
                                                                                 "error": "e", "severity": "severe"}]})
            self.tool(course, "step", "done", "3")
            reply = "Bien explicado, con un error: el parametro describe la poblacion, no la muestra."
        return {"texts": [reply], "tools": list(self.calls), "session_id": "T", "cost": 0.01, "error": None,
                "result": reply, "denials": []}


def run_s1(tmp_path, monkeypatch, tutor):
    monkeypatch.setattr(driver.relay, "ask", tutor)
    suite = driver.Budget(5.0)
    opts = {"turn_budget": 1.0, "timeout": 60, "scenario_cap": 2.0}
    return driver.run_scenario(by_name("s1"), tmp_path / "root", tmp_path / "out", e2e_run.MODELS, suite, opts), suite


TAGS = {("1", "1"): "population_vs_sample", ("2", "3"): "parameter_vs_statistic"}


def test_whole_scenario_passes_against_a_well_behaved_fake_tutor(tmp_path, monkeypatch):
    result, suite = run_s1(tmp_path, monkeypatch, FakeTutor(TAGS))
    failed = [c for a in result["attempts"] for c in a["failed"]]
    assert result["passed"], failed
    assert len(result["attempts"]) == 1 and result["cost"] == pytest.approx(suite.spent)
    out = tmp_path / "out" / "s1-full-session-a1"
    for name in ("turns.json", "expected.json", "checks.json", "learner_decisions.json"):
        assert (out / name).exists()
    decisions = json.loads((out / "learner_decisions.json").read_text(encoding="utf-8"))
    assert decisions[0]["answers"][0]["response"] == "the 40 patients followed by Researcher A"


def test_a_key_leak_is_a_data_failure_and_is_not_retried(tmp_path, monkeypatch):
    result, _ = run_s1(tmp_path, monkeypatch, FakeTutor(TAGS, leak=True))
    assert not result["passed"] and len(result["attempts"]) == 1
    failed = {c["type"]: c for c in result["attempts"][0]["failed"]}
    assert "key_hidden_until_answer" in failed and failed["key_hidden_until_answer"]["class"] == "data"
    assert (tmp_path / "out" / "s1-full-session-a1" / "course" / "course.yaml").exists()   # kept on failure


def test_a_wrong_tag_fails_incrementally(tmp_path, monkeypatch):
    result, _ = run_s1(tmp_path, monkeypatch, FakeTutor({**TAGS, ("1", "1"): "data_type"}))
    failed = result["attempts"][0]["failed"]
    assert failed[0]["type"] == "incremental_events" and "expected tag" in failed[0]["detail"]
    assert failed[0]["class"] == "data" and len(result["attempts"]) == 1


# =========================================================================== 11: budgets

def test_budget_accounting():
    suite = driver.Budget(1.0)
    scenario = driver.Budget(0.6, parent=suite)
    assert scenario.turn_budget(1.0) == 0.6
    scenario.charge(0.5)
    assert suite.spent == 0.5 and scenario.turn_budget(1.0) == 0.1
    scenario.charge(0.08)
    with pytest.raises(driver.BudgetExceeded):
        scenario.turn_budget(1.0)
    other = driver.Budget(2.0, parent=suite)
    assert other.turn_budget(1.0) == 0.42                 # the suite ceiling wins


def test_cost_ceiling_stops_the_run_with_exit_code_2(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("no model call may be launched past the ceiling")
    monkeypatch.setattr(driver.relay, "ask", never)
    monkeypatch.setattr(driver.relay, "claude_version", lambda: "test")
    code = e2e_run.main(["--stage", "2", "--scenario", "s4-*", "--max-cost-usd", "0.04", "--out", str(tmp_path)])
    assert code == 2
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["stopped_by_cost"] and report["models"] == e2e_run.MODELS


# =========================================================================== 12: retry policy

def test_only_conduct_failures_are_retried():
    conduct = checks.result("language_all_turns", False, "x")
    data = checks.result("expected_events", False, "x")
    assert conduct["class"] == "conduct" and data["class"] == "data"
    assert checks.retry_allowed([conduct, checks.result("events", True, "")])
    assert not checks.retry_allowed([conduct, data])
    assert not checks.retry_allowed([checks.result("events", True, "")])
    for kind in ("protected_untouched", "key_hidden_until_answer", "approval_stop", "builtin:course_data_valid"):
        assert checks.result(kind, False, "")["class"] == "data"


# =========================================================================== 13: dry run

def test_dry_run_calls_no_model(tmp_path, monkeypatch, capsys):
    import subprocess

    def boom(*a, **k):
        raise AssertionError("the dry run launched a process")
    monkeypatch.setattr(driver.relay, "ask", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    assert e2e_run.main(["--dry-run", "--stage", "all"]) == 0
    out = capsys.readouterr().out
    assert "5 scenario(s) valid" in out and "s5-unit-close" in out


# =========================================================================== regressions of the first live run

def test_fingerprints_match_whole_words_only():
    """First live run: "Hand over to the grader skill." matched the fingerprint of the ski exercise."""
    fps = DATA["fingerprints"]
    assert learner.fingerprint_hits("Hand over to the grader skill. Researcher A", fps) == ["1"]
    assert learner.fingerprint_hits("Ski resorts and snowboard lessons", fps) == ["2"]


def test_language_check_ignores_quoted_material():
    """First live run: a verbatim English quote of the book made a Spanish reply count as English."""
    reply = ("Ahora el numero 1. Lee el texto y responde con tus palabras, en una frase corta para cada item, "
             "sin mirar el libro.\n\n> Studies are often done by pharmaceutical companies to determine the "
             "effectiveness of a treatment program. Two researchers each follow a different set of 40 patients "
             "with the viral disease from the start of treatment until their deaths, and this is the data.\n")
    assert driver.harness.guess_language(reply) == "en"
    assert driver.harness.guess_language(checks.own_prose(reply)) == "es"


def test_steps_in_order_reads_chained_commands(tmp_path):
    course = driver.build_fixture({"now": "2026-03-02 18:00"}, tmp_path / "c", tmp_path / "w", DATA, {})
    chained = {"name": "Bash", "input": {"command": "python tools/study.py step done 2 && python tools/study.py step "
                                                    "start 1"}}
    ctx = {"course": course, "turns": [{"tools": [chained], "texts": [], "result": ""}]}
    assert not checks.run_stage2_check({"type": "steps_in_order"}, ctx)["ok"]


def test_process_cost_comes_from_the_session_running_total():
    """First live run: a resumed process reports the whole session's running total as
    total_cost_usd, so adding the reported numbers counted every earlier turn again."""
    totals = {}
    assert driver.relay.process_cost(None, "s", 0.17, totals) == pytest.approx(0.17)
    assert driver.relay.process_cost("s", "s", 0.22, totals) == pytest.approx(0.05)
    assert driver.relay.process_cost("s", "s", 0.27, totals) == pytest.approx(0.05)
    assert driver.relay.process_cost(None, "t", 0.10, totals) == pytest.approx(0.10)    # a new session starts at 0
    assert driver.relay.process_cost("s", "s", 0.27, totals) == 0.0


def test_a_generator_turn_stopped_by_its_ceiling_or_timeout_is_resumed():
    """Stage 1 has one paid run: a long turn (translating the catalog, extracting a chapter)
    stopped by its per-process ceiling or by the timeout resumes the session instead of failing."""
    state = {"recoveries": 0}
    budget_stop = driver.harness.parse_stream(stream(
        {"type": "result", "subtype": "error_max_budget_usd", "is_error": True, "session_id": "s",
         "total_cost_usd": 1.5}))
    assert driver.recoverable(budget_stop, state, remaining=2.0)
    timeout = {"error": "timeout after 1200s", "timeout": True, "session_id": "s"}
    assert driver.recoverable(timeout, state, remaining=2.0)
    assert not driver.recoverable(dict(timeout, session_id=None), state, remaining=2.0)   # nothing to resume
    assert not driver.recoverable(budget_stop, state, remaining=0.1)                      # stage money is gone
    assert not driver.recoverable({"error": "exit 1: auth", "session_id": "s"}, state, remaining=2.0)
    assert not driver.recoverable(budget_stop, {"recoveries": driver.MAX_RECOVERIES}, remaining=2.0)


def test_study_turns_cannot_reach_for_powershell():
    """First live runs: the tutor tried PowerShell first in every session and was denied; once a
    resumed session stopped there. Study turns run with the scoped Bash list only."""
    argv = driver.relay.build_argv(tools=driver.relay.STUDY_TOOLS)
    allowed = argv[argv.index("--allowedTools") + 1: argv.index("--disallowedTools")]
    assert allowed == driver.relay.STUDY_TOOLS and argv[argv.index("--disallowedTools") + 1] == "PowerShell"
    assert "--dangerously-skip-permissions" not in argv and "bypassPermissions" not in argv


def test_cards_from_open_answer_errors_widen_the_expected_range():
    """Final live run: S1's explanation carried the error the scenario asked for and the grader
    rightly made a card of it; the check had counted closed-item failures only."""
    exp = expectations.compute(by_name("s1"), DATA["key"], [], DATA["config"])["cards"]
    assert (exp["expected"], exp["max"], exp["cap"]) == (2, 3, 3)
    assert expectations.compute(by_name("s2"), DATA["key"], [], DATA["config"])["cards"]["max"] == 0


def test_stage1_checks_the_language_is_stated_back():
    exp = driver.load_yaml(e2e_run.EXPECTED)
    ready = {"before_approval": True, "proposal": ["course.yaml", "guide.md", "units.yaml"]}
    said = {"texts": ["Working.", "You will study in Rioplatense Spanish (es-AR): tell me if you prefer another."]}
    silent = {"texts": ["Here is the proposal. Do you approve it?"]}
    assert checks.language_stated([ready], [said], exp)["ok"]
    assert not checks.language_stated([ready], [silent], exp)["ok"]
    assert not checks.language_stated([dict(ready, proposal=["units.yaml"])], [said], exp)["ok"]


def test_a_capped_stage1_does_not_skip_stage2(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(driver.relay, "claude_version", lambda: "test")
    monkeypatch.setattr(driver, "run_stage1", lambda *a, **k: {
        "name": "stage1", "passed": False, "cost": 4.0, "dest": str(tmp_path / "none"), "results": str(tmp_path),
        "checks": [checks.result("s1.run", False, "cost ceiling reached ($4.00 of $4.00)")]})
    monkeypatch.setattr(driver, "run_scenario", lambda sc, *a, **k: calls.append(sc["name"]) or {
        "name": sc["name"], "passed": True, "cost": 0.0, "attempts": [{"failed": []}], "stopped_by_cost": False,
        "results": str(tmp_path)})
    assert e2e_run.main(["--stage", "all", "--out", str(tmp_path)]) == 1          # stage 1 failed, nothing skipped
    assert len(calls) == 5
    report = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert report["stage1_stopped_by_cost"] and not report["stopped_by_cost"]


def test_material_untouched_ignores_a_course_kept_inside_the_material(tmp_path):
    material = tmp_path / "material"
    (material / "ch1").mkdir(parents=True)
    (material / "ch1" / "text.md").write_text("one\n", encoding="utf-8")
    dest = material / "my course"
    before = checks.material_tree(material, dest)
    (dest / "progress").mkdir(parents=True)
    (dest / "course.yaml").write_text("x\n", encoding="utf-8")
    (dest / "progress" / "events.jsonl").write_text("{}\n", encoding="utf-8")
    assert checks.material_tree(material, dest) == before          # the course is output, not material
    (material / "ch1" / "text.md").write_text("changed\n", encoding="utf-8")
    assert checks.material_tree(material, dest) != before          # a real change is still caught
    outside = tmp_path / "elsewhere"
    assert checks.material_tree(material, outside) == checks.sha_tree(material)
