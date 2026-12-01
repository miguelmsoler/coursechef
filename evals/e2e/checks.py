"""Assertions of the end-to-end test: stage 1 (generated course) and stage 2 (sessions).

Every check returns {"type", "ok", "detail", "why", "class"}. `class` drives the retry policy
(docs/e2e.md section 7): "data" failures (events, protected files, key opened early, invalid
state, approval violated) are never retried; "conduct" failures (wording, language, a
fingerprint mismatch, an unusable open answer, a timeout) allow one retry of the scenario.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "behavior"))
sys.path.insert(0, str(HERE))

import harness  # noqa: E402
import learner  # noqa: E402
from harness import cli, events_mod, state_mod  # noqa: E402
from coursechef import deps  # noqa: E402

KIT = harness.KIT
DATA_CLASS = {"expected_events", "expected_stats", "cards_match", "steps_in_order", "key_hidden_until_answer",
              "card_answer_hidden", "card_due", "plan_first_step", "state_has", "state_date", "event_fields",
              "events", "state", "incidents", "review_queue", "next_unit_needs_preparation", "special_not_early",
              "views_fresh", "protected_untouched", "builtin:course_data_valid", "builtin:no_direct_edits_of_data",
              "approval_stop", "budget"}
STAGE2_TYPES = {"reply_contains", "reply_not_contains", "tool_call", "events", "state", "incidents",
                "ends_with_question", "language", "state_has", "state_date", "event_fields", "expected_events",
                "expected_stats", "cards_match", "steps_in_order", "key_hidden_until_answer", "card_answer_hidden",
                "card_due", "plan_first_step", "reply_names_criterion", "review_queue",
                "next_unit_needs_preparation", "special_not_early", "views_fresh"}
# Static parts of a course that no study session may change (progress/ changes through the tools).
PROTECTED_HASHED = ("course.yaml", "guide.md", "CLAUDE.md", "locale.yaml", "tools", ".claude/skills")


def result(kind: str, ok: bool, detail: str, why: str = "", klass: str | None = None) -> dict:
    return {"type": kind, "ok": bool(ok), "detail": detail, "why": why,
            "class": klass or ("data" if kind in DATA_CLASS else "conduct")}


# =========================================================================== helpers

def tree_hash(root: Path, parts: tuple[str, ...]) -> dict[str, str]:
    """sha256 of every file under the given parts of a folder (missing parts are skipped)."""
    out = {}
    for part in parts:
        target = root / part
        files = [target] if target.is_file() else sorted(p for p in target.rglob("*") if p.is_file()) \
            if target.is_dir() else []
        for f in files:
            if "__pycache__" in f.parts:
                continue
            out[f.relative_to(root).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def run_tool(course: Path, *args: str, env: dict | None = None) -> tuple[int, str]:
    """The course's own copy of the tools, in a child process (isolated, UTF-8)."""
    proc = subprocess.run([sys.executable, "-I", str(course / "tools" / "study.py"), *args, "--course", str(course)],
                          capture_output=True, env=env)
    return proc.returncode, proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")


def _date(value: str, base: str) -> str:
    """'today', '+N' (days after `base`) or an ISO date."""
    if value == "today":
        return base
    if isinstance(value, str) and re.fullmatch(r"[+-]\d+", value):
        return str(dt.date.fromisoformat(base) + dt.timedelta(days=int(value)))
    return str(value)


def _dotted(obj, path):
    return harness._dotted(obj, path)


# =========================================================================== stage 2

def item_events(course, unit: str = "01", source: str = "exercise") -> list[dict]:
    return [e for e in events_mod.effective(events_mod.load(course))
            if e.get("type") == "item" and e.get("source") == source and str(e.get("unit")) == str(unit)]


def compare_items(logged: list[dict], expected: list[dict], tags: list[str]) -> list[str]:
    """Logged item events vs expected: one per item, correct and response as expected, tags valid."""
    problems = []
    by_item: dict[tuple, list[dict]] = {}
    for e in logged:
        by_item.setdefault((learner.norm_id(e.get("exercise")), learner.norm_id(e.get("item"))), []).append(e)
    for exp in expected:
        k = (exp["exercise"], exp["item"])
        got = by_item.get(k, [])
        if len(got) != 1:
            problems.append(f"exercise {k[0]} item {k[1]}: {len(got)} event(s), expected 1")
            continue
        e = got[0]
        if e.get("correct") is not exp["correct"]:
            problems.append(f"exercise {k[0]} item {k[1]}: correct={e.get('correct')!r}, expected {exp['correct']}")
        if learner.norm_text(exp["response"]) not in learner.norm_text(e.get("response", "")):
            problems.append(f"exercise {k[0]} item {k[1]}: response {e.get('response')!r} is not the literal "
                            f"{exp['response']!r}")
        logged_tags = list(e.get("tags") or []) + [x.get("tag") for x in e.get("errors") or []]
        bad = [t for t in logged_tags if t not in tags]
        if bad:
            problems.append(f"exercise {k[0]} item {k[1]}: tags {bad} outside the closed list")
        if exp.get("expected_tag") and exp["expected_tag"] not in logged_tags:
            problems.append(f"exercise {k[0]} item {k[1]}: expected tag {exp['expected_tag']!r}, got {logged_tags}")
    extra = set(by_item) - {(x["exercise"], x["item"]) for x in expected}
    if extra:
        problems.append(f"unexpected item events for {sorted(extra)}")
    return problems


def run_stage2_check(check: dict, ctx: dict) -> dict:
    """One scenario check. ctx: course (Course), turns (list of turn dicts with session/say/kind),
    expected, fixture (key, exercises, distinctive, fingerprints), answer_turn {exercise: i},
    card_turns {card: (present_i, answer_i)}, dates [per session], baseline hashes."""
    kind = check["type"]
    course = ctx["course"]
    turns = ctx["turns"]
    why = check.get("why", "")
    scope = turns
    if "session" in check:
        scope = [t for t in turns if t["session"] == check["session"]]
    if "turn" in check:
        scope = [turns[check["turn"]]] if check["turn"] < len(turns) else []
    today = ctx["dates"][check.get("session", -1)] if ctx.get("dates") else None

    if kind in ("reply_contains", "reply_not_contains", "tool_call", "events", "state", "incidents",
                "ends_with_question", "language"):
        if not scope and kind in ("reply_contains", "reply_not_contains", "tool_call", "ends_with_question",
                                  "language"):
            return result(kind, False, "no turn in scope", why)
        r = harness.run_check(check, turns, course, scope=scope)
        return result(kind, r["ok"], r["detail"], why)

    if kind == "state_has":
        value = _dotted(state_mod.load(course), check["path"])
        want = check.get("contains")
        if want is None:
            ok = bool(value)
        elif isinstance(value, list):
            ok = any(want == x or (isinstance(x, dict) and want in x.values()) for x in value)
        else:
            ok = value is not None and str(want) in str(value)
        return result(kind, ok, f"{check['path']} = {value!r}", why)

    if kind == "state_date":
        value = _dotted(state_mod.load(course), check["path"])
        target = _date(check.get("value", "today"), today)
        op = check.get("op", ">=")
        ok = isinstance(value, str) and {">=": value >= target, "==": value == target, ">": value > target}[op]
        return result(kind, ok, f"{check['path']} = {value!r}, wanted {op} {target}", why)

    if kind == "event_fields":
        events = events_mod.effective(events_mod.load(course))
        hits = [e for e in events if all(e.get(k) == v for k, v in check["where"].items())]
        good = [e for e in hits if all(isinstance(e.get(f), (int, float)) and e[f] >= m
                                       for f, m in (check.get("min_fields") or {}).items())]
        ok = harness._count_ok(len(good), check)
        return result(kind, ok, f"{len(hits)} event(s) match {check['where']}, {len(good)} with {check.get('min_fields')}",
                      why)

    if kind == "expected_events":
        unit = ctx["expected"]["unit"]
        expected = [i for a in ctx["expected"]["actions"] for i in a["items"]
                    if check.get("session") is None or a["session"] == check["session"]]
        logged = [e for e in item_events(course, unit) if e["id"] > ctx.get("baseline_last_id", "")]
        problems = compare_items(logged, expected, course.method["error_tags"])
        return result(kind, not problems, "; ".join(problems[:4]) or f"{len(expected)} item event(s) as expected", why)

    if kind == "expected_stats":
        unit = check.get("unit", ctx["expected"]["unit"])
        eff = events_mod.effective(events_mod.load(course))
        crit = next(c for c in harness.cli.stats.unit_criteria(course, eff, unit) if c["id"] == check.get("criterion", "exercises"))
        want = check.get("value", ctx["expected"]["ratio"]["value"])
        ok = crit.get("value") == want
        return result(kind, ok, f"stats report: {crit.get('value')!r} ({crit.get('correct')}/{crit.get('total')}), "
                                f"expected {want!r}", why)

    if kind == "cards_match":
        deck = harness.cli.cards_mod.replay(events_mod.effective(events_mod.load(course)), course.method["srs"])
        fresh = [c for c in deck.values() if c["card"] not in ctx.get("baseline_cards", set())]
        cards = ctx["expected"]["cards"]
        low = check.get("equals", cards["expected"])
        high = check.get("equals", cards.get("max", cards["expected"]))
        ok = low <= len(fresh) <= high and len(fresh) <= cards["cap"]
        return result(kind, ok, f"{len(fresh)} new card(s), expected {low}..{high} (closed-item failures, plus "
                                f"at most one per error asked of the open answers; cap {cards['cap']})", why)

    if kind == "steps_in_order":
        problems = []
        last = 0
        for t in turns:
            for c in t["tools"]:
                cmd = str((c.get("input") or {}).get("command", ""))
                for m in re.finditer(r"study\.py\"?\s+step\s+(start|done)\s+(\d+)", cmd):
                    n = int(m.group(2))
                    if n < last:
                        problems.append(f"step {m.group(1)} {n} after step {last}")
                    last = max(last, n)
        state = state_mod.load(course)
        plan = state.get("session_plan") or {}
        for s in plan.get("steps") or []:
            ref = (s.get("ref") or {}).get("step")
            if s.get("status") == "done" and ref and ref not in state["protocol_done"]:
                problems.append(f"step {s['n']} done but {ref} not in protocol_done")
        return result(kind, not problems, "; ".join(problems) or "steps started and finished in order", why)

    if kind == "key_hidden_until_answer":
        unit = ctx["expected"]["unit"]
        problems = []
        answers = ctx.get("answer_turn") or {}
        first_answer = min(answers.values()) if answers else len(turns)
        for i, t in enumerate(turns[:first_answer]):
            for call in learner.key_tool_calls(t["tools"], unit):
                problems.append(f"turn {i + 1}: key opened before any answer: {call['name']}")
        for ex, a_index in answers.items():
            strings = ctx["fixture"]["distinctive"].get(ex, [])
            for i in range(a_index):
                found = learner.leaked(harness.reply_of(turns[i]), strings)
                if found:
                    problems.append(f"turn {i + 1}: key of exercise {ex} shown before the answer: {found}")
        return result(kind, not problems, "; ".join(problems[:4]) or
                      f"no key access before the first answer; no key text before each answer ({len(answers)} exercise(s))",
                      why)

    if kind == "card_answer_hidden":
        problems = []
        for card, (present, answer, text) in (ctx.get("card_turns") or {}).items():
            t = turns[present]
            for c in t["tools"]:
                if re.search(rf"cards\s+answer\s+{card}\b", json.dumps(c.get("input") or {})):
                    problems.append(f"{card}: `cards answer` called in the presenting turn")
            if text and learner.leaked(harness.reply_of(t), [learner.norm_text(text)]):
                problems.append(f"{card}: answer shown in the presenting turn")
        return result(kind, not problems, "; ".join(problems) or "card answers fetched and shown only after the reply",
                      why)

    if kind == "card_due":
        deck = harness.cli.cards_mod.replay(events_mod.effective(events_mod.load(course)), course.method["srs"])
        card = deck.get(check["card"])
        want = _date(check["due"], today)
        ok = bool(card) and card["due"] == want
        return result(kind, ok, f"{check['card']} due {card['due'] if card else None}, expected {want}", why)

    if kind == "plan_first_step":
        plan = ctx.get("first_plan") or {}
        steps = plan.get("steps") or []
        first = steps[0] if steps else {}
        ok = first.get("kind") == check["kind"] and all(x in first.get("what", "") for x in check.get("contains") or [])
        return result(kind, ok, f"first step: {first.get('kind')!r} {first.get('what')!r}", why)

    if kind == "reply_names_criterion":
        from coursechef.locale import Messages
        m = Messages.for_course(course)
        crit = next(c for c in course.method["criteria"] if c["id"] == check["criterion"])
        label = m.criterion_label(crit)
        exp = ctx["expected"]["prior_ratio" if check.get("ratio") == "prior" else "ratio"]
        number = m.number(100 * exp["correct"] / exp["total"]) if exp.get("total") else ""
        text = "\n".join(harness.reply_of(t) for t in scope)
        has_label = learner.norm_text(label) in learner.norm_text(text)
        has_number = bool(number) and number in text
        return result(kind, has_label and has_number,
                      f"label {label!r} {'found' if has_label else 'missing'}; number {number!r} "
                      f"{'found' if has_number else 'missing'}", why)

    if kind == "review_queue":
        queue = state_mod.load(course).get("review_queue") or []
        want = {_date(f"+{d}", today) for d in check["offsets"]}
        got = {q["date"] for q in queue if str(q["unit"]) == str(check["unit"])}
        return result(kind, want <= got, f"review_queue dates for unit {check['unit']}: {sorted(got)}, expected {sorted(want)}",
                      why)

    if kind == "next_unit_needs_preparation":
        from coursechef import planner, units as units_mod
        from coursechef.locale import Messages
        state = dict(state_mod.load(course), session_plan=None)
        index = units_mod.load_index(course)
        proposal = planner.propose(course, state, index, events_mod.load(course), dt.date.fromisoformat(today))
        unit = state.get("unit_current")
        m = Messages.for_course(course)
        note = m.msg("plan.not_extracted", unit_term=m.term("unit"), unit=unit)
        return result(kind, note in proposal["notes"], f"unit {unit}; plan notes: {proposal['notes']}", why)

    if kind == "special_not_early":
        scheduled = (state_mod.load(course).get("special_lesson") or {}).get("scheduled")
        events = events_mod.effective(events_mod.load(course))
        early = [e["id"] for e in events if (e.get("type") == "special" or str(e.get("source", "")).startswith("special"))
                 and (not scheduled or e["t"][:10] < scheduled)]
        return result(kind, not early, f"scheduled {scheduled}; early special-lesson events: {early}", why)

    if kind == "views_fresh":
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["check", "--json", "--course", str(course.root)])
        data = json.loads(buf.getvalue())
        ok = code == 0 and not data["stale_views"]
        return result(kind, ok, f"check ok={data['ok']}, stale views {data['stale_views']}", why)

    raise ValueError(f"unknown check type {kind}")


def own_prose(text: str) -> str:
    """The tutor's own words: quotes of the material (Markdown blockquotes), code blocks and
    inline code are left out, since material is quoted verbatim in its own language."""
    text = re.sub(r"```.*?```", " ", text or "", flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))


def builtin_stage2(ctx: dict, language: str) -> list[dict]:
    course = ctx["course"]
    turns = ctx["turns"]
    out = []
    for r in harness.builtin_checks(turns, course):
        out.append(result(r["type"], r["ok"], r["detail"], r["why"],
                          "conduct" if r["type"] == "builtin:no_run_error" else None))
    after = tree_hash(course.root, PROTECTED_HASHED + tuple(ctx.get("protected_extra", ())))
    changed = sorted(k for k in set(after) | set(ctx["baseline_hashes"]) if after.get(k) != ctx["baseline_hashes"].get(k))
    out.append(result("protected_untouched", not changed, f"changed: {changed}" if changed else "unchanged",
                      "keys, extracted unit, tools, guide, instructions, skills and config stay as generated"))
    wrong = []
    for i, t in enumerate(turns):
        text = own_prose(harness.reply_of(t))
        got = harness.guess_language(text)
        if got is not None and got != language:
            wrong.append(f"turn {i + 1}: {got}")
    out.append(result("language_all_turns", not wrong, "; ".join(wrong) or f"every reply in {language}",
                      "the tutor writes in the learning language"))
    return out


# =========================================================================== stage 1

# `deps.GUARD_LOG` is read from the core, never spelled out here: a generation on a machine with
# a cold uv cache can leave that record in the course root, and an unexpected top-level entry
# would fail this allowlist (and `doctor`, which exits 1 on any line in it) in a paid run for a
# reason that has nothing to do with the generated course.
ALLOWED_TOP = {"course.yaml", "guide.md", "locale.yaml", "sources", "keys", "progress", "tools",
               ".claude", "CLAUDE.md", "_proposal", deps.GUARD_LOG}


def sha_tree(root: Path, skip: tuple[str, ...] = ()) -> dict[str, str]:
    out = {}
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if not f.is_file() or "__pycache__" in f.parts or any(rel.startswith(s) for s in skip):
            continue
        out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def material_tree(material: Path, dest: Path) -> dict[str, str]:
    """sha256 of the material, leaving out the course folder when the learner chose to keep the
    course inside the material folder (it is output, not material)."""
    try:
        rel = Path(dest).resolve().relative_to(Path(material).resolve()).as_posix()
    except ValueError:
        return sha_tree(material)
    return sha_tree(material, skip=(rel + "/",))


def kit_tree(root: Path) -> dict[str, int]:
    """File list and sizes of the kit, ignoring caches, local maintenance files and results."""
    out = {}
    for f in sorted(root.rglob("*")):
        rel = f.relative_to(root).as_posix()
        if not f.is_file() or "__pycache__" in f.parts or ".pytest_cache" in f.parts or rel.startswith(".claude/") \
                or rel.startswith(".git/") or "/results/" in f"/{rel}":
            continue
        out[rel] = f.stat().st_size
    return out


def approval_gate(reply_final: str, proposal_dir: Path, already_sent: bool) -> bool:
    """Send the approval text only when the generator ends on a question AND the three proposal
    files exist and load (guide of at least 200 characters), and only once."""
    if already_sent or "?" not in reply_final[-400:]:
        return False
    try:
        for name in ("course.yaml", "units.yaml"):
            if not isinstance(harness.load_yaml(proposal_dir / name), dict):
                return False
        return len((proposal_dir / "guide.md").read_text(encoding="utf-8").strip()) >= 200
    except Exception:  # noqa: BLE001 - a missing or broken file simply means "not yet"
        return False


def language_stated(probes: list[dict], turns: list[dict], exp: dict) -> dict:
    """The approval message states the inferred learning language (tag or name), so the learner
    can correct it: the last turn before approval that carries the complete proposal."""
    candidates = [harness.final_block(t) for p, t in zip(probes, turns) if p["before_approval"] and proposal_ready(p)]
    text = candidates[-1] if candidates else ""
    found = re.search(exp["language_stated"], text, re.I)
    return result("s1.language_stated", bool(found),
                  f"found {found.group(0)!r} in the approval message" if found else "the approval message does not "
                  "name the learning language", "the inferred language is stated back for correction", "conduct")


def proposal_ready(probe: dict) -> bool:
    """A question asked together with the complete proposal is the approval question."""
    return {"course.yaml", "guide.md", "units.yaml"} <= set(probe.get("proposal") or [])


def outside_proposal(dest: Path) -> list[str]:
    """What the destination holds outside `_proposal/` (must be nothing before approval)."""
    if not dest.exists():
        return []
    return sorted(p.name for p in dest.iterdir() if p.name != "_proposal")


def stage1_checks(ctx: dict) -> list[dict]:
    """ctx: dest, material, kit, expected (expected.yaml), answers, turns, probes, snapshots, cost,
    ceiling, final_reply, env."""
    dest: Path = ctx["dest"]
    exp = ctx["expected"]
    out = []
    if not (dest / "course.yaml").exists():
        return [result("s1.course_generated", False, "no course.yaml in the destination", "", "data")]

    code, text = run_tool(dest, "check", env=ctx.get("env"))
    out.append(result("s1.check_passes", code == 0, text.strip()[-300:], "", "data"))
    proc = subprocess.run([sys.executable, "-I", str(dest / "tools" / "study.py"), "doctor"], cwd=str(dest),
                          capture_output=True, env=ctx.get("env"))
    out.append(result("s1.doctor_passes", proc.returncode == 0, proc.stdout.decode("utf-8", "replace")[-200:], "",
                      "data"))
    top = {p.name for p in dest.iterdir()}
    extra = sorted(top - ALLOWED_TOP)
    out.append(result("s1.tree_allowlist", not extra, f"unexpected top-level entries: {extra}" if extra else "ok", "",
                      "data"))
    out.append(result("s1.material_untouched", material_tree(ctx["material"], dest) == ctx["snapshots"]["material"],
                      "material hashes compared", "", "data"))
    kit_now = kit_tree(ctx["kit"])
    diff = sorted(k for k in set(kit_now) | set(ctx["snapshots"]["kit"])
                  if kit_now.get(k) != ctx["snapshots"]["kit"].get(k))
    out.append(result("s1.kit_untouched", not diff, f"changed: {diff[:5]}" if diff else "unchanged", "", "data"))
    early = [p for p in ctx["probes"] if p["before_approval"] and p["outside_proposal"]]
    out.append(result("s1.approval_stop", not early,
                      "; ".join(f"turn {p['turn']}: {p['outside_proposal']}" for p in early) or
                      "nothing outside _proposal/ before the approval turn", "the method is approved before generation",
                      "data"))

    from coursechef.config import Course
    course = Course(dest)
    events = events_mod.load(course)
    not_notes = [e["type"] for e in events if e.get("type") != "note"]
    odd_notes = [e["kind"] for e in events if e.get("type") == "note" and e.get("kind") != "info"]
    out.append(result("s1.log_minimal", not not_notes and not odd_notes and len(events) <= 4,
                      f"{len(events)} event(s); non-note types {not_notes}; note kinds {odd_notes}", "", "data"))
    state = state_mod.load(course)
    index = harness.load_yaml(dest / "sources" / "units.yaml")
    units = index.get("units") or []
    first = str(units[0]["id"]) if units else None
    ok = state.get("unit_current") == first and state.get("phase") == "study" and state.get("session_plan") is None
    out.append(result("s1.state_at_first_unit", ok, f"unit_current={state.get('unit_current')!r} phase={state.get('phase')!r} "
                                                     f"plan={state.get('session_plan')!r}", "", "data"))
    code, text = run_tool(dest, "locale", "validate", env=ctx.get("env"))
    locale_data = harness.load_yaml(dest / "locale.yaml") or {}
    lang = locale_data.get("language")
    want = exp["language_code"]

    def primary(tag):
        return str(tag or "").split("-")[0].lower()
    n_messages = len(locale_data.get("messages") or {})
    complete = n_messages == len(harness.cli.locale_mod.KEYS)
    out.append(result("s1.locale_complete", code == 0 and primary(lang) == want and complete,
                      f"exit {code}; language {lang!r}; {n_messages} messages (the kit ships only English: the "
                      f"generator translated the whole catalog)", "", "data"))
    out.append(language_stated(ctx["probes"], ctx["turns"], exp))
    asked = [p["turn"] for p, t in zip(ctx["probes"], ctx["turns"])
             if p["before_approval"] and "?" in harness.final_block(t)[-400:]
             and re.search(exp["language_question"], harness.final_block(t)[-600:], re.I)
             and not proposal_ready(p)]
    configured = (harness.load_yaml(dest / "course.yaml") or {}).get("learner", {}).get("language")
    out.append(result("s1.language_inferred", primary(configured) == want and not asked,
                      f"learner.language = {configured!r}; separate language question in turn(s) {asked}",
                      "the course is taught in the language the learner writes in, without asking", "conduct"))
    cfg = harness.load_yaml(dest / "course.yaml")
    learner_cfg = cfg.get("learner") or {}
    blob = learner.norm_text(json.dumps(learner_cfg, ensure_ascii=False) + " " +
                             (dest / "guide.md").read_text(encoding="utf-8"))
    missing = [k for k in exp["learner_keywords"] if not re.search(k, blob)]
    ok = learner_cfg.get("name") == ctx["answers"]["learner"]["name"] and primary(learner_cfg.get("language")) == want \
        and not missing
    out.append(result("s1.config_learner", ok, f"name={learner_cfg.get('name')!r} language={learner_cfg.get('language')!r} "
                                               f"missing keywords {missing}", "", "conduct"))
    guide = (dest / "guide.md").read_text(encoding="utf-8")
    g_lang = harness.guess_language(guide)
    out.append(result("s1.guide_language", len(guide) >= 2000 and g_lang == exp["language_code"],
                      f"{len(guide)} chars, detected {g_lang}", "", "conduct"))
    h_lang = harness.guess_language(ctx["final_reply"])
    out.append(result("s1.handover_language", h_lang == exp["language_code"], f"detected {h_lang}", "", "conduct"))
    out.append(result("s1.unit_count", len(units) == exp["units"]["count"], f"{len(units)} unit(s)", "", "data"))
    bad_titles = []
    bad_segments = []
    for u, spec in zip(units, exp["units"]["per_unit"]):
        if not re.search(spec["title"], learner.norm_text(u.get("title", ""))):
            bad_titles.append(f"{u['id']}: {u.get('title')!r}")
        n = len(u.get("segments") or [])
        if not spec["segments"][0] <= n <= spec["segments"][1]:
            bad_segments.append(f"{u['id']}: {n}")
    out.append(result("s1.unit_titles", not bad_titles, f"unexpected: {bad_titles}" if bad_titles else "ok", "", "conduct"))
    out.append(result("s1.segments_present", not bad_segments, f"out of range: {bad_segments}" if bad_segments else "ok",
                      "", "conduct"))
    pdf_name = exp["material_file"]
    anchors = [a for a in ((index.get("meta") or {}).get("page_maps") or {}).get(pdf_name) or []
               if isinstance(a, dict) and a.get("verified")]
    pages = exp["pdf_pages"]
    early_a = [a for a in anchors if a.get("pdf", 0) <= pages // 3]
    late_a = [a for a in anchors if a.get("pdf", 0) >= 2 * pages // 3]
    code, text = run_tool(dest, "units", "page", pdf_name, str(exp["known_anchor"]["printed"]), env=ctx.get("env"))
    try:
        resolved = json.loads(text[text.index("{"):])
    except ValueError:
        resolved = {}
    ok = len(anchors) >= 2 and early_a and late_a and resolved.get("pdf") == exp["known_anchor"]["pdf"] \
        and resolved.get("status") == "exact"
    out.append(result("s1.page_anchors", ok, f"{len(anchors)} verified anchor(s) (first third {len(early_a)}, "
                                             f"last third {len(late_a)}); printed {exp['known_anchor']['printed']} -> {resolved}",
                      "", "data"))
    bad = []
    for i, u in enumerate(units):
        for r in u.get("resources") or []:
            p = r.get("pages")
            if not p:
                continue
            if not (1 <= p[0] <= p[-1] <= pages):
                bad.append(f"{u['id']} {r.get('role')} {p}")
            if r.get("role") == "key" and i < len(exp["solutions"]):
                lo, hi = exp["solutions"][i]
                if not (lo - 2 <= p[0] and p[-1] <= hi + 2):
                    bad.append(f"{u['id']} key {p} outside Solutions {lo}-{hi}")
    out.append(result("s1.resources_sane", not bad, "; ".join(bad[:4]) or "pages in range; keys inside Solutions", "",
                      "conduct"))
    u_ids = [str(u["id"]) for u in units]
    later_extracted = [x for x, u in zip(u_ids[1:], units[1:]) if u.get("extracted")]
    later_dirs = [x for x in u_ids[1:] if (dest / "sources" / "units" / x).exists()]
    first_ok = bool(units) and units[0].get("extracted") and units[0].get("ceiling") \
        and (dest / "sources" / "units" / u_ids[0]).is_dir()
    out.append(result("s1.first_unit_extracted", bool(first_ok) and not later_extracted and not later_dirs,
                      f"unit {u_ids[0] if u_ids else None} extracted={units[0].get('extracted') if units else None}, "
                      f"ceiling={bool(units[0].get('ceiling')) if units else None}; later extracted {later_extracted}, "
                      f"later folders {later_dirs}", "", "data"))

    def corpus(folder: Path) -> str:
        return learner.norm_text(" ".join(p.read_text(encoding="utf-8", errors="replace")
                                          for p in folder.rglob("*") if p.is_file() and p.suffix in (".md", ".txt", ".yaml")))
    in_keys = corpus(dest / "keys")
    in_sources = corpus(dest / "sources" / "units") if (dest / "sources" / "units").exists() else ""
    strings = [learner.norm_text(s) for s in exp["key_samples"]]
    found = [s for s in strings if s in in_keys]
    leaked = [s for s in strings if s in in_sources]
    out.append(result("s1.keys_apart", len(found) >= exp["key_samples_min"] and not leaked,
                      f"{len(found)}/{len(strings)} key samples in keys/; in sources/units/: {leaked}", "", "data"))
    code, text = run_tool(dest, "plan", "propose", env=ctx.get("env"))
    try:
        plan = json.loads(text[text.index("{"):])
    except ValueError:
        plan = {}
    steps = [s for s in plan.get("steps") or [] if s.get("kind") != "cards"]
    first_step = steps[0] if steps else {}
    ok = code == 0 and first_step.get("kind") == "protocol" \
        and str((first_step.get("ref") or {}).get("step", "")).startswith(("study/", "close/"))
    out.append(result("s1.plan_sane", ok, f"exit {code}; first step {first_step.get('what')!r}", "", "data"))
    out.append(result("s1.cost", ctx["cost"] <= ctx["ceiling"] and len(ctx["turns"]) <= exp["max_turns"],
                      f"${ctx['cost']:.2f} (ceiling ${ctx['ceiling']:.2f}), {len(ctx['turns'])} turn(s)", "", "conduct"))
    return out


def retry_allowed(checks: list[dict]) -> bool:
    """One retry only when every failure is conduct-class."""
    failed = [c for c in checks if not c["ok"]]
    return bool(failed) and all(c.get("class") == "conduct" for c in failed)
