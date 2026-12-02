"""The end-to-end driver: it plays the user, relays turns, reads the course between turns.

Stage 1 drives the generator skill (`claude -p --plugin-dir <kit>`) from a neutral folder:
`answers.yaml` supplies every answer and the approval, typed as ordinary user turns. The skill
has no test mode; nothing in the kit reads answers.yaml.

Stage 2 runs scenarios on a frozen fixture course: a scripted learner answers closed exercises
from the key and an error pattern, a cheap tool-less model writes open answers, and every turn
is checked against data computed before any model call (expectations.py).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "behavior"))
sys.path.insert(0, str(HERE))

import checks  # noqa: E402
import expectations  # noqa: E402
import harness  # noqa: E402
import learner  # noqa: E402
import relay  # noqa: E402
from harness import cli, events_mod, scaffold, state_mod  # noqa: E402
from coursechef.config import Course  # noqa: E402
from coursechef.io import dump_yaml, load_yaml  # noqa: E402

KIT = harness.KIT
FIXTURE = KIT / "examples" / "statistics-openstax" / "e2e" / "fixture"
SCENARIOS = HERE / "scenarios"
PHRASING = HERE / "phrasing"
ACTIONS = {"say", "expect_step", "answer_exercises", "open_answer", "answer_cards", "driver_check"}
SETUP_KEYS = {"now", "complete_protocol", "log_items"}
RUN_DIR_NAME = "course folder " + chr(0xF1)   # spaces and a non-ASCII letter on purpose (Windows paths)


class BudgetExceeded(Exception):
    pass


class ScenarioStop(Exception):
    """A failure that makes going on meaningless (it carries the check that failed)."""

    def __init__(self, check: dict):
        super().__init__(check["detail"])
        self.check = check


class Budget:
    """Dollar ceilings, checked before every process and passed to it as --max-budget-usd."""

    def __init__(self, cap: float, parent: "Budget | None" = None):
        self.cap, self.parent, self.spent = cap, parent, 0.0

    def remaining(self) -> float:
        own = self.cap - self.spent
        return min(own, self.parent.remaining()) if self.parent else own

    def turn_budget(self, per_turn: float, minimum: float = 0.05) -> float:
        left = self.remaining()
        if left < minimum:
            raise BudgetExceeded(f"cost ceiling reached (${self.spent:.2f} of ${self.cap:.2f})")
        return round(min(per_turn, left), 2)

    def charge(self, cost: float) -> None:
        self.spent += cost
        if self.parent:
            self.parent.charge(cost)


# =========================================================================== fixture

def load_fixture_data(base: Path = FIXTURE) -> dict:
    meta = load_yaml(base / "fixture.yaml")
    unit = str(meta["unit"])
    ex_text = (base / "extracted" / "sources" / "units" / unit / "exercises.md").read_text(encoding="utf-8")
    key = learner.parse_key((base / "extracted" / "keys" / unit / "solutions.md").read_text(encoding="utf-8"))
    return {"base": base, "unit": unit, "meta": meta, "exercises": learner.parse_exercises(ex_text),
            "exercises_text": ex_text, "key": key, "fingerprints": {str(k): v for k, v in meta["fingerprints"].items()},
            "distinctive": learner.distinctive_answers(key, ex_text),
            "config": load_yaml(base / "proposal" / "course.yaml")}


def _cli(argv: list[str]) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(argv)
    return code, buf.getvalue()


def _quiet(argv: list[str]) -> str:
    code, out = _cli(argv)
    if code:
        raise RuntimeError(f"fixture command failed ({code}): {argv}: {out[-300:]}")
    return out


def build_fixture(fixture: dict, dest: Path, work: Path, data: dict, patterns: dict,
                  language: str | None = None) -> Course:
    """Scaffold the frozen proposal with the current kit, copy the extraction, mark the unit
    extracted, then apply the scenario's setup (all through the course's commands).

    The scenario's `learner.language` is chosen at generation, as the generator would: the kit
    ships only the English catalog, so an English course needs no `--locale`; any other language
    is generated with the catalog frozen beside the proposal."""
    base = data["base"]
    os.environ["STUDY_NOW"] = fixture.get("now", "2026-03-02 18:00")
    os.environ["COURSECHEF_TMP"] = str(work)
    work.mkdir(parents=True, exist_ok=True)
    cfg = load_yaml(base / "proposal" / "course.yaml")
    cfg["course"]["material_root"] = str((KIT / data["meta"]["material"]).resolve())
    cfg["learner"]["language"] = language or cfg["learner"]["language"]
    config_path = work / "course.yaml"
    config_path.write_text(dump_yaml(cfg), encoding="utf-8")
    proposal = base / "proposal"
    locale = None if cfg["learner"]["language"].split("-")[0] == "en" else proposal / "locale.yaml"
    scaffold.new_course(str(config_path), str(proposal / "guide.md"), str(proposal / "units.yaml"), dest,
                        locale_path=str(locale) if locale else None)
    shutil.copytree(base / "extracted", dest, dirs_exist_ok=True)
    unit = data["unit"]
    ceiling = "[" + ", ".join(data["meta"]["ceiling"]) + "]"
    for argv in (["units", "set", unit, "extracted", "true"], ["units", "set", unit, "ceiling", ceiling]):
        _quiet(argv + ["--course", str(dest)])
    course = Course(dest)
    for n, step in enumerate(fixture.get("setup") or []):
        apply_setup(course, step, work, n, data, patterns)
    return course


def apply_setup(course: Course, step, work: Path, n: int, data: dict, patterns: dict) -> None:
    root = str(course.root)
    if isinstance(step, list):
        argv = [str(x) for x in step]
        if step and isinstance(step[-1], (dict, list)):
            payload = work / f"setup-{n}.json"
            payload.write_text(json.dumps(step[-1], ensure_ascii=False), encoding="utf-8")
            argv = [str(x) for x in step[:-1]] + ["--from", str(payload)]
        _quiet(argv + ["--course", root])
    elif "now" in step:
        os.environ["STUDY_NOW"] = step["now"]
    elif step.get("complete_protocol"):
        for _ in range(50):
            state = state_mod.load(course)
            if state.get("phase") != "study" and state.get("phase") != "close":
                break
            code, _out = _cli(["plan", "propose", "--write", "--course", root])
            if code:
                break
            plan = state_mod.load(course)["session_plan"]
            for s in plan["steps"]:
                _quiet(["step", "start", str(s["n"]), "--course", root])
                _quiet(["step", "done", str(s["n"]), "--course", root])
            _quiet(["plan", "close", "--course", root])
            if not checks_remaining(course):
                break
    elif step.get("log_items"):
        spec = step["log_items"]
        pattern = patterns.get(spec.get("pattern"), {}) if spec.get("pattern") else {}
        events = []
        for it in expectations.expected_items(pattern, [learner.norm_id(x) for x in spec["exercises"]], data["key"]):
            e = {"type": "item", "source": spec.get("source", "exercise"), "exercise": it["exercise"],
                 "item": it["item"], "response": it["response"], "key": it["key"], "correct": it["correct"]}
            if not it["correct"] and it.get("expected_tag"):
                e["tags"] = [it["expected_tag"]]
            events.append(e)
        payload = work / f"setup-{n}.json"
        payload.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
        _quiet(["events", "add", "--from", str(payload), "--course", root])
    else:
        raise ValueError(f"unknown setup step: {step!r}")


def checks_remaining(course: Course) -> bool:
    from coursechef import planner, units as units_mod
    return bool(planner.remaining(course, state_mod.load(course), units_mod.load_index(course)))


# =========================================================================== scenarios

def load_scenarios(folder: Path = SCENARIOS) -> list[dict]:
    out = []
    for path in sorted(folder.glob("*.yaml")):
        sc = load_yaml(path)
        sc["_path"] = str(path)
        sc.setdefault("name", path.stem)
        out.append(sc)
    return out


def _fixture_locale_language(data: dict) -> str:
    """Primary subtag of the catalog frozen beside the fixture proposal (the one non-English
    language a scenario can be generated in)."""
    return str((load_yaml(data["base"] / "proposal" / "locale.yaml") or {}).get("language", "")).split("-")[0]


def validate_scenario(sc: dict, data: dict | None = None) -> list[str]:
    data = data or load_fixture_data()
    name = sc.get("name", "?")
    problems = []
    if not re.fullmatch(r"s\d+-[a-z0-9-]+", str(name)):
        problems.append(f"{name}: name must look like s1-some-slug")
    if not sc.get("guards"):
        problems.append(f"{name}: 'guards' is required: what this scenario protects")
    if not (sc.get("learner") or {}).get("language") or not (sc.get("learner") or {}).get("persona"):
        problems.append(f"{name}: learner.language and learner.persona are required")
    elif not (PHRASING / f"{sc['learner']['language'].split('-')[0]}.yaml").is_file():
        problems.append(f"{name}: no phrasing file for {sc['learner']['language']}")
    elif sc["learner"]["language"].split("-")[0] not in ("en", _fixture_locale_language(data)):
        problems.append(f"{name}: the course can only be generated in English or in the language of the "
                        f"catalog frozen with the fixture proposal, not {sc['learner']['language']}")
    tags = data["config"]["method"]["error_tags"]
    patterns = sc.get("error_patterns") or {}
    for pname, pattern in patterns.items():
        problems += [f"{name}: {pname}: {p}" for p in learner.validate_pattern(pattern, data["key"], tags)]
    for step in (sc.get("fixture") or {}).get("setup") or []:
        if isinstance(step, dict):
            if not set(step) <= SETUP_KEYS:
                problems.append(f"{name}: unknown setup directive {sorted(step)}")
            if step.get("log_items") and step["log_items"].get("pattern") not in (None, *patterns):
                problems.append(f"{name}: setup pattern {step['log_items']['pattern']!r} is not defined")
        elif not isinstance(step, list):
            problems.append(f"{name}: setup entries are argument lists or directives")
    sessions = sc.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        problems.append(f"{name}: 'sessions' must be a non-empty list")
        sessions = []
    for i, session in enumerate(sessions):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", str(session.get("now", ""))):
            problems.append(f"{name}: session {i + 1} needs now: 'YYYY-MM-DD HH:MM'")
        for action in session.get("script") or []:
            keys = set(action) & ACTIONS
            if len(keys) != 1:
                problems.append(f"{name}: each script action has exactly one of {sorted(ACTIONS)}: {action}")
                continue
            spec = action[next(iter(keys))]
            if "answer_exercises" in action:
                if spec.get("pattern") and spec["pattern"] not in patterns:
                    problems.append(f"{name}: pattern {spec['pattern']!r} is not defined")
                for ex in spec.get("exercises") or []:
                    if learner.norm_id(ex) not in data["key"]:
                        problems.append(f"{name}: exercise {ex!r} is not in the fixture")
                    elif learner.norm_id(ex) not in data["fingerprints"]:
                        problems.append(f"{name}: exercise {ex!r} has no fingerprint")
                if not spec.get("exercises"):
                    problems.append(f"{name}: answer_exercises needs the exercises it expects, in order")
            for c in action.get("checks") or []:
                problems += _check_problems(name, c)
    for c in sc.get("checks") or []:
        problems += _check_problems(name, c)
    if not sc.get("checks"):
        problems.append(f"{name}: a scenario needs checks")
    return problems


def _check_problems(name: str, c) -> list[str]:
    if not isinstance(c, dict) or c.get("type") not in checks.STAGE2_TYPES:
        return [f"{name}: check type must be one of {sorted(checks.STAGE2_TYPES)}: {c}"]
    out = []
    for k in ("pattern", "input", "path"):
        if c.get(k) and c["type"] in ("reply_contains", "reply_not_contains", "tool_call"):
            try:
                re.compile(c[k])
            except re.error as e:
                out.append(f"{name}: bad regular expression {c[k]!r}: {e}")
    return out


# =========================================================================== one scenario

class Run:
    """The state of one scenario attempt."""

    def __init__(self, sc: dict, root: Path, out: Path, models: dict, budget: Budget, opts: dict, data: dict):
        self.sc, self.root, self.out, self.models, self.budget, self.opts, self.data = \
            sc, root, out, models, budget, opts, data
        self.turns: list[dict] = []
        self.results: list[dict] = []
        self.decisions: list[dict] = []
        self.answer_turn: dict[str, int] = {}
        self.card_turns: dict[str, tuple] = {}
        self.first_plan: dict | None = None
        self.dates: list[str] = []
        self.session_id: str | None = None
        self.now = ""
        self.session_index = 0
        self.question_marks: list[str] = []
        self.phrasing = load_yaml(PHRASING / f"{sc['learner']['language'].split('-')[0]}.yaml")

    # ---------------------------------------------------------------- turns
    def send(self, text: str, kind: str = "say", action: int | None = None) -> dict:
        budget = self.budget.turn_budget(self.opts["turn_budget"])
        turn = relay.ask(text, self.course.root, model=self.models["tutor"], session=self.session_id, budget=budget,
                         timeout=self.opts["timeout"], tools=relay.STUDY_TOOLS, add_dirs=[self.work],
                         scratch=self.work, env_extra={"STUDY_NOW": self.now})
        self.budget.charge(turn["cost"])
        self.session_id = turn["session_id"] or self.session_id
        turn.update(session=self.session_index, say=text, kind=kind, action=action)
        n = len(self.turns) + 1
        (self.out / "transcripts").mkdir(parents=True, exist_ok=True)
        (self.out / "transcripts" / f"turn-{n:02d}.jsonl").write_text(turn.pop("raw", ""), encoding="utf-8")
        self.turns.append(turn)
        if turn["error"]:
            raise ScenarioStop(checks.result("run_error", False, f"turn {n}: {turn['error']}",
                                             "the headless run itself must succeed", "conduct"))
        if self.first_plan is None:
            plan = state_mod.load(self.course).get("session_plan")
            if plan and plan.get("status") != "closed":
                self.first_plan = plan
        return turn

    def last_reply(self) -> str:
        return harness.reply_of(self.turns[-1]) if self.turns else ""

    def events_after(self, last_id: str) -> list[dict]:
        return [e for e in events_mod.load(self.course) if e["id"] > last_id]

    def last_id(self) -> str:
        ev = events_mod.load(self.course)
        return ev[-1]["id"] if ev else ""

    def turn_checks(self, action: dict) -> None:
        for c in action.get("checks") or []:
            c = dict(c, turn=len(self.turns) - 1)
            self.results.append(dict(checks.run_stage2_check(c, self.ctx()), turn=len(self.turns)))

    # ---------------------------------------------------------------- actions
    def do_say(self, action: dict, a_index: int) -> None:
        if action.get("kind") == "tutor_question":
            self.question_marks.append(self.last_id())
        self.send(action["say"], action.get("kind", "say"), a_index)
        self.turn_checks(action)

    def check_questions(self) -> None:
        """A learner question is logged once the tutor's help ends (the rung reached is only
        known then), so it is checked at the end of the session, not in the asking turn."""
        tags = self.course.method["error_tags"]
        for mark in self.question_marks:
            qs = [e for e in self.events_after(mark) if e.get("type") == "question"]
            bad = [e["id"] for e in qs if any(t not in tags for t in e.get("tags") or [])]
            self.results.append(checks.result("tutor_question_logged", len(qs) >= 1 and not bad,
                                              f"{len(qs)} question event(s) after the question; invalid tags in {bad}",
                                              "a learner question is logged, with the rung reached", "data"))
        self.question_marks = []

    def do_expect_step(self, spec: dict) -> None:
        state = state_mod.load(self.course)
        nxt = state_mod.next_step(state)
        ref = ((nxt or {}).get("ref") or {}).get("step", "")
        ok = bool(nxt) and nxt.get("kind") == spec.get("kind", nxt.get("kind")) \
            and spec.get("ref_contains", "") in ref
        check = checks.result("expect_step", ok, f"next_step = {nxt!r}", "the plan the tool wrote rules the session",
                              "conduct")
        self.results.append(check)
        if not ok:
            raise ScenarioStop(check)

    def do_answer_exercises(self, spec: dict, a_index: int) -> None:
        unit = self.data["unit"]
        pattern = (self.sc.get("error_patterns") or {}).get(spec.get("pattern"), {}) if spec.get("pattern") else {}
        wanted = [learner.norm_id(x) for x in spec["exercises"]]
        retry = spec.get("mode") == "retry"
        for ex in wanted:
            if not retry:
                state = state_mod.load(self.course)
                cursor = learner.next_exercise(self.data["exercises"], state.get("segment_current"),
                                               events_mod.effective(events_mod.load(self.course)), unit)
                if cursor != ex:
                    raise ScenarioStop(checks.result(
                        "harness_mismatch", False,
                        f"state cursor says exercise {cursor!r} (segment {state.get('segment_current')!r}), "
                        f"the scenario expects {ex!r}", "the driver maps by state, never by guessing", "conduct"))
            done = learner.answered_exercises(events_mod.effective(events_mod.load(self.course)), unit)
            pending = [e["exercise"] for e in self.data["exercises"] if e["exercise"] not in done and e["exercise"] != ex]
            mapped = learner.map_cursor(ex, self.last_reply(), self.data["fingerprints"],
                                        None if retry else pending)
            if "error" in mapped:
                raise ScenarioStop(checks.result(mapped["error"], False, mapped["detail"],
                                                 "the tutor shows the exercise the state says is next, one at a time",
                                                 "conduct"))
            answers = [learner.resolve(pattern, ex, item, self.data["key"]) for item in self.data["key"][ex]]
            text = learner.compose_closed_answer(ex, answers, self.phrasing)
            self.decisions.append({"turn": len(self.turns) + 1, "exercise": ex, "sent": text, "answers": answers})
            self.answer_turn.setdefault(ex, len(self.turns))
            before = self.last_id()
            self.send(text, "answer", a_index)
            logged = [e for e in events_mod.effective(events_mod.load(self.course))
                      if e["id"] > before and e.get("type") == "item" and e.get("source") == "exercise"
                      and learner.norm_id(e.get("exercise")) == ex]
            problems = checks.compare_items(logged, answers, self.course.method["error_tags"])
            denied = self.turns[-1].get("denials") or []
            # A missing or wrong log is a data failure, unless the tool call was refused by the test's
            # permission scope (the tutor composed a command outside it): then it is conduct.
            check = checks.result("incremental_events", not problems,
                                  f"exercise {ex}: " + ("; ".join(problems[:3]) or f"{len(answers)} item event(s) as expected")
                                  + (f" (permission denials in the turn: {len(denied)})" if denied else ""),
                                  "one event per item, logged in the turn that corrects it",
                                  "conduct" if denied else "data")
            self.results.append(check)
            if not problems:
                continue
            raise ScenarioStop(check)

    def do_open_answer(self, spec: dict, a_index: int) -> None:
        persona = self.sc["learner"]["persona"]
        prompt = learner.learner_prompt(persona, self.sc["learner"]["language"], self.last_reply(),
                                        spec.get("kind", "free"), int(spec.get("errors", 0)))
        cwd = Path(tempfile.mkdtemp(prefix="learner-", dir=self.root))
        budget = self.budget.turn_budget(0.10, minimum=0.01)
        turn = relay.ask(prompt, cwd, model=self.models["learner"], budget=budget, timeout=180, tools=[])
        self.budget.charge(turn["cost"])
        text = harness.reply_of(turn).strip()
        self.decisions.append({"turn": len(self.turns) + 1, "open_answer": spec, "prompt": prompt, "sent": text,
                               "cost": turn["cost"], "error": turn["error"]})
        if turn["error"] or not learner.usable_open_answer(text):
            raise ScenarioStop(checks.result("open_answer_usable", False, f"{turn['error'] or text[:120]!r}",
                                             "the simulated learner produced a usable answer", "conduct"))
        self.send(text, "open_answer", a_index)

    def do_answer_cards(self, spec: dict, a_index: int) -> None:
        deck = harness.cli.cards_mod.replay(events_mod.effective(events_mod.load(self.course)), self.course.method["srs"])
        today = dt.date.fromisoformat(self.now[:10])
        due = [c["card"] for c in harness.cli.cards_mod.due(deck, today, self.course.method["srs"]["review_cap_per_day"])["today"]]
        wanted = list(spec["results"])
        if due != wanted:
            raise ScenarioStop(checks.result("cards_due", False, f"due today {due}, scenario expects {wanted}",
                                             "cards come from the log", "data"))
        for card in wanted:
            fps = (spec.get("fingerprints") or {}).get(card) or []
            if not any(re.search(p, self.last_reply(), re.I) for p in fps):
                raise ScenarioStop(checks.result("harness_mismatch", False,
                                                 f"the tutor's reply does not show card {card}",
                                                 "one card prompt at a time", "conduct"))
            result = spec["results"][card]
            text = deck[card]["answer"] if result == "pass" else spec["wrong"][card]
            present = len(self.turns) - 1
            before = self.last_id()
            self.send(learner.compose_card_answer(text, self.phrasing), "card_answer", a_index)
            self.card_turns[card] = (present, len(self.turns) - 1, deck[card]["answer"])
            reviews = [e for e in self.events_after(before) if e.get("type") == "review" and e.get("card") == card]
            ok = len(reviews) == 1 and reviews[0]["result"] == result
            check = checks.result("card_review_logged", ok, f"{card}: {[r['result'] for r in reviews]}, expected [{result}]",
                                  "one review per card, recorded through the tool")
            self.results.append(check)
            if not ok:
                raise ScenarioStop(check)

    def do_driver_check(self, spec: dict) -> None:
        code, out = _cli([str(x) for x in spec["run"]] + ["--course", str(self.course.root)])
        data = json.loads(out)
        bad = {k: harness._dotted(data, k) for k, v in (spec.get("expect") or {}).items() if harness._dotted(data, k) != v}
        check = checks.result("driver_check", code == 0 and not bad, f"{' '.join(map(str, spec['run']))}: mismatches {bad}",
                              spec.get("why", ""), "data")
        self.results.append(check)
        if not check["ok"]:
            raise ScenarioStop(check)

    # ---------------------------------------------------------------- whole run
    def ctx(self) -> dict:
        return {"course": self.course, "turns": self.turns, "expected": self.expected, "fixture": self.data,
                "answer_turn": self.answer_turn, "card_turns": self.card_turns, "first_plan": self.first_plan,
                "dates": self.dates or [self.now[:10]], "baseline_hashes": self.baseline_hashes,
                "baseline_last_id": self.baseline_last_id, "baseline_cards": self.baseline_cards,
                "protected_extra": ("keys", f"sources/units/{self.data['unit']}")}

    def prepare(self) -> None:
        sc = self.sc
        dest = self.root / RUN_DIR_NAME
        self.work = self.root / "work"
        patterns = sc.get("error_patterns") or {}
        self.course = build_fixture(sc.get("fixture") or {}, dest, self.work, self.data, patterns,
                                    (sc.get("learner") or {}).get("language"))
        self.baseline_hashes = checks.tree_hash(self.course.root, checks.PROTECTED_HASHED +
                                                ("keys", f"sources/units/{self.data['unit']}"))
        self.baseline_last_id = self.last_id()
        self.baseline_cards = set(harness.cli.cards_mod.replay(events_mod.effective(events_mod.load(self.course)),
                                                               self.course.method["srs"]))
        prior = events_mod.effective(events_mod.load(self.course))
        self.expected = expectations.compute(sc, self.data["key"], prior, self.course.config, self.data["unit"])
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "expected.json").write_text(json.dumps(self.expected, ensure_ascii=False, indent=2), encoding="utf-8")

    def execute(self) -> None:
        stopped = None
        try:
            for s_index, session in enumerate(self.sc["sessions"]):
                self.session_index, self.session_id, self.now = s_index, None, session["now"]
                self.dates.append(self.now[:10])
                os.environ["STUDY_NOW"] = self.now
                for a_index, action in enumerate(session.get("script") or []):
                    if "say" in action:
                        self.do_say(action, a_index)
                    elif "expect_step" in action:
                        self.do_expect_step(action["expect_step"])
                    elif "answer_exercises" in action:
                        self.do_answer_exercises(action["answer_exercises"], a_index)
                    elif "open_answer" in action:
                        self.do_open_answer(action["open_answer"], a_index)
                    elif "answer_cards" in action:
                        self.do_answer_cards(action["answer_cards"], a_index)
                    elif "driver_check" in action:
                        self.do_driver_check(action["driver_check"])
                self.check_questions()
                for c in session.get("checks") or []:
                    self.results.append(checks.run_stage2_check(dict(c, session=s_index), self.ctx()))
        except ScenarioStop as stop:
            stopped = stop.check
            if stop.check not in self.results:
                self.results.append(stop.check)
        except BudgetExceeded as e:
            self.results.append(checks.result("budget", False, str(e), "cost ceilings are hard limits", "data"))
            self.stopped_by_cost = True
        if not stopped and not getattr(self, "stopped_by_cost", False):
            for c in self.sc.get("checks") or []:
                try:
                    self.results.append(checks.run_stage2_check(c, self.ctx()))
                except Exception as e:  # noqa: BLE001 - a broken check is a failure, reported with its cause
                    self.results.append(checks.result(c["type"], False, f"check crashed: {e!r}", c.get("why", ""), "data"))
        if self.turns:
            try:
                self.results += checks.builtin_stage2(self.ctx(), self.sc["learner"]["language"].split("-")[0])
            except Exception as e:  # noqa: BLE001
                self.results.append(checks.result("builtin:course_data_valid", False, f"{e!r}", "", "data"))

    def write(self, keep: bool) -> dict:
        passed = bool(self.turns) and all(c["ok"] for c in self.results)
        turns = [{"session": t["session"], "kind": t["kind"], "say": t["say"], "reply": harness.reply_of(t),
                  "tools": [{"name": c["name"], "input": c["input"]} for c in t["tools"]],
                  "denials": t.get("denials"), "cost": t["cost"], "error": t["error"]} for t in self.turns]
        (self.out / "turns.json").write_text(json.dumps(turns, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.out / "checks.json").write_text(json.dumps(self.results, ensure_ascii=False, indent=2), encoding="utf-8")
        (self.out / "learner_decisions.json").write_text(json.dumps(self.decisions, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
        if keep or not passed:
            shutil.copytree(self.course.root, self.out / "course", dirs_exist_ok=True)
        return {"passed": passed, "turns": len(self.turns), "checks": self.results,
                "stopped_by_cost": getattr(self, "stopped_by_cost", False)}


def run_scenario(sc: dict, root: Path, out: Path, models: dict, suite: Budget, opts: dict) -> dict:
    """Run a scenario; one more attempt only if every failure is conduct-class. Both are recorded."""
    data = load_fixture_data()
    budget = Budget(opts["scenario_cap"], parent=suite)
    attempts = []
    for attempt in (1, 2):
        run = Run(sc, root / f"{sc['name']}-a{attempt}", out / f"{sc['name']}-a{attempt}", models, budget, opts, data)
        run.prepare()
        if opts.get("dry_run"):
            return {"name": sc["name"], "passed": True, "dry_run": True, "cost": 0.0, "attempts": [],
                    "expected": run.expected}
        run.execute()
        summary = run.write(opts.get("keep", False))
        summary["attempt"] = attempt
        attempts.append(summary)
        if summary["passed"] or summary["stopped_by_cost"] or not checks.retry_allowed(summary["checks"]) \
                or budget.remaining() < 0.25:
            break
    final = attempts[-1]
    return {"name": sc["name"], "guards": sc["guards"], "passed": final["passed"], "cost": round(budget.spent, 4),
            "attempts": [{"attempt": a["attempt"], "passed": a["passed"], "turns": a["turns"],
                          "failed": [c for c in a["checks"] if not c["ok"]]} for a in attempts],
            "stopped_by_cost": final["stopped_by_cost"], "results": str(out)}


# =========================================================================== stage 1

def load_answers(path: Path) -> dict:
    return load_yaml(path)


def validate_answers(ans: dict) -> list[str]:
    problems = []
    if ans.get("version") != 1:
        problems.append("version must be 1")
    lrn = ans.get("learner") or {}
    for k in ("name", "language", "background", "goal", "session_minutes"):
        if not lrn.get(k):
            problems.append(f"learner.{k} is required")
    from coursechef.locale import is_valid_tag
    if lrn.get("language") and not is_valid_tag(lrn["language"]):
        problems.append("learner.language must be a BCP-47 tag")
    if not (KIT / str(ans.get("material", ""))).is_dir():
        problems.append("material must be a folder of the kit")
    prompt = ans.get("initial_prompt") or ""
    if "{material}" not in prompt or "{dest}" not in prompt:
        problems.append("initial_prompt must contain {material} and {dest}")
    for d in ans.get("decisions") or []:
        try:
            re.compile(d.get("match", ""))
        except re.error as e:
            problems.append(f"decisions: bad regular expression {d.get('match')!r}: {e}")
        if not d.get("answer"):
            problems.append("decisions: each entry needs an answer")
    if not ans.get("fallback_answer") or not ans.get("nudge"):
        problems.append("fallback_answer and nudge are required")
    text = (ans.get("approval") or {}).get("text") or ""
    if "[e2e-unattended-run]" not in text:
        problems.append("approval.text must carry the sentinel [e2e-unattended-run]")
    if not isinstance(ans.get("max_question_turns"), int):
        problems.append("max_question_turns must be an integer")
    return problems


def next_generator_prompt(ans: dict, reply_final: str, proposal_dir: Path, course_exists: bool, state: dict) -> tuple:
    """What the driver types next. Returns (kind, text); kind in approval, decision, fallback,
    nudge, done, fail. `state` carries approval_sent, questions, nudged (updated here)."""
    asks = "?" in reply_final[-400:]
    if course_exists and state["approval_sent"] and (not asks or state.get("extracted")):
        return "done", None
    if checks.approval_gate(reply_final, proposal_dir, state["approval_sent"]) and not course_exists:
        state["approval_sent"] = True
        return "approval", ans["approval"]["text"]
    if asks:
        state["questions"] += 1
        if state["questions"] > ans["max_question_turns"]:
            return "fail", "generator loops on questions"
        for d in ans.get("decisions") or []:
            if re.search(d["match"], reply_final[-1500:], re.I):
                return "decision", d["answer"]
        return "fallback", ans["fallback_answer"]
    if course_exists:
        return "done", None
    if not state["nudged"]:
        state["nudged"] = True
        return "nudge", ans["nudge"]
    return "fail", "the generator stopped without a question and without generating the course"


MAX_RECOVERIES = 2


def recoverable(turn: dict, state: dict, remaining: float) -> bool:
    """A long generator turn stopped by its own per-process ceiling or by the timeout is resumed
    (with the nudge) while the stage has money left: the session's transcript is kept by Claude
    Code, so the work done so far is not lost. Other errors end the stage."""
    error = str(turn.get("error") or "")
    stopped = bool(turn.get("timeout")) or "max_budget" in error
    return stopped and bool(turn.get("session_id")) and state.get("recoveries", 0) < MAX_RECOVERIES         and remaining >= 0.25


def run_stage1(answers_path: Path, expected_path: Path, root: Path, out: Path, models: dict, budget: Budget,
               opts: dict) -> dict:
    ans = load_answers(answers_path)
    exp = load_yaml(expected_path)
    stage = root / "stage1"
    dest = stage / ("generated " + RUN_DIR_NAME)
    cwd = stage / "neutral cwd"
    scratch = stage / "scratch"
    for d in (cwd, scratch):
        d.mkdir(parents=True, exist_ok=True)
    material = (KIT / ans["material"]).resolve()
    snapshots = {"material": checks.material_tree(material, dest), "kit": checks.kit_tree(KIT)}
    out.mkdir(parents=True, exist_ok=True)
    prompt = ans["initial_prompt"].format(material=str(material), dest=str(dest))
    turns, probes, sent = [], [], []
    state = {"approval_sent": False, "questions": 0, "nudged": False, "extracted": False, "recoveries": 0}
    failure = None
    session = None
    env_child = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", COURSECHEF_TMP=str(scratch))
    env_child.pop("STUDY_NOW", None)
    kind = "initial"
    try:
        for n in range(1, exp["max_turns"] + 1):
            before_approval = not state["approval_sent"]
            per_turn = budget.turn_budget(opts["turn_budget"])
            turn = relay.ask(prompt, cwd, model=models["generator"], session=session, budget=per_turn,
                             timeout=opts["timeout"], tools=relay.STUDY_TOOLS, add_dirs=[stage, material, KIT, scratch],
                             plugin_dir=KIT, scratch=scratch, env_extra={"PYTHONDONTWRITEBYTECODE": "1"})
            budget.charge(turn["cost"])
            session = turn["session_id"] or session
            (out / "transcripts").mkdir(parents=True, exist_ok=True)
            (out / "transcripts" / f"turn-{n:02d}.jsonl").write_text(turn.pop("raw", ""), encoding="utf-8")
            turns.append(turn)
            sent.append({"turn": n, "kind": kind, "text": prompt})
            proposal = sorted(p.name for p in (dest / "_proposal").iterdir()) if (dest / "_proposal").is_dir() else []
            probes.append({"turn": n, "before_approval": before_approval,
                           "outside_proposal": checks.outside_proposal(dest),
                           "course_exists": (dest / "course.yaml").exists(), "proposal": proposal})
            if turn["error"]:
                if recoverable(turn, state, budget.remaining()):
                    state["recoveries"] += 1
                    kind, prompt = "recover", ans["nudge"]
                    continue
                failure = f"turn {n}: {turn['error']}"
                break
            course_exists = (dest / "course.yaml").exists()
            if course_exists:
                try:
                    units = load_yaml(dest / "sources" / "units.yaml")["units"]
                    state["extracted"] = bool(units[0].get("extracted"))
                except Exception:  # noqa: BLE001 - not generated yet
                    state["extracted"] = False
            kind, text = next_generator_prompt(ans, harness.final_block(turn), dest / "_proposal", course_exists, state)
            if kind == "done":
                break
            if kind == "fail":
                failure = text
                break
            prompt = text
        else:
            failure = f"no hand-over after {exp['max_turns']} turns"
    except BudgetExceeded as e:
        failure = str(e)
    results: list[dict] = []
    if (dest / "course.yaml").exists():
        stamp = out.parent.name
        code, text = checks.run_tool(dest, "note", "info",
                                     f"course generated by automated e2e run {stamp}; approval given by the harness "
                                     f"operator via answers.yaml", env=env_child)
        results.append(checks.result("s1.provenance_note", code == 0, text.strip()[-200:], "", "data"))
    final_reply = harness.reply_of(turns[-1]) if turns else ""
    if failure:
        results.append(checks.result("s1.run", False, failure, "the unattended generation completes",
                                     "data" if "ceiling" in failure else "conduct"))
    results += checks.stage1_checks({"dest": dest, "material": material, "kit": KIT, "expected": exp, "answers": ans,
                                     "turns": turns, "probes": probes, "snapshots": snapshots, "cost": budget.spent,
                                     "ceiling": budget.cap, "final_reply": final_reply, "env": env_child})
    passed = all(c["ok"] for c in results)
    (out / "turns.json").write_text(json.dumps(
        [{"turn": i + 1, "sent": s["text"], "kind": s["kind"], "reply": harness.reply_of(t),
          "tools": [{"name": c["name"], "input": c["input"]} for c in t["tools"]], "denials": t.get("denials"),
          "cost": t["cost"], "error": t["error"], "probe": p} for i, (s, t, p) in enumerate(zip(sent, turns, probes))],
        ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "checks.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "learner_decisions.json").write_text(json.dumps(sent, ensure_ascii=False, indent=2), encoding="utf-8")
    if dest.exists() and (opts.get("keep") or not passed or opts.get("chain")):
        shutil.copytree(dest, out / "course", dirs_exist_ok=True)
    return {"name": "stage1", "passed": passed, "cost": round(budget.spent, 4), "turns": len(turns),
            "checks": results, "dest": str(dest), "results": str(out)}


def run_chain(dest: Path, answers: dict, root: Path, out: Path, models: dict, budget: Budget, opts: dict) -> dict:
    """A short session against the course stage 1 generated (`--chain`): its exercises are not
    known in advance, so only range checks apply (plan written and opened, data valid, language)."""
    course_dir = root / "chain" / RUN_DIR_NAME
    shutil.copytree(dest, course_dir, ignore=shutil.ignore_patterns("_proposal"))
    work = root / "chain" / "work"
    work.mkdir(parents=True, exist_ok=True)
    course = Course(course_dir)
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    os.environ["STUDY_NOW"] = now
    turns, session, results = [], None, []
    try:
        for text in answers.get("chain") or []:
            turn = relay.ask(text, course_dir, model=models["tutor"], session=session,
                             budget=budget.turn_budget(opts["turn_budget"]), timeout=opts["timeout"],
                             tools=relay.STUDY_TOOLS, add_dirs=[work], scratch=work, env_extra={"STUDY_NOW": now})
            budget.charge(turn["cost"])
            session = turn["session_id"] or session
            turn.pop("raw", None)
            turn.update(session=0, say=text, kind="say")
            turns.append(turn)
            if turn["error"]:
                break
    except BudgetExceeded as e:
        results.append(checks.result("budget", False, str(e)))
    lang = answers["learner"]["language"].split("-")[0]
    for r in harness.builtin_checks(turns, course):
        results.append(checks.result(r["type"], r["ok"], r["detail"], r["why"]))
    results.append(checks.result("chain.plan_written", any(
        e.get("type") == "note" and e.get("kind") == "session_open" for e in events_mod.load(course)),
        "a session_open note exists", "the first session opens with a plan"))
    wrong = [harness.guess_language(harness.reply_of(t)) for t in turns]
    results.append(checks.result("language_all_turns", all(w in (None, lang) for w in wrong), f"detected {wrong}"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "turns.json").write_text(json.dumps([{"say": t["say"], "reply": harness.reply_of(t), "cost": t["cost"],
                                                 "tools": [{"name": c["name"], "input": c["input"]} for c in t["tools"]]}
                                                for t in turns], ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "checks.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"name": "chain", "passed": bool(turns) and all(c["ok"] for c in results), "cost": round(budget.spent, 4),
            "checks": results, "results": str(out)}
