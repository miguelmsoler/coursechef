"""The event log (progress/events.jsonl): the single source of truth for a course.

Append-only JSON Lines. Nothing is ever edited or deleted: a correction is a
new `void` or `amend` event applied in file order. Every number shown to the
learner (percentages, counts, due cards, triggers) and every Markdown view
(journal, cards, errors, questions) is computed from this file by a script.
Schema reference: core/schemas/events.md.
"""
from __future__ import annotations

import json
import re

from .config import SCORE_EXCLUSION_REASONS, Course
from .io import Lock, StudyError, append_lines, dumps_json, now, read_text, stamp

ID_RE = re.compile(r"^(\d{8})-(\d{3,})$")
T_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
SESSION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[a-z]?$")
CARD_RE = re.compile(r"^C\d{3,}$")

SEVERITIES = ["severe", "minor", "notation"]
QUESTION_STATUS = ["open", "resolved"]
REVIEW_RESULTS = ["pass", "fail", "conditioned"]   # conditioned: a hit after the answer was given away
NOTE_KINDS = ["session_open", "session_close", "step", "info", "decision", "replan", "interruption"]
CLOSE_RESULTS = ["advance", "cap", "remedial"]
HINT_LEVELS = [1, 2, 3, 4, 5]

# type -> (required fields, optional fields). Common envelope fields are added by the script.
TYPES: dict[str, tuple[list[str], list[str]]] = {
    "item": (["source", "exercise", "item", "response", "key", "correct"],
             ["scores", "reason", "tags", "attempt", "errors", "segment", "focus"]),
    "aggregate": (["source", "exercise", "correct", "total"],
                  ["item", "attempt", "scores", "reason", "errors", "segment", "text"]),
    "production": (["source", "units"], ["errors", "text", "segment"]),
    "rating": (["source", "value", "scale_max"], ["segment"]),
    "question": (["text", "level", "status"], ["tags", "segment"]),
    "card": (["prompt", "answer", "origin"], ["card", "tags", "severity"]),
    "review": (["card", "result"], []),
    "note": (["kind", "text"], []),
    "session": (["steps"], []),
    "unit_close": (["result", "criteria"], []),
    "special": (["foci"], []),
    "void": (["ref", "reason_code", "reason"], []),
    "amend": (["ref", "changes", "reason"], []),
}
ENVELOPE = ["id", "t", "type", "session", "unit", "note"]
NO_UNIT = {"void", "amend", "review", "note", "session"}


# --------------------------------------------------------------------------- reading

def load(course: Course) -> list[dict]:
    """All events in file order. Raises StudyError(3) on an unreadable line."""
    if not course.events.exists():
        return []
    events = []
    for n, line in enumerate(read_text(course.events).split("\n"), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise StudyError(f"{course.events}:{n}: not valid JSON ({e.msg})", 3) from e
        if not isinstance(obj, dict):
            raise StudyError(f"{course.events}:{n}: each line must be a JSON object", 3)
        obj["_line"] = n
        events.append(obj)
    return events


def effective(events: list[dict]) -> list[dict]:
    """Events after applying voids and amendments in file order (void/amend removed)."""
    by_id: dict[str, dict] = {}
    out: list[dict] = []
    for raw in events:
        e = dict(raw)
        kind = e.get("type")
        if kind == "void":
            for ref in e.get("ref") or []:
                target = by_id.get(ref)
                if target is not None:
                    target["scores"] = False
                    target["reason"] = e.get("reason_code", "induced")
                    target["voided"] = True
        elif kind == "amend":
            target = by_id.get(e.get("ref"))
            if target is not None:
                target.update(e.get("changes") or {})
        else:
            by_id[e.get("id")] = e
            out.append(e)
    return out


# --------------------------------------------------------------------------- validation

def _check_errors(errors, where: str, tags_ok) -> list[str]:
    problems = []
    if not isinstance(errors, list):
        return [f"{where}: errors must be a list"]
    for i, err in enumerate(errors):
        if not isinstance(err, dict) or not err.get("tag") or "error" not in err:
            problems.append(f"{where}: errors[{i}] needs at least tag and error")
            continue
        if err.get("severity", "severe") not in SEVERITIES:
            problems.append(f"{where}: errors[{i}].severity must be one of {SEVERITIES}")
        problems += tags_ok([err["tag"]], f"{where}: errors[{i}].tag")
    return problems


def validate_event(e: dict, cfg: dict, unit_ids: set[str] | None = None) -> list[str]:
    """Problems with one event (empty list = valid). Closed domains are enforced here."""
    where = e.get("id", "<new>")
    kind = e.get("type")
    if kind not in TYPES:
        return [f"{where}: type must be one of {sorted(TYPES)}"]
    required, optional = TYPES[kind]
    problems = []
    for field in required:
        if field not in e:
            problems.append(f"{where}: {kind} is missing '{field}'")
    allowed = set(required) | set(optional) | set(ENVELOPE) | {"_line"}
    for field in e:
        if field not in allowed:
            problems.append(f"{where}: unknown field '{field}' for type {kind}")
    if problems:
        return problems

    method = cfg["method"]
    known_tags = set(method.get("error_tags") or [])

    def tags_ok(tags, label):
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            return [f"{label} must be a list of strings"]
        if method.get("strict_tags") and known_tags:
            bad = [t for t in tags if t not in known_tags]
            if bad:
                return [f"{label}: unknown tag(s) {bad}; allowed: {sorted(known_tags)} "
                        f"(a new tag is a method change: add it to course.yaml through the maintenance session)"]
        return []

    if "session" in e and not SESSION_RE.match(str(e["session"])):
        problems.append(f"{where}: session must look like 2026-01-31 or 2026-01-31b")
    if kind not in NO_UNIT:
        if not e.get("unit"):
            problems.append(f"{where}: {kind} needs a unit")
        elif unit_ids is not None and unit_ids and str(e["unit"]) not in unit_ids:
            problems.append(f"{where}: unit {e['unit']!r} is not in the unit index")
    if "source" in e and e["source"] not in method["sources"]:
        problems.append(f"{where}: source {e['source']!r} is not in method.sources {method['sources']}")

    if kind == "item":
        if e["correct"] not in (True, False, None):
            problems.append(f"{where}: correct must be true, false or null")
        scores = e.get("scores", True)
        if not isinstance(scores, bool):
            problems.append(f"{where}: scores must be true or false")
        if scores is False and e.get("reason") not in SCORE_EXCLUSION_REASONS:
            problems.append(f"{where}: an item that does not score needs reason in {SCORE_EXCLUSION_REASONS}")
        if scores is True and e.get("correct") is None:
            problems.append(f"{where}: a scoring item needs correct true/false")
        if e.get("attempt", 1) not in (1, 2, 3):
            problems.append(f"{where}: attempt must be 1, 2 or 3")
        problems += tags_ok(e.get("tags", []), f"{where}: tags")
        if e.get("errors") is not None:
            problems += _check_errors(e["errors"], where, tags_ok)
    elif kind == "aggregate":
        c, t = e["correct"], e["total"]
        if not (isinstance(c, int) and isinstance(t, int) and 0 <= c <= t and t > 0):
            problems.append(f"{where}: aggregate needs integers with 0 <= correct <= total and total > 0")
        scores = e.get("scores", True)
        if not isinstance(scores, bool):
            problems.append(f"{where}: scores must be true or false")
        elif scores is False and e.get("reason") not in SCORE_EXCLUSION_REASONS:
            problems.append(f"{where}: an aggregate that does not score needs reason in {SCORE_EXCLUSION_REASONS}")
        if e.get("attempt", 1) not in (1, 2, 3):
            problems.append(f"{where}: attempt must be 1, 2 or 3")
        if e.get("errors") is not None:
            problems += _check_errors(e["errors"], where, tags_ok)
    elif kind == "production":
        if not (isinstance(e["units"], int) and e["units"] >= 0):
            problems.append(f"{where}: units must be a non-negative integer")
        problems += _check_errors(e.get("errors", []), where, tags_ok)
    elif kind == "rating":
        v, m = e["value"], e["scale_max"]
        if not (isinstance(v, (int, float)) and isinstance(m, (int, float)) and 0 <= v <= m):
            problems.append(f"{where}: rating needs 0 <= value <= scale_max")
    elif kind == "question":
        if e["level"] not in HINT_LEVELS:
            problems.append(f"{where}: level must be one of {HINT_LEVELS} (the hint level reached)")
        if e["status"] not in QUESTION_STATUS:
            problems.append(f"{where}: status must be one of {QUESTION_STATUS}")
        problems += tags_ok(e.get("tags", []), f"{where}: tags")
    elif kind == "card":
        if not CARD_RE.match(str(e.get("card", "C000"))):
            problems.append(f"{where}: card id must look like C001")
        if e.get("severity", "severe") not in SEVERITIES:
            problems.append(f"{where}: severity must be one of {SEVERITIES}")
        if "___" not in str(e["prompt"]):
            problems.append(f"{where}: a card prompt is a full sentence or problem with ___ marking the gap")
        problems += tags_ok(e.get("tags", []), f"{where}: tags")
    elif kind == "review":
        if e["result"] not in REVIEW_RESULTS:
            problems.append(f"{where}: result must be one of {REVIEW_RESULTS}")
    elif kind == "note":
        if e["kind"] not in NOTE_KINDS:
            problems.append(f"{where}: kind must be one of {NOTE_KINDS}")
        if not str(e["text"]).strip():
            problems.append(f"{where}: text is empty")
    elif kind == "session":
        steps = e["steps"]
        ok = isinstance(steps, list) and all(
            isinstance(s, dict) and s.get("kind") and "est_min" in s and "real_min" in s for s in steps)
        if not ok:
            problems.append(f"{where}: steps must be a list of {{kind, est_min, real_min}}")
    elif kind == "unit_close":
        if e["result"] not in CLOSE_RESULTS:
            problems.append(f"{where}: result must be one of {CLOSE_RESULTS}")
        if not isinstance(e["criteria"], dict):
            problems.append(f"{where}: criteria must be a mapping id -> true/false/null")
    elif kind == "special":
        problems += tags_ok(e["foci"], f"{where}: foci")
    elif kind == "void":
        if not (isinstance(e["ref"], list) and e["ref"]):
            problems.append(f"{where}: ref must be a non-empty list of event ids")
        if e["reason_code"] not in SCORE_EXCLUSION_REASONS:
            problems.append(f"{where}: reason_code must be one of {SCORE_EXCLUSION_REASONS}")
    elif kind == "amend":
        if not isinstance(e["changes"], dict) or not e["changes"]:
            problems.append(f"{where}: changes must be a non-empty mapping")
        elif set(e["changes"]) & {"id", "t", "type"}:
            problems.append(f"{where}: id, t and type cannot be amended")
    return problems


def validate_log(course: Course, unit_ids: set[str] | None = None) -> list[str]:
    """Whole-file checks: per-event schema, unique ids, time order, references."""
    cfg = course.config
    events = load(course)
    problems: list[str] = []
    seen: dict[str, dict] = {}
    cards: set[str] = set()
    last_t = ""
    for e in events:
        where = f"line {e['_line']}"
        eid = e.get("id")
        if not eid or not ID_RE.match(str(eid)):
            problems.append(f"{where}: id must look like YYYYMMDD-NNN")
        elif eid in seen:
            problems.append(f"{where}: duplicate id {eid}")
        if not T_RE.match(str(e.get("t", ""))):
            problems.append(f"{where}: t must look like YYYY-MM-DD HH:MM")
        elif e["t"] < last_t:
            problems.append(f"{where}: time goes backwards ({e['t']} after {last_t})")
        else:
            last_t = e["t"]
        problems += validate_event({k: v for k, v in e.items() if k != "_line"}, cfg, unit_ids)
        kind = e.get("type")
        if kind == "void":
            for ref in e.get("ref") or []:
                if ref not in seen:
                    problems.append(f"{where}: void refers to unknown event {ref}")
        elif kind == "amend" and e.get("ref") not in seen:
            problems.append(f"{where}: amend refers to unknown event {e.get('ref')}")
        elif kind == "card":
            if e.get("card") in cards:
                problems.append(f"{where}: card {e.get('card')} created twice")
            cards.add(e.get("card"))
        elif kind == "review" and e.get("card") not in cards:
            problems.append(f"{where}: review of unknown card {e.get('card')}")
        if eid:
            seen[eid] = e
    return problems


# --------------------------------------------------------------------------- appending

def _next_ids(existing: list[dict], count: int, day: str) -> list[str]:
    highest = 0
    for e in existing:
        m = ID_RE.match(str(e.get("id", "")))
        if m and m.group(1) == day:
            highest = max(highest, int(m.group(2)))
    return [f"{day}-{highest + i + 1:03d}" for i in range(count)]


def _next_card(existing: list[dict], offset: int) -> str:
    highest = 0
    for e in existing:
        if e.get("type") == "card" and CARD_RE.match(str(e.get("card", ""))):
            highest = max(highest, int(e["card"][1:]))
    return f"C{highest + offset + 1:03d}"


def add(course: Course, new_events, *, session: str | None = None, unit: str | None = None,
        unit_ids: set[str] | None = None, dry_run: bool = False) -> list[dict]:
    """Validate and append events. The script, not the model, assigns id, time and card ids.

    All-or-nothing: if any event is invalid, nothing is written.
    """
    if isinstance(new_events, dict):
        new_events = [new_events]
    if not isinstance(new_events, list) or not new_events:
        raise StudyError("expected one event object or a non-empty list of events")
    cfg = course.checked_config()
    moment = now()
    day = moment.strftime("%Y%m%d")
    with Lock(course.events):
        existing = load(course)
        if existing and existing[-1].get("t", "") > stamp(moment):
            raise StudyError(f"the clock ({stamp(moment)}) is behind the last event ({existing[-1]['t']})", 3)
        ids = _next_ids(existing, len(new_events), day)
        known_ids = {e.get("id") for e in existing}
        known_cards = {e.get("card") for e in existing if e.get("type") == "card"}
        out, problems, new_cards = [], [], 0
        for raw, eid in zip(new_events, ids):
            if not isinstance(raw, dict):
                problems.append("each event must be an object")
                continue
            for forbidden in ("id", "t"):
                if forbidden in raw:
                    problems.append(f"do not send '{forbidden}': the script assigns it")
            e = {"id": eid, "t": stamp(moment), "type": raw.get("type")}
            kind = raw.get("type")
            if kind not in ("void", "amend"):
                e["session"] = raw.get("session") or session or moment.strftime("%Y-%m-%d")
            if kind not in NO_UNIT:
                e["unit"] = str(raw.get("unit") or unit or "")
            elif raw.get("unit"):
                e["unit"] = str(raw["unit"])
            for key, value in raw.items():
                if key not in ("id", "t", "type", "session", "unit"):
                    e[key] = value
            for key in ("exercise", "item", "card"):   # identifiers are text: 1 and "1" are the same exercise
                if key in e and e[key] is not None and not isinstance(e[key], (dict, list, bool)):
                    e[key] = str(e[key])
            if kind == "item":
                e.setdefault("scores", True)
                e.setdefault("tags", [])
                e.setdefault("attempt", 1)
            if kind == "card" and not e.get("card"):
                e["card"] = _next_card(existing, new_cards)
                new_cards += 1
            problems += validate_event(e, cfg, unit_ids)
            if kind == "void":
                problems += [f"{eid}: void refers to unknown event {r}" for r in e.get("ref") or []
                             if r not in known_ids]
            if kind == "amend" and e.get("ref") not in known_ids:
                problems.append(f"{eid}: amend refers to unknown event {e.get('ref')}")
            if kind == "review" and e.get("card") not in known_cards:
                problems.append(f"{eid}: review of unknown card {e.get('card')}")
            if kind == "card":
                known_cards.add(e["card"])
            known_ids.add(eid)
            out.append(e)
        if problems:
            raise StudyError("nothing was written:\n  - " + "\n  - ".join(problems), 3)
        if not dry_run:
            append_lines(course.events, [dumps_json(e) for e in out])
    return out


def query(events: list[dict], *, type_: str | None = None, unit: str | None = None,
          tag: str | None = None, source: str | None = None, session: str | None = None,
          last: int | None = None) -> list[dict]:
    def match(e):
        if type_ and e.get("type") != type_:
            return False
        if unit and str(e.get("unit")) != str(unit):
            return False
        if source and e.get("source") != source:
            return False
        if session and e.get("session") != session and not (
                len(session) == 10 and str(e.get("session") or "")[:10] == session):
            return False   # a bare date also matches the later sessions of that day (2026-03-02b)
        if tag:
            tags = set(e.get("tags") or []) | {x.get("tag") for x in e.get("errors") or [] if isinstance(x, dict)}
            tags |= set(e.get("foci") or [])
            if tag not in tags:
                return False
        return True
    found = [e for e in events if match(e)]
    return found[-last:] if last else found
