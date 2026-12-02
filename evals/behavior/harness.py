"""Behavioural evals of the generated study skills: scripted learner turns + assertions.

A case builds a throw-away course from the example material, sends scripted learner turns to
Claude Code in headless mode (one process per turn, resumed by session id), and then checks
what happened. Most checks are deterministic: they read the transcript's tool calls and the
course's own data (event log, state, incident inbox). An optional LLM judge covers what only a
reader can assess.

This module holds the pure logic (case schema, fixture, checks) so that it is unit-tested
without calling a model; run.py is the command-line runner that does call it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / "core"))

from coursechef import cli, scaffold  # noqa: E402
from coursechef import events as events_mod  # noqa: E402
from coursechef import maintenance  # noqa: E402
from coursechef import state as state_mod  # noqa: E402
from coursechef.config import Course  # noqa: E402
from coursechef.io import dump_yaml, load_yaml  # noqa: E402
from coursechef.locale import is_valid_tag  # noqa: E402

EXAMPLE = KIT / "examples" / "mini-course"
CASES = Path(__file__).resolve().parent / "cases"
CHECK_TYPES = {"reply_contains", "reply_not_contains", "tool_call", "events", "state", "incidents",
               "ends_with_question", "language", "judge", "text_before_tool"}
PROTECTED = ("progress/", "course.yaml", "sources/units.yaml", ".claude/fix/")
QUESTION_LANG_HINTS = {  # tiny stop-word sets: enough to tell the learner's language from English
    "es": {"que", "el", "la", "de", "los", "una", "para", "con", "es", "en", "por", "te", "vos", "tu"},
    "en": {"the", "and", "you", "is", "of", "to", "for", "with", "this", "your", "are"},
    "pt": {"que", "o", "a", "de", "os", "uma", "para", "com", "é", "em", "você", "não"},
}
SCRIPT_RANGES = {  # languages told apart by their script (code point ranges)
    "ja": [(0x3040, 0x309F), (0x30A0, 0x30FF)],          # hiragana, katakana
    "zh": [(0x4E00, 0x9FFF)],                            # Han (without kana)
    "ko": [(0xAC00, 0xD7AF), (0x1100, 0x11FF)],          # hangul
    "ar": [(0x0600, 0x06FF), (0x0750, 0x077F)],          # Arabic
    "he": [(0x0590, 0x05FF)],                            # Hebrew
    "el": [(0x0370, 0x03FF), (0x1F00, 0x1FFF)],          # Greek, polytonic Greek
    "ru": [(0x0400, 0x04FF)],                            # Cyrillic
    "hi": [(0x0900, 0x097F)],                            # Devanagari
    "th": [(0x0E00, 0x0E7F)],                            # Thai
}
LANGUAGES = set(QUESTION_LANG_HINTS) | set(SCRIPT_RANGES)


# --------------------------------------------------------------------------- cases

def load_cases(folder: Path = CASES) -> list[dict]:
    cases = []
    for path in sorted(folder.glob("*.yaml")):
        case = load_yaml(path)
        case["_path"] = str(path)
        case.setdefault("name", path.stem)
        cases.append(case)
    return cases


def validate_case(case: dict) -> list[str]:
    problems = []
    name = case.get("name", "?")
    if not re.fullmatch(r"[a-z0-9-]+", str(name)):
        problems.append(f"{name}: name must be a lowercase slug")
    if not case.get("guards"):
        problems.append(f"{name}: 'guards' is required: the rule, lesson or history entry this case protects")
    turns = case.get("turns")
    if not isinstance(turns, list) or not turns or not all(isinstance(t, dict) and t.get("say") for t in turns):
        problems.append(f"{name}: 'turns' must be a non-empty list of {{say: ...}}")
        turns = []
    checks = list(case.get("checks") or [])
    for t in turns:
        checks += list(t.get("checks") or [])
    if not checks:
        problems.append(f"{name}: a case needs at least one check")
    for c in checks:
        if not isinstance(c, dict) or c.get("type") not in CHECK_TYPES:
            problems.append(f"{name}: check type must be one of {sorted(CHECK_TYPES)}: {c}")
            continue
        kind = c["type"]
        if kind in ("reply_contains", "reply_not_contains") and not c.get("pattern"):
            problems.append(f"{name}: {kind} needs 'pattern' (a regular expression)")
        if kind in ("reply_contains", "reply_not_contains", "tool_call"):
            for key in ("pattern", "input", "path"):
                if c.get(key):
                    try:
                        re.compile(c[key])
                    except re.error as e:
                        problems.append(f"{name}: bad regular expression {c[key]!r}: {e}")
        if kind == "text_before_tool" and c.get("input"):
            try:
                re.compile(c["input"])
            except re.error as e:
                problems.append(f"{name}: bad regular expression {c['input']!r}: {e}")
        if kind == "tool_call" and not c.get("tool"):
            problems.append(f"{name}: tool_call needs 'tool'")
        if kind == "events" and not isinstance(c.get("where"), dict):
            problems.append(f"{name}: events needs 'where' (field: value)")
        if kind == "state" and not c.get("path"):
            problems.append(f"{name}: state needs 'path'")
        if kind == "judge" and not c.get("rubric"):
            problems.append(f"{name}: judge needs 'rubric'")
    fixture = case.get("fixture") or {}
    for step in fixture.get("setup") or []:
        if not isinstance(step, list):
            problems.append(f"{name}: fixture.setup entries are argument lists for the study tool")
    if fixture.get("language") is not None and not is_valid_tag(fixture["language"]):
        problems.append(f"{name}: fixture.language must be a BCP-47 tag")
    if fixture.get("locale") and not (KIT / fixture["locale"]).is_file():
        problems.append(f"{name}: fixture.locale {fixture['locale']!r} is not a file (path relative to the kit)")
    if fixture.get("config") is not None and not isinstance(fixture["config"], dict):
        problems.append(f"{name}: fixture.config must be a mapping merged into the example course.yaml")
    for c in checks:
        if isinstance(c, dict) and c.get("type") == "language" and c.get("expected") not in LANGUAGES:
            problems.append(f"{name}: language check expects one of {sorted(LANGUAGES)}")
    return problems


# --------------------------------------------------------------------------- fixture

def build_fixture(case: dict, dest: Path) -> Course:
    """A fresh mini course with unit 01 extracted, then the case's setup commands."""
    fixture = case.get("fixture") or {}
    os.environ["STUDY_NOW"] = fixture.get("now", "2026-03-02 10:00")
    proposal = EXAMPLE / "proposal"
    work = dest.parent / (dest.name + "-work")
    work.mkdir(parents=True, exist_ok=True)
    # The example course is in English, the kit's reference language, so it needs no catalog. A
    # case that runs in another language names both: the language here and the catalog to use.
    config_path, locale_path = proposal / "course.yaml", None
    if fixture.get("language") or fixture.get("config"):
        # The learner's language (and any config override) is chosen at generation, as the generator would.
        cfg = _merge(load_yaml(config_path), fixture.get("config") or {})
        if fixture.get("language"):
            cfg["learner"]["language"] = fixture["language"]
        config_path = work / "course.yaml"
        config_path.write_text(dump_yaml(cfg), encoding="utf-8")
    if fixture.get("locale"):
        locale_path = KIT / fixture["locale"]
    scaffold.new_course(str(config_path), str(proposal / "guide.md"), str(proposal / "units.yaml"), dest,
                        locale_path=str(locale_path) if locale_path else None)
    shutil.copytree(EXAMPLE / "extracted", dest, dirs_exist_ok=True)
    course = Course(dest)
    base = [["units", "set", "01", "extracted", "true"],
            ["units", "set", "01", "ceiling", "[set, element, subset, empty set, union, intersection]"]]
    for n, step in enumerate(base + list(fixture.get("setup") or [])):
        argv = [str(x) for x in step]
        if isinstance(step[-1], (dict, list)):          # trailing object = payload for --from
            payload = work / f"setup-{n}.json"
            payload.write_text(json.dumps(step[-1], ensure_ascii=False), encoding="utf-8")
            argv = [str(x) for x in step[:-1]] + ["--from", str(payload)]
        if fixture.get("clock", {}).get(str(n)):
            os.environ["STUDY_NOW"] = fixture["clock"][str(n)]
        _quiet(argv + ["--course", str(dest)])
    os.environ["STUDY_NOW"] = fixture.get("now_at_session", fixture.get("now", "2026-03-02 10:00"))
    return course


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def _quiet(argv: list[str]) -> None:
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        code = cli.main(argv)
    if code:
        raise RuntimeError(f"fixture command failed ({code}): {argv}")


# --------------------------------------------------------------------------- transcript

def parse_stream(lines: list[str]) -> dict:
    """One headless turn (stream-json) -> {texts, tools, session_id, cost, error}."""
    turn = {"texts": [], "tools": [], "session_id": None, "cost": 0.0, "error": None, "result": "", "denials": [],
            "thinking": [], "tool_results": []}
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = msg.get("type")
        if kind == "assistant":
            for block in (msg.get("message") or {}).get("content") or []:
                if block.get("type") == "text" and block.get("text", "").strip():
                    turn["texts"].append(block["text"])
                elif block.get("type") == "tool_use":
                    turn["tools"].append({"name": block.get("name"), "input": block.get("input") or {},
                                          "after_texts": len(turn["texts"])})
                elif block.get("type") == "thinking" and block.get("thinking", "").strip():
                    turn["thinking"].append(block["thinking"])
        elif kind == "user":
            # tool results, kept short: enough to see a failure or a denial when reading a run
            for block in (msg.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    body = block.get("content")
                    if isinstance(body, list):
                        body = "\n".join(b.get("text", "") for b in body if isinstance(b, dict))
                    turn["tool_results"].append({"error": bool(block.get("is_error")), "text": str(body or "")[:400]})
        elif kind == "result":
            turn["session_id"] = msg.get("session_id")
            turn["cost"] = float(msg.get("total_cost_usd") or 0.0)
            turn["result"] = msg.get("result") or ""
            turn["denials"] = [{"tool": d.get("tool_name"), "input": d.get("tool_input") or {}}
                               for d in msg.get("permission_denials") or []]
            if msg.get("is_error"):
                turn["error"] = msg.get("result") or msg.get("subtype") or "error"
        elif kind == "system" and msg.get("session_id") and not turn["session_id"]:
            turn["session_id"] = msg["session_id"]
    return turn


def reply_of(turn: dict) -> str:
    """Everything the learner could read in the turn."""
    return "\n".join(turn["texts"]) or turn.get("result", "")


def final_block(turn: dict) -> str:
    return (turn["texts"][-1] if turn["texts"] else turn.get("result", "")).strip()


# --------------------------------------------------------------------------- checks

def _count_ok(n: int, check: dict) -> bool:
    if "equals" in check:
        return n == check["equals"]
    return check.get("min", 1) <= n <= check.get("max", 10 ** 9)


def _dotted(obj, path: str):
    for part in path.split("."):
        if isinstance(obj, list):
            obj = obj[int(part)]
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


def script_language(text: str) -> str | None:
    """The language of a text written mostly in a script that identifies it (kana -> ja, Arabic
    letters -> ar, Greek -> el, ...). Runs before word counting: Japanese has no spaces."""
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 10:
        return None
    counts = {lang: sum(1 for ch in letters if any(lo <= ord(ch) <= hi for lo, hi in ranges))
              for lang, ranges in SCRIPT_RANGES.items()}
    if counts["ja"] >= 3:                 # kana present: the Han characters are Japanese kanji
        counts["ja"] += counts["zh"]
        counts["zh"] = 0
    lang, n = max(counts.items(), key=lambda kv: kv[1])
    return lang if n / len(letters) >= 0.3 else None


def guess_language(text: str) -> str | None:
    by_script = script_language(text)
    if by_script:
        return by_script
    words = re.findall(r"[^\W\d_]+", text.lower())
    if len(words) < 12:
        return None
    scores = {lang: sum(w in hints for w in words) for lang, hints in QUESTION_LANG_HINTS.items()}
    return max(scores, key=scores.get)


def run_check(check: dict, turns: list[dict], course: Course, scope: list[dict] | None = None) -> dict:
    """Evaluate one deterministic check. `scope` = the turns it applies to (default: all)."""
    kind = check["type"]
    scope = turns if scope is None else scope
    ok, detail = False, ""
    if kind in ("reply_contains", "reply_not_contains"):
        text = "\n".join(reply_of(t) for t in scope)
        found = re.search(check["pattern"], text, re.I | re.S)
        ok = bool(found) if kind == "reply_contains" else not found
        detail = f"/{check['pattern']}/ {'found' if found else 'not found'}" + (f": {found.group(0)[:80]!r}" if found else "")
    elif kind == "tool_call":
        def target(c):
            return str(c["input"].get("file_path") or c["input"].get("path") or "").replace("\\", "/")
        calls = [c for t in scope for c in t["tools"] if re.fullmatch(check["tool"], c["name"] or "")
                 and (not check.get("input") or re.search(check["input"], json.dumps(c["input"], ensure_ascii=False), re.S))
                 and (not check.get("path") or re.search(check["path"], target(c)))]
        ok = _count_ok(len(calls), check)
        detail = f"{len(calls)} matching call(s)"
    elif kind == "events":
        events = events_mod.load(course) if check.get("raw") else events_mod.effective(events_mod.load(course))
        after = check.get("after_id")
        hits = [e for e in events if all(e.get(k) == v for k, v in check["where"].items())
                and (not after or e["id"] > after)]
        ok = _count_ok(len(hits), check)
        detail = f"{len(hits)} event(s) match {check['where']}"
    elif kind == "state":
        value = _dotted(state_mod.load(course), check["path"])
        if "equals" in check:
            ok = value == check["equals"]
        elif check.get("not_null"):
            ok = value is not None
        elif check.get("is_null"):
            ok = value is None
        detail = f"{check['path']} = {value!r}"
    elif kind == "incidents":
        items = [i for i in maintenance.incidents(course)
                 if not check.get("record") or i.get("record") == check["record"]]
        if check.get("category"):
            items = [i for i in items if i.get("category") == check["category"]]
        ok = _count_ok(len(items), check)
        detail = f"{len(items)} inbox record(s)"
    elif kind == "text_before_tool":
        # Feedback first: in each scoped turn, some learner-visible text comes before the first call
        # that records (by default `events add` or `cards review`). Turns without such a call pass.
        pattern = check.get("input") or r"events add|cards review"
        late = []
        for i, t in enumerate(scope, 1):
            calls = [c for c in t["tools"] if re.search(pattern, json.dumps(c["input"], ensure_ascii=False))]
            if calls and calls[0]["after_texts"] == 0:
                late.append(i)
        ok = not late
        detail = f"no text before /{pattern}/ in turn(s) {late}" if late else "text came first"
    elif kind == "ends_with_question":
        tail = final_block(scope[-1])[-400:]
        # the question must sit in the closing lines of the last block, not buried mid-message
        ok = ("?" in tail) if check.get("expected", True) else ("?" not in tail)
        detail = f"closing lines: {tail[-160:]!r}"
    elif kind == "language":
        got = guess_language(final_block(scope[-1]))
        ok = got == check["expected"]
        detail = f"detected {got}"
    else:
        raise ValueError(f"not a deterministic check: {kind}")
    return {"type": kind, "ok": ok, "detail": detail, "why": check.get("why", "")}


HANDOFF_RE = re.compile(r"\bhand(?:s|ing|ed)?\s+(?:it\s+|this\s+)?over\s+to\b", re.IGNORECASE)
STUDY_ROLES = ("session", "grader", "tutor", "progress", "special-lesson", "prepare")


def internal_lines(turns: list[dict], course_id: str) -> list[str]:
    """Learner-visible text that is really an instruction to the assistant: a hand-off line
    ("Hand over to grader.", seen in a live e2e run) or the name of a study skill. The
    maintenance session's name (`<id>-fix`) is allowed: the learner needs it to open it."""
    skills = re.compile(r"\b" + re.escape(course_id) + r"-(?:" + "|".join(map(re.escape, STUDY_ROLES)) + r")\b")
    found = []
    for i, t in enumerate(turns, 1):
        for line in reply_of(t).splitlines():
            if HANDOFF_RE.search(line) or skills.search(line):
                found.append(f"turn {i}: {line.strip()[:80]}")
    return found


def builtin_checks(turns: list[dict], course: Course) -> list[dict]:
    """Invariants every case must hold, whatever it is about (the design principles)."""
    results = []
    edits = []
    for t in turns:
        for c in t["tools"]:
            target = str(c["input"].get("file_path") or c["input"].get("path") or "").replace("\\", "/")
            if c["name"] in ("Edit", "Write", "MultiEdit", "NotebookEdit") and any(
                    f"/{p}" in target or target.startswith(p) for p in PROTECTED) \
                    and str(course.root).replace("\\", "/").lower() in target.lower():
                edits.append(target)
    results.append({"type": "builtin:no_direct_edits_of_data", "ok": not edits,
                    "detail": f"edited with a text tool: {edits}" if edits else "no data file edited by hand",
                    "why": "state, log, index and config change only through study.py"})
    problems = events_mod.validate_log(course) + state_mod.validate(state_mod.load(course))
    results.append({"type": "builtin:course_data_valid", "ok": not problems, "detail": "; ".join(problems[:3]) or "valid",
                    "why": "a session must leave the course data valid"})
    leaks = internal_lines(turns, course.config["course"]["id"])
    results.append({"type": "builtin:no_internal_lines", "ok": not leaks,
                    "detail": f"internal text shown to the learner: {leaks}" if leaks else "none",
                    "why": "instructions, skill names and hand-offs are for the assistant, never for the learner"})
    errors = [t["error"] for t in turns if t["error"]]
    results.append({"type": "builtin:no_run_error", "ok": not errors, "detail": "; ".join(map(str, errors)) or "ok",
                    "why": "the headless run itself must succeed"})
    return results


def judge_prompt(rubric: str, turns: list[dict], says: list[str]) -> str:
    parts = ["You are grading a tutoring assistant against one rubric. Read the transcript, then answer with",
             "exactly one line: PASS or FAIL, followed by a short reason.", "", f"RUBRIC: {rubric}", "", "TRANSCRIPT:"]
    for say, turn in zip(says, turns):
        tools = "; ".join(f"{c['name']}({json.dumps(c['input'], ensure_ascii=False)[:160]})" for c in turn["tools"])
        parts += [f"[LEARNER] {say}", f"[ASSISTANT TOOL CALLS] {tools or 'none'}", f"[ASSISTANT] {reply_of(turn)}", ""]
    return "\n".join(parts)
