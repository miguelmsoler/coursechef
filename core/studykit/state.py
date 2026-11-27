"""The learner's position (progress/state.yaml): a snapshot written only by this module.

state.yaml is a pointer (where the learner is, today's plan, what is queued).
It is never edited with a text tool: every change goes through a command that
validates the whole document against a closed schema and writes it atomically.
History and numbers live in the event log; if they disagree, the log wins.
Schema reference: core/schemas/state.md.
"""
from __future__ import annotations

import copy
import datetime as dt

from .config import Course
from .io import Lock, StudyError, atomic_write, dump_yaml, load_yaml, now, parse_date, stamp, today

SCHEMA_VERSION = 1
PHASES = ["study", "close", "review", "done"]
PLAN_STATUS = ["open", "replanned", "closed"]
STEP_STATUS = ["pending", "in_progress", "partial", "done", "skipped"]
STEP_KINDS = ["cards", "protocol", "review", "special_lesson", "daily", "other"]
HEADER = ("# Learner state. Written ONLY by `study.py state|plan|step|unit ...`.\n"
          "# Never edit this file with a text tool: use the commands (see progress/README.md).\n")

SETTABLE = {  # dotted path -> validator name
    "phase": "phase", "segment_current": "str_or_null", "unit_current": "str",
    "special_lesson.scheduled": "date_or_null", "special_lesson.last": "date_or_null",
    "special_lesson.units_since_last": "int",
}
LISTS = {  # list path -> required keys of each item
    "criteria_pending": ["criterion", "detail", "retry"],
    "review_queue": ["unit", "date", "kind"],
    "deferred_units": ["unit", "missing"],
    "special_lesson.watch": ["tag", "date", "post", "units_clean"],
}


def new_state(unit: str | None, segment: str | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "unit_current": unit,
        "phase": "study",
        "segment_current": segment,
        "protocol_done": [],
        "unit_started": None,
        "unit_days": [],
        "step_in_progress": None,
        "session_plan": None,
        "next_session": None,
        "criteria_pending": [],
        "review_queue": [],
        "deferred_units": [],
        "special_lesson": {"scheduled": None, "last": None, "units_since_last": 0, "watch": []},
        "modules": {},
        "updated": str(today()),
    }


def _is_date(v) -> bool:
    try:
        dt.date.fromisoformat(str(v))
        return isinstance(v, str)
    except ValueError:
        return False


def _check_steps(steps, where: str, with_status: bool) -> list[str]:
    problems = []
    if not isinstance(steps, list) or not steps:
        return [f"{where}.steps must be a non-empty list"]
    for i, s in enumerate(steps, 1):
        label = f"{where}.steps[{i}]"
        if not isinstance(s, dict):
            problems.append(f"{label} must be a mapping")
            continue
        if s.get("n") != i:
            problems.append(f"{label}.n must be {i} (steps are numbered 1, 2, 3...)")
        if not str(s.get("what", "")).strip():
            problems.append(f"{label}.what is required: a self-explanatory description of the step")
        if not (isinstance(s.get("min"), (int, float)) and s["min"] >= 0):
            problems.append(f"{label}.min must be a number of minutes")
        if s.get("kind", "other") not in STEP_KINDS:
            problems.append(f"{label}.kind must be one of {STEP_KINDS}")
        if with_status and s.get("status") not in STEP_STATUS:
            problems.append(f"{label}.status must be one of {STEP_STATUS}")
        extra = set(s) - {"n", "what", "min", "kind", "status", "detail", "ref"}
        if extra:
            problems.append(f"{label}: unknown field(s) {sorted(extra)}")
    return problems


def validate(state: dict, unit_ids: list[str] | None = None) -> list[str]:
    problems: list[str] = []
    template = new_state(None)
    if not isinstance(state, dict):
        return ["state must be a mapping"]
    for key in template:
        if key not in state:
            problems.append(f"missing field '{key}'")
    for key in state:
        if key not in template:
            problems.append(f"unknown field '{key}' (new fields are a schema change, not an ad-hoc edit)")
    if problems:
        return problems
    if state["schema_version"] != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    if state["phase"] not in PHASES:
        problems.append(f"phase must be one of {PHASES}")
    unit = state["unit_current"]
    if unit is not None and not isinstance(unit, str):
        problems.append("unit_current must be a string id or null")
    if unit_ids and unit is not None and unit not in unit_ids:
        problems.append(f"unit_current {unit!r} is not in the unit index")
    if state["segment_current"] is not None and not isinstance(state["segment_current"], str):
        problems.append("segment_current must be a string id or null")
    if not (isinstance(state["protocol_done"], list) and all(isinstance(x, str) for x in state["protocol_done"])):
        problems.append("protocol_done must be a list of protocol step ids")
    if state["unit_started"] is not None and not _is_date(state["unit_started"]):
        problems.append("unit_started must be YYYY-MM-DD or null")
    if not (isinstance(state["unit_days"], list) and all(_is_date(d) for d in state["unit_days"])):
        problems.append("unit_days must be a list of dates")
    sip = state["step_in_progress"]
    if sip is not None and not (isinstance(sip, dict) and isinstance(sip.get("n"), int) and sip.get("name")
                                and sip.get("started")):
        problems.append("step_in_progress must be null or {n, name, started, detail}")
    plan = state["session_plan"]
    if plan is not None:
        if not isinstance(plan, dict):
            problems.append("session_plan must be a mapping or null")
        else:
            if not _is_date(plan.get("date")):
                problems.append("session_plan.date must be YYYY-MM-DD")
            if plan.get("status") not in PLAN_STATUS:
                problems.append(f"session_plan.status must be one of {PLAN_STATUS}")
            problems += _check_steps(plan.get("steps"), "session_plan", True)
            if "session" in plan and not (isinstance(plan["session"], str)
                                          and plan["session"][:10] == str(plan.get("date"))
                                          and len(plan["session"]) in (10, 11)):
                problems.append("session_plan.session must be the plan's date, with a letter suffix for a "
                                "later session of the same day (2026-03-02b)")
            extra = set(plan) - {"date", "proposed", "status", "est_min", "steps", "interruptions", "session"}
            if extra:
                problems.append(f"session_plan: unknown field(s) {sorted(extra)}")
    nxt = state["next_session"]
    if nxt is not None:
        if not isinstance(nxt, dict) or not _is_date(nxt.get("for")):
            problems.append("next_session must be null or {computed, for: YYYY-MM-DD, steps, assumptions}")
        else:
            problems += _check_steps(nxt.get("steps"), "next_session", False)
    for path, keys in LISTS.items():
        node = _get(state, path)
        if not isinstance(node, list):
            problems.append(f"{path} must be a list")
            continue
        for i, item in enumerate(node):
            if not isinstance(item, dict) or any(k not in item for k in keys):
                problems.append(f"{path}[{i}] needs the fields {keys}")
    sl = state["special_lesson"]
    if not isinstance(sl, dict) or set(sl) != {"scheduled", "last", "units_since_last", "watch"}:
        problems.append("special_lesson must have exactly scheduled, last, units_since_last, watch")
    else:
        for key in ("scheduled", "last"):
            if sl[key] is not None and not _is_date(sl[key]):
                problems.append(f"special_lesson.{key} must be YYYY-MM-DD or null")
        if not isinstance(sl["units_since_last"], int):
            problems.append("special_lesson.units_since_last must be an integer")
    if not isinstance(state["modules"], dict):
        problems.append("modules must be a mapping (one namespace per domain module)")
    return problems


def _get(state: dict, path: str):
    node = state
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise StudyError(f"state has no field {path!r}", 2)
        node = node[part]
    return node


# --------------------------------------------------------------------------- load / save

def load(course: Course) -> dict:
    if not course.state.exists():
        raise StudyError(f"{course.state} does not exist; run `study.py state init`", 2)
    data = load_yaml(course.state)
    if not isinstance(data, dict):
        raise StudyError(f"{course.state} is empty or damaged; restore it with `study.py state rebuild`", 3)
    return data


def save(course: Course, state: dict, unit_ids: list[str] | None = None) -> None:
    state["updated"] = str(today())
    problems = validate(state, unit_ids)
    if problems:
        raise StudyError("state not written:\n  - " + "\n  - ".join(problems), 3)
    text = HEADER + dump_yaml(state)
    atomic_write(course.state, text)
    if load_yaml(course.state) != state:  # the file must round-trip to exactly what we meant
        raise StudyError("state verification failed after writing", 3)


class Session:
    """Read-modify-write under a lock:  with Session(course) as s: s.state[...] = ..."""

    def __init__(self, course: Course, unit_ids: list[str] | None = None, dry_run: bool = False):
        self.course, self.unit_ids, self.dry_run = course, unit_ids, dry_run
        self.lock = Lock(course.state)

    def __enter__(self):
        self.lock.__enter__()
        self.state = load(self.course)
        problems = validate(self.state, self.unit_ids)
        if problems:
            self.lock.__exit__(None, None, None)
            raise StudyError("state.yaml is invalid; nothing changed:\n  - " + "\n  - ".join(problems), 3)
        self.before = copy.deepcopy(self.state)
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None and not self.dry_run and self.state != self.before:
                save(self.course, self.state, self.unit_ids)
        finally:
            self.lock.__exit__(exc_type, exc, tb)
        return False


# --------------------------------------------------------------------------- generic edits

def coerce(kind: str, raw):
    if kind == "phase":
        if raw not in PHASES:
            raise StudyError(f"phase must be one of {PHASES}")
        return raw
    if kind == "str":
        return str(raw)
    if kind == "str_or_null":
        return None if raw in (None, "null", "") else str(raw)
    if kind == "date_or_null":
        return None if raw in (None, "null", "") else str(parse_date(raw))
    if kind == "int":
        try:
            return int(raw)
        except (TypeError, ValueError) as e:
            raise StudyError(f"expected an integer, got {raw!r}") from e
    raise StudyError(f"unknown value kind {kind}")


def set_field(state: dict, path: str, raw) -> None:
    if path.startswith("modules."):
        node = state["modules"]
        parts = path.split(".")[1:]
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                raise StudyError(f"{path}: {part} is not a mapping", 2)
        node[parts[-1]] = raw
        return
    if path not in SETTABLE:
        raise StudyError(f"{path!r} cannot be set directly. Settable: {sorted(SETTABLE)} and modules.*; "
                         f"plans, steps and lists have their own commands. A case not covered is reported "
                         f"to the maintenance session, never improvised.", 2)
    parent, _, leaf = path.rpartition(".")
    (_get(state, parent) if parent else state)[leaf] = coerce(SETTABLE[path], raw)


def list_add(state: dict, path: str, item: dict) -> None:
    if path not in LISTS:
        raise StudyError(f"{path!r} is not an editable list. Lists: {sorted(LISTS)}", 2)
    if not isinstance(item, dict):
        raise StudyError("the item must be a mapping")
    _get(state, path).append(item)


def list_remove(state: dict, path: str, selector: str) -> None:
    if path not in LISTS:
        raise StudyError(f"{path!r} is not an editable list. Lists: {sorted(LISTS)}", 2)
    key, sep, value = selector.partition("=")
    if not sep:
        raise StudyError("selector must be FIELD=VALUE")
    items = _get(state, path)
    hits = [i for i in items if str(i.get(key)) == value]
    if len(hits) != 1:
        raise StudyError(f"{len(hits)} items of {path} match {selector}; expected exactly one", 2)
    items.remove(hits[0])


# --------------------------------------------------------------------------- plan and steps

def plan_create(state: dict, plan: dict, replace: bool = False) -> None:
    current = state.get("session_plan")
    if current and current.get("status") != "closed" and not replace:
        raise StudyError("there is an open session plan: finish it, close it, or re-plan explicitly "
                         "with `plan create --replace` (a re-plan is recorded, never silent)", 1)
    steps = []
    for s in plan.get("steps") or []:
        step = {k: v for k, v in s.items() if k in ("n", "what", "min", "kind", "detail", "ref")}
        step.setdefault("kind", "other")
        step["status"] = "pending"
        steps.append(step)
    date = str(plan.get("date") or today())
    state["session_plan"] = {
        "date": date,
        "session": session_id(current, date, replace),
        "proposed": now().strftime("%H:%M"),
        "status": "replanned" if (current and current.get("status") != "closed") else "open",
        "est_min": sum(s.get("min", 0) for s in steps if isinstance(s.get("min"), (int, float))),
        "steps": steps,
        "interruptions": [],
    }
    state["next_session"] = None
    state["step_in_progress"] = None
    day = str(today())
    if state.get("unit_current") and day not in state["unit_days"] and any(
            s.get("kind") == "protocol" for s in steps):
        state["unit_days"].append(day)
        if not state["unit_started"]:
            state["unit_started"] = day


def session_id(previous: dict | None, date: str, replace: bool = False) -> str:
    """The session id of a new plan: its date, plus a letter for a later session the same day.

    A re-plan (`--replace` of an open plan) keeps the session it replaces. A plan created after a
    plan of the same day was closed is a second (third...) session: 2026-03-02, 2026-03-02b, ...c.
    """
    if not previous or str(previous.get("date")) != date:
        return date
    prev = str(previous.get("session") or date)
    if replace and previous.get("status") != "closed":
        return prev
    if previous.get("status") != "closed":
        return prev
    letter = prev[10:] or "a"
    return date + (chr(ord(letter) + 1) if letter < "z" else "z")


def current_session(state: dict, day: str) -> str | None:
    """The session events default to: the session of today's plan, open or already closed."""
    plan = state.get("session_plan") or {}
    if str(plan.get("date")) == day:
        return str(plan.get("session") or day)
    return None


def second_session(state: dict, day: str) -> bool:
    """True when a plan of this day was already closed: the next plan is a later session of the day."""
    plan = state.get("session_plan") or {}
    return str(plan.get("date")) == day and plan.get("status") == "closed"


def _plan_step(state: dict, n: int) -> dict:
    plan = state.get("session_plan")
    if not plan or plan.get("status") == "closed":
        raise StudyError("there is no open session plan", 2)
    for s in plan["steps"]:
        if s["n"] == n:
            return s
    raise StudyError(f"the plan has no step {n}", 2)


def next_step(state: dict) -> dict | None:
    """The only valid next step: the first one that is not done or skipped."""
    plan = state.get("session_plan")
    if not plan or plan.get("status") == "closed":
        return None
    for s in plan["steps"]:
        if s["status"] not in ("done", "skipped"):
            return s
    return None


def step_update(state: dict, n: int, action: str, detail: str | None = None) -> dict:
    step = _plan_step(state, n)
    expected = next_step(state)
    if action in ("start", "done", "partial") and expected and expected["n"] != n:
        raise StudyError(f"the plan is a contract: the next step is {expected['n']} ({expected['what']}). "
                         f"To change the order, re-plan with `plan create --replace`.", 1)
    if action == "start":
        step["status"] = "in_progress"
        state["step_in_progress"] = {"n": n, "name": step["what"], "started": stamp(), "detail": detail}
    elif action == "partial":
        if not detail:
            raise StudyError("a partial step needs --detail (what was done and what is left)")
        step["status"] = "partial"
        step["detail"] = detail
        started = (state.get("step_in_progress") or {}).get("started") or stamp()
        state["step_in_progress"] = {"n": n, "name": step["what"], "started": started, "detail": detail}
    elif action in ("done", "skip"):
        step["status"] = "done" if action == "done" else "skipped"
        if detail:
            step["detail"] = detail
        if (state.get("step_in_progress") or {}).get("n") == n:
            state["step_in_progress"] = None
        ref = step.get("ref") or {}
        if action == "done" and ref.get("step") and ref["step"] not in state["protocol_done"]:
            state["protocol_done"].append(ref["step"])
        if action == "done" and ref.get("revisit"):
            # A revisit of a closed unit, once done, leaves the queue: otherwise it would be planned
            # (and count as due) every day after its date.
            state["review_queue"] = [q for q in state["review_queue"]
                                     if not (str(q.get("unit")) == str(ref["revisit"])
                                             and str(q.get("date")) == str(ref.get("date")))]
    else:
        raise StudyError(f"unknown step action {action}")
    return step


def plan_close(state: dict) -> list[dict]:
    plan = state.get("session_plan")
    if not plan:
        raise StudyError("there is no session plan", 2)
    plan["status"] = "closed"
    state["step_in_progress"] = None
    return [s for s in plan["steps"] if s["status"] not in ("done", "skipped")]


def advance_unit(state: dict, next_unit_id: str | None, first_segment: str | None) -> None:
    state["unit_current"] = next_unit_id
    state["phase"] = "study" if next_unit_id else "done"
    state["segment_current"] = first_segment
    state["protocol_done"] = []
    state["unit_started"] = None
    state["unit_days"] = []
    state["special_lesson"]["units_since_last"] += 1
    for item in state["special_lesson"]["watch"]:
        item["units_clean"] = int(item.get("units_clean", 0)) + 1
