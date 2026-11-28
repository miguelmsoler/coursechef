"""Command line for everything deterministic in a course: `python tools/study.py <command>`.

Skills call these commands for every state change, log entry, statistic,
schedule, lookup and query. Structured input always arrives through a UTF-8
file (`--from FILE`) or stdin (`--from -`), never as a quoted argument.
Exit codes: 0 ok; 1 invalid usage or input; 2 target not found; 3 validation failed.
What a command relays to the learner comes from the course's locale.yaml (`locale.Messages`);
everything else (errors, JSON field names, validator messages) is English and model-facing.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from . import cards as cards_mod
from . import deps, maintenance, planner, stats
from . import events as events_mod
from . import locale as locale_mod
from . import state as state_mod
from . import units as units_mod
from .config import Course, find_course
from .io import (CONFLICT_RE, StudyError, atomic_write, dump_yaml, find_conflicts, load_yaml, now, parse_date,
                 parse_yaml, read_structured, read_text, scratch_dir, stamp, today)
from .locale import Messages


def out(obj, as_json: bool, human=None) -> None:
    if as_json or human is None:
        print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))
    else:
        print(human(obj) if callable(human) else human)


def tmp_dir(course: Course | None, *parts: str) -> Path:
    return scratch_dir(course.config["course"]["id"] if course is not None else None).joinpath(*parts)


def _order(course: Course) -> list[str]:
    return units_mod.unit_ids(units_mod.load_index(course))


def _session(a, course: Course) -> str | None:
    """The session an event belongs to: --session if given, else the session of today's plan
    (open or already closed), so a second session the same day gets its own id (2026-03-02b)."""
    if getattr(a, "session", None):
        return a.session
    if not course.state.exists():
        return None
    return state_mod.current_session(state_mod.load(course), str(today()))


def _day(raw: str) -> str:
    return str(today()) if raw in (None, "", "today") else str(parse_date(raw))


def _value(raw: str):
    """Parse a scalar command-line value as YAML (null, numbers, true/false, text)."""
    return parse_yaml(raw) if raw not in ("",) else ""


# --------------------------------------------------------------------------- commands

def cmd_now(a, course):
    moment = now()
    try:  # the weekday in the learner's language when run inside a course, English otherwise
        m = Messages.for_course(find_course(a.course))
    except StudyError:
        m = Messages()
    out({"now": stamp(moment), "date": str(moment.date()), "weekday": m.weekday(moment.date())}, a.json,
        lambda o: f"{o['now']} {o['weekday']}")


def cmd_brief(a, course):
    out(planner.brief(course, today()), True)


def cmd_check(a, course):
    problems: list[str] = []
    from .config import validate_config
    problems += [f"course.yaml: {p}" for p in validate_config(course.config)]
    index = units_mod.load_index(course)
    problems += [f"units.yaml: {p}" for p in units_mod.validate_index(index)]
    order = units_mod.unit_ids(index)
    if course.state.exists():
        problems += [f"state.yaml: {p}" for p in state_mod.validate(state_mod.load(course), order)]
    else:
        problems.append("state.yaml: missing (run `study.py state init`)")
    if not problems or all(not p.startswith("course.yaml") for p in problems):
        problems += [f"events.jsonl: {p}" for p in events_mod.validate_log(course, set(order))]
    warnings: list[str] = []
    if course.locale_path.exists():
        found, warned = locale_mod.validate_catalog(load_yaml(course.locale_path), kind="course",
                                                    config=course.config)
        problems += [f"locale.yaml: {p}" for p in found]
        warnings += [f"locale.yaml: {w}" for w in warned]
    else:
        warnings.append("locale.yaml: missing (a course generated before locales existed: messages are English "
                        "and labels come from course.yaml; `scaffold set-language` creates it)")
    conflicts = [str(p.relative_to(course.root)) for p in find_conflicts(course.root / "progress")]
    conflicts += [str(p.relative_to(course.root)) for p in find_conflicts(course.sources)]
    conflicts += [p.name for p in sorted(course.root.iterdir()) if p.is_file() and CONFLICT_RE.search(p.name)]
    problems += [f"conflict copy: {c} (merge by hand in order, then delete the copy)" for c in conflicts]
    views = stats.derive(course, events_mod.effective(events_mod.load(course)), write=False) if not problems else {}
    stale = [n for n, text in views.items()
             if not (course.progress / n).exists() or read_text(course.progress / n) != text]
    result = {"ok": not problems, "problems": problems, "warnings": warnings, "stale_views": stale}
    out(result, a.json, lambda o: "OK: course data is valid." + (f" Stale views: {stale} (run `derive`)." if stale else "")
        if o["ok"] else "PROBLEMS:\n- " + "\n- ".join(o["problems"]))
    return 0 if not problems else 3


def cmd_doctor(a, course):
    extras = a.extras.split(",") if a.extras else None
    if extras is None:
        try:
            extras = list(find_course(a.course).config.get("requires") or [])
        except StudyError:
            extras = []
    report = deps.doctor([e for e in extras if e])
    try:   # inside a course: also whether the kit it records is still there (maintenance needs it)
        target = find_course(a.course)
        from . import scaffold
        report["kit"] = scaffold.kit_report(target.config, target.root)
    except StudyError:
        pass
    out(report, a.json, deps.format_doctor)
    return 0 if report["ok"] else 1


def cmd_setup(a, course):
    extras = [e for e in (a.extras or "").split(",") if e]
    if not extras:
        try:
            extras = list(find_course(a.course).config.get("requires") or [])
        except StudyError:
            extras = []
    result = deps.setup(extras, upgrade=a.upgrade)
    out(result, a.json, lambda o: f"Environment ready at {o['venv']} ({', '.join(o['installed'])}).")


def cmd_state(a, course):
    order = _order(course)
    if a.action == "init":
        if course.state.exists() and not a.force:
            raise StudyError("state.yaml already exists (use --force only when generating a course)")
        index = units_mod.load_index(course)
        unit = a.unit or (order[0] if order else None)
        segs = units_mod.get_unit(index, unit).get("segments") if unit else None
        state_mod.save(course, state_mod.new_state(unit, str(segs[0]["id"]) if segs else None), order)
        if not course.events.exists():
            atomic_write(course.events, "")
        print(f"state initialized at unit {unit}")
    elif a.action == "show":
        state = state_mod.load(course)
        out(state, a.json, lambda s: dump_yaml(s).rstrip())
    elif a.action == "set":
        with state_mod.Session(course, order, a.dry_run) as s:
            state_mod.set_field(s.state, a.path, _value(a.value))
        print(f"{a.path} = {a.value}")
    elif a.action == "list-add":
        with state_mod.Session(course, order, a.dry_run) as s:
            state_mod.list_add(s.state, a.path, read_structured(a.source))
        print(f"added to {a.path}")
    elif a.action == "list-remove":
        with state_mod.Session(course, order, a.dry_run) as s:
            state_mod.list_remove(s.state, a.path, a.selector)
        print(f"removed from {a.path}")


def cmd_plan(a, course):
    index = units_mod.load_index(course)
    order = units_mod.unit_ids(index)
    if a.action == "propose":
        with state_mod.Session(course, order, dry_run=not a.write) as s:
            proposal = planner.propose(course, s.state, index, events_mod.load(course), today())
            if a.write and not proposal["resume"]:
                if not proposal["steps"]:
                    raise StudyError("nothing to plan: " + "; ".join(proposal["notes"] or ["no steps"]), 2)
                state_mod.plan_create(s.state, proposal)
                proposal["written"] = True
                # A due special lesson is scheduled by the tool, for the next session (tomorrow): the
                # date is never computed by hand. The note tells the learner why, with the numbers.
                m = Messages.for_course(course)
                focus = stats.triggers(course, events_mod.effective(events_mod.load(course)), order, s.state,
                                       today(), m)
                if focus["due"] and not s.state["special_lesson"]["scheduled"]:
                    import datetime as dt
                    day = str(today() + dt.timedelta(days=1))
                    s.state["special_lesson"]["scheduled"] = day
                    proposal["special_lesson_scheduled"] = day
                    proposal["notes"].append(m.msg("plan.special_scheduled", date=day,
                                                   reasons="; ".join(t["detail"] for t in focus["triggers"])))
        out(proposal, True)
    elif a.action == "create":
        with state_mod.Session(course, order, a.dry_run) as s:
            replaced = bool(s.state["session_plan"]) and s.state["session_plan"]["status"] != "closed"
            state_mod.plan_create(s.state, read_structured(a.source), replace=a.replace)
            plan = s.state["session_plan"]
        if replaced and not a.dry_run:
            events_mod.add(course, {"type": "note", "kind": "replan",
                                    "text": a.reason or "plan create --replace"}, session=_session(a, course),
                           unit_ids=set(order))
        out(plan, True)
    elif a.action == "close":
        with state_mod.Session(course, order, a.dry_run) as s:
            unfinished = state_mod.plan_close(s.state)
        out({"closed": True, "unfinished_steps": unfinished}, True)


def cmd_step(a, course):
    index = units_mod.load_index(course)
    order = units_mod.unit_ids(index)
    with state_mod.Session(course, order, a.dry_run) as s:
        step = state_mod.step_update(s.state, a.n, a.action, a.detail)
        planner.sync_position(course, s.state, index)
        following = state_mod.next_step(s.state)
    out({"step": step, "next_step": following}, True)


def cmd_next(a, course):
    order = _order(course)
    with state_mod.Session(course, order, a.dry_run) as s:
        if a.action == "clear":
            s.state["next_session"] = None
        else:
            index = units_mod.load_index(course)
            if a.source:
                data = read_structured(a.source)
            else:  # computed with the same algorithm as today's plan, for tomorrow
                import datetime as dt
                probe = dict(s.state, session_plan=None)
                target = today() + dt.timedelta(days=1)
                proposal = planner.propose(course, probe, index, events_mod.load(course), target)
                data = {"for": str(target), "steps": proposal["steps"],
                        "assumptions": "; ".join([Messages.for_course(course).msg("next.assumption"),
                                                  *proposal["notes"]])}
            data["computed"] = stamp()
            s.state["next_session"] = data
        result = dict(s.state["next_session"]) if s.state["next_session"] else None
        if a.action == "write" and result is not None:
            # Not stored: whether the closing message may offer to do the next session today.
            result["advance_offer"] = planner.advance_offer(course, s.state, units_mod.load_index(course),
                                                            events_mod.load(course), today())
    out(result, True)


# What the model must do right after reading a key: the correction goes to the learner as a
# message before any recording call (the instruction file: "Feedback first, then the record"). It travels in
# the key's own output because that is the last thing read before grading. (A rule read turns
# earlier was not enough; neither was this alone, so the adapter adds a deterministic guard.)
KEY_NEXT = ("The learner has not been corrected yet. They see only the text of your replies: never this "
            "key, your thinking, or the files you write. A correction drafted in your thinking has NOT been "
            "sent. Your next output must be visible reply text, not a tool call: the correction, item by "
            "item, in a teacher's tone: what they got right, and for each wrong item the expected answer and "
            "why. Only after that text may you write the events and cards files and run `events add` / "
            "`cards add` (no file and no recording command before it); mention the record, if at all, in "
            "one line after the correction.")


def _key_section(text: str, exercise: str) -> str | None:
    """The part of a key file under the heading that names `exercise` (as a whole token), up to the
    next heading of the same or a higher level; None when no heading names it."""
    lines = text.splitlines()
    named = re.compile(rf"^(#+)\s.*(?<![\w.]){re.escape(exercise)}(?![\w])")
    for i, line in enumerate(lines):
        m = named.match(line)
        if m:
            level = len(m.group(1))
            end = next((j for j in range(i + 1, len(lines)) if re.match(rf"^#{{1,{level}}}\s", lines[j])),
                       len(lines))
            return "\n".join(lines[i:end]).strip()
    return None


def unit_key(course: Course, unit_id: str, exercise: str | None = None) -> dict:
    """The answer key of one unit (or of one exercise of it), with what to do next."""
    folder = course.keys / unit_id
    files = sorted(p for p in folder.glob("*") if p.is_file() and p.suffix.lower() in (".md", ".txt")) \
        if folder.is_dir() else []
    if not files:
        raise StudyError(f"no key for unit {unit_id} under keys/{unit_id}/", 2)
    texts = {p.relative_to(course.root).as_posix(): read_text(p) for p in files}
    sections = {f: s for f, t in texts.items() if exercise and (s := _key_section(t, str(exercise)))}
    return {"unit": unit_id, "exercise": exercise, "section_found": bool(sections),
            "key": sections or texts, "next": KEY_NEXT}


def cmd_unit(a, course):
    index = units_mod.load_index(course)
    if a.action == "close":
        result = planner.close_unit(course, today(), allow_cap=a.allow_cap, dry_run=a.dry_run)
        if result.get("closed") and not a.dry_run:
            stats.derive(course, events_mod.effective(events_mod.load(course)))
        out(result, True)
    elif a.action == "show":
        unit_id = a.unit or state_mod.load(course).get("unit_current")
        out(units_mod.get_unit(index, unit_id), a.json, lambda u: dump_yaml(u).rstrip())
    elif a.action == "key":
        unit_id = a.unit or state_mod.load(course).get("unit_current")
        out(unit_key(course, str(unit_id), a.exercise), True)
    elif a.action == "list":
        current = state_mod.load(course).get("unit_current") if course.state.exists() else None
        rows = [{"id": u["id"], "title": u["title"], "extracted": bool(u.get("extracted")),
                 "current": str(u["id"]) == current} for u in index["units"]]
        pending = Messages.for_course(course).msg("unit.list_not_extracted")
        out(rows, a.json, lambda r: "\n".join(
            f"{'>' if x['current'] else ' '} {x['id']}  {x['title']}{'' if x['extracted'] else '  ' + pending}"
            for x in r))


def cmd_units(a, course):
    if a.action == "draft":
        from . import inventory
        inv = read_structured(a.inventory) if a.inventory else inventory.scan(a.material)
        draft = units_mod.draft_from_inventory(inv)
        text = dump_yaml(draft)
        if a.out:
            atomic_write(a.out, text)
            print(f"draft index with {len(draft['units'])} unit(s) written to {a.out}")
        else:
            print(text)
        return
    course = find_course(a.course)  # only `draft` works without a course
    course.checked_config()
    index = units_mod.load_index(course)
    if a.action == "merge":
        merged, report = units_mod.merge_index(index, units_mod.load_proposal(a.proposal), prune=a.prune)
        if not a.dry_run:
            units_mod.save_index(course, merged)
        out({"report": report, "units": len(merged["units"]), "written": not a.dry_run}, True)
    elif a.action == "set":
        units_mod.set_value(index, a.unit, a.path, _value(a.value), segment=a.segment)
        units_mod.save_index(course, index)
        print(f"unit {a.unit}: {a.path} = {a.value}")
    elif a.action == "anchor":
        units_mod.add_anchor(index, a.material, a.printed, a.pdf)
        units_mod.save_index(course, index)
        print(f"{a.material}: printed {a.printed} = PDF {a.pdf} (verified anchor saved)")
    elif a.action == "page":
        out(units_mod.resolve_page(index, a.material, a.printed), True)
    elif a.action == "validate":
        problems = units_mod.validate_index(index)
        out({"ok": not problems, "problems": problems}, True)
        return 0 if not problems else 3


def cmd_events(a, course):
    order = set(_order(course))
    if a.action == "add":
        unit = a.unit or (state_mod.load(course).get("unit_current") if course.state.exists() else None)
        added = events_mod.add(course, read_structured(a.source), session=_session(a, course), unit=unit,
                               unit_ids=order, dry_run=a.dry_run)
        out({"written": not a.dry_run, "ids": [e["id"] for e in added],
             "cards": [e["card"] for e in added if e["type"] == "card"]}, True)
    elif a.action == "query":
        events = events_mod.load(course)
        if not a.raw:
            events = events_mod.effective(events)
        found = events_mod.query(events, type_=a.type, unit=a.unit, tag=a.tag, source=a.source_name,
                                 session=a.session, last=a.last)
        for e in found:
            print(json.dumps({k: v for k, v in e.items() if k != "_line"}, ensure_ascii=False))
    elif a.action == "validate":
        problems = events_mod.validate_log(course, order)
        out({"ok": not problems, "problems": problems}, True)
        return 0 if not problems else 3


def cmd_note(a, course):
    added = events_mod.add(course, {"type": "note", "kind": a.kind, "text": a.text}, session=_session(a, course),
                           unit_ids=set(_order(course)))
    print(f"noted ({added[0]['id']})")


def cmd_cards(a, course):
    order = set(_order(course))
    srs = course.method["srs"]
    raw = events_mod.load(course)
    eff = events_mod.effective(raw)
    deck = cards_mod.replay(eff, srs)
    if a.action == "due":
        due = cards_mod.due(deck, today(), srs["review_cap_per_day"])
        view = {"today": [{k: c[k] for k in ("card", "prompt", "origin", "tags", "due", "leech")}
                          for c in due["today"]],
                "overflow": [c["card"] for c in due["overflow"]], "cap": due["cap"],
                "reviewed_today": due["reviewed_today"],
                "deferred": [c["card"] for c in due["deferred"]],
                "conflicts": due["conflicts"],
                "note": "answers are not listed here: fetch one with `cards answer ID` only after the learner replies. "
                        "Take the cards in the order given: it is arranged so that no card shows the answer of a "
                        "card still to come. `deferred` cards share their answer with a card of today's batch (or "
                        "one already reviewed today): they wait for tomorrow so that one does not give the other "
                        "away. A `mutual` conflict (each card shows the other's answer) should be rewritten: tell "
                        "the learner in one line and propose another sentence for one of the two"}
        out(view, True)
    elif a.action == "answer":
        if a.card not in deck:
            raise StudyError(f"unknown card {a.card}", 2)
        out({"card": a.card, "answer": deck[a.card]["answer"]}, True)
    elif a.action == "review":
        if a.card not in deck:
            raise StudyError(f"unknown card {a.card}", 2)
        events_mod.add(course, {"type": "review", "card": a.card, "result": a.result}, session=_session(a, course),
                       unit_ids=order)
        deck = cards_mod.replay(events_mod.effective(events_mod.load(course)), srs)
        c = deck[a.card]
        out({"card": a.card, "result": a.result, "next": "retired" if c["retired"] else c["due"],
             "leech": c["leech"]}, True)
    elif a.action == "add":
        candidates = read_structured(a.source)
        if isinstance(candidates, dict):
            candidates = [candidates]
        existing = {(c["prompt"], c["answer"]) for c in deck.values()}
        fresh = [c for c in candidates if (c.get("prompt"), c.get("answer")) not in existing]
        accepted, skipped = cards_mod.select_new(fresh, cards_mod.created_on(raw, today()), srs["new_cap_per_day"])
        unit = state_mod.load(course).get("unit_current") if course.state.exists() else None
        added = events_mod.add(course, [{"type": "card", **c} for c in accepted], unit=unit,
                               session=_session(a, course), unit_ids=order) if accepted else []
        active = [c for c in deck.values() if not c["retired"]]
        checks = {}
        for e in added:
            found = cards_mod.creation_checks(e, active)
            if any(found.values()):
                checks[e["card"]] = found
            active.append(e)
        result = {"created": [e["card"] for e in added], "duplicates": len(candidates) - len(fresh),
                  "skipped_by_daily_cap": len(skipped), "cap": srs["new_cap_per_day"]}
        if checks:   # the checklist points a script can check: shown answers and shared answers
            result["conflicts"] = checks
        out(result, True)
    elif a.action == "list":
        out(sorted(deck.values(), key=lambda c: c["card"]), True)


def cmd_stats(a, course):
    index = units_mod.load_index(course)
    order = units_mod.unit_ids(index)
    eff = events_mod.effective(events_mod.load(course))
    state = state_mod.load(course)
    m = Messages.for_course(course)
    if a.action == "report" and a.day is not None:
        result = stats.day_report(course, eff, _day(a.day), unit=a.unit, m=m)

        def human_day(o):
            lines = [m.msg("report.day_title", date=o["day"])]
            for c in o["criteria"]:
                mark = m.msg("verdict.pass") if c["passed"] else m.msg("verdict.fail")
                lines.append(f"- {m.term('unit')} {c['unit']}, {c['label']} [{c['id']}]: {mark}; {c['detail']}")
            lines.append(m.msg("report.day_total", score=o["total"]["detail"]))
            return "\n".join(lines)
        out(result, a.json, human_day)
    elif a.action == "report":
        unit = a.unit or state.get("unit_current")
        criteria = stats.unit_criteria(course, eff, unit, m) if unit else []
        result = {"unit": unit, "criteria": criteria, "verdict": stats.unit_verdict(criteria),
                  "tag_counts": dict(stats.tag_counts(eff, [unit] if unit else order))}

        def human(o):
            lines = [m.msg("report.title", unit_term=m.term("unit"), unit=o["unit"])]
            for c in o["criteria"]:
                mark = {True: m.msg("verdict.pass"), False: m.msg("verdict.fail"),
                        None: m.msg("verdict.no_data")}[c["passed"]]
                lines.append(f"- {c['label']} [{c['id']}]: {mark}; {c['detail']}"
                             + ("" if c["blocking"] else " " + m.msg("report.informative")))
            if o["tag_counts"]:
                lines.append(m.msg("report.tags", tags=", ".join(f"{k} x{v}"
                                                                for k, v in sorted(o["tag_counts"].items()))))
            return "\n".join(lines)
        out(result, a.json, human)
    elif a.action == "focus":
        out(stats.triggers(course, eff, order, state, today(), m), True)
    elif a.action == "calibration":
        out(stats.calibration(eff), True)


def cmd_derive(a, course):
    views = stats.derive(course, events_mod.effective(events_mod.load(course)))
    print("regenerated: " + ", ".join(sorted(views)))


def cmd_locale(a, course):
    if a.action == "validate":
        cfg = None
        if a.config:
            from .config import normalize_config
            cfg = normalize_config(load_yaml(a.config))
        elif not a.file or a.course:
            target = find_course(a.course)
            cfg = target.config
            course = target
        if a.file:
            if cfg is None:  # a locale file alone: complete by itself, no course to check labels against
                data = read_structured(a.file)
                found, warned = locale_mod.validate_catalog(data, kind="course")
                seed, language = None, (data or {}).get("language") if isinstance(data, dict) else None
            else:
                data, found, warned, seed = locale_mod.build_course_locale(cfg, read_structured(a.file))
                language = data.get("language")
        else:
            data = load_yaml(course.locale_path) if course.locale_path.exists() else None
            if data is None:
                raise StudyError("this course has no locale.yaml (generated before locales existed); "
                                 "create one with the kit's `study.py scaffold set-language`", 2)
            found, warned = locale_mod.validate_catalog(data, kind="course", config=cfg)
            seed, language = None, data.get("language")
        result = {"ok": not found, "language": language, "seed_catalog": seed, "problems": found,
                  "warnings": warned}
        if not found and isinstance(data, dict):
            result["samples"] = Messages(data, cfg).samples()
        out(result, a.json, lambda o: ("OK: the locale is complete." if o["ok"] else
                                       "PROBLEMS:\n- " + "\n- ".join(o["problems"]))
            + "".join(f"\nwarning: {w}" for w in o["warnings"])
            + "".join(f"\nsample: {x}" for x in o.get("samples", [])))
        return 0 if not found else 3
    course = find_course(a.course)
    course.checked_config()
    m = Messages.for_course(course)
    if a.action == "show":
        if a.key:
            if a.key not in locale_mod.KEYS:
                raise StudyError(f"unknown message key {a.key!r}", 2)
            print(m.msg(a.key))
            return 0
        data = {"language": m.language, "legacy": m.legacy, "missing_keys": m.missing,
                "terms": {r: {"singular": m.term(r), "plural": m.term(r, True)} for r in locale_mod.TERM_ROLES},
                "criteria": {c["id"]: m.criterion_label(c) for c in course.method["criteria"]},
                "protocol": {f"{ph}.{s['id']}": m.step_label(ph, s) for ph in ("daily", "study", "close")
                             for s in course.method["protocol"].get(ph) or []},
                "glossary": m.glossary(), "triggers": m.triggers(course.config.get("triggers") or {})}
        out(data, True)
    elif a.action == "merge":
        if not course.locale_path.exists():
            raise StudyError("this course has no locale.yaml yet: create it with the kit's "
                             "`study.py scaffold set-language`", 2)
        current = load_yaml(course.locale_path)
        patch = read_structured(a.source)
        if not isinstance(patch, dict):
            raise StudyError("the --from file must be a mapping with some of: messages, labels, glossary, triggers")
        if patch.get("language") and locale_mod.normalize_tag(patch["language"]) != current.get("language"):
            raise StudyError("a merge cannot change the language: use the kit's `study.py scaffold set-language`", 1)
        merged = locale_mod._deep_merge(current, {k: v for k, v in patch.items() if k != "language"})
        found, warned = locale_mod.validate_catalog(merged, kind="course", config=course.config)
        if found:
            raise StudyError("locale.yaml not changed:\n  - " + "\n  - ".join(found), 3)
        if not a.dry_run:
            atomic_write(course.locale_path, locale_mod.LOCALE_HEADER + dump_yaml(merged))
            stats.derive(course, events_mod.effective(events_mod.load(course)))
        out({"written": not a.dry_run, "warnings": warned,
             "next": "re-render the skills and instructions with the kit's `study.py scaffold render` "
                     "if triggers, labels or the glossary changed"}, True)


def cmd_incident(a, course):
    if a.action == "add":
        out(maintenance.add_incident(course, read_structured(a.source), _session(a, course)), True)
    elif a.action == "none":
        out(maintenance.no_incidents(course, _session(a, course)), True)
    elif a.action == "list":
        items = maintenance.incidents(course) if a.all else maintenance.open_incidents(course)
        out(items, True)
    elif a.action == "resolve":
        out(maintenance.resolve_incident(course, a.ref, a.resolution, a.history_id), True)


def cmd_fix(a, course):
    if a.action == "add":
        out(maintenance.add_history(course, read_structured(a.source)), True)
    elif a.action == "list":
        out(maintenance.history(course), True)
    elif a.action == "render":
        maintenance.render_history(course)
        print("history view regenerated")


def cmd_inventory(a, course):
    from . import inventory
    inv = inventory.scan(a.material, probe_pdfs=not a.no_probe, exclude=a.exclude)
    text = json.dumps(inv, ensure_ascii=False, indent=2)
    if a.out:
        atomic_write(a.out, text + "\n")
        summary = {k: inv[k] for k in ("root", "material_type", "material_type_reasons", "counts",
                                       "keys_detected", "scanned_or_ocr", "warnings", "suggested_modules",
                                       "skipped_course_folders")}
        summary["written_to"] = a.out
        out(summary, True)
    else:
        print(text)


def cmd_pdf(a, course):
    from . import pdf
    if a.action == "probe":
        out(pdf.probe(a.file), True)
    elif a.action == "pages":
        target = Path(a.out) if a.out else tmp_dir(None, "pages", Path(a.file).stem[:40])
        for path in pdf.render_pages(a.file, a.first, a.last, target, dpi=a.dpi):
            print(path)
    elif a.action == "text":
        pages = pdf.extract_text(a.file, a.first, a.last)
        text = "".join(f"\n===== PDF page {n} (text layer: locate only, verify quotes on the image) =====\n{t}\n"
                       for n, t in pages.items())
        if a.out:
            atomic_write(a.out, text)
            print(a.out)
        else:
            print(text)


def cmd_subs(a, course):
    from . import subs
    cues = subs.parse(read_text(a.file))
    text = subs.to_markdown(cues, a.title)
    if a.out:
        atomic_write(a.out, text)
        print(f"{len(cues)} cue(s) -> {a.out}")
    else:
        print(text)


def _media_folder(target) -> Path:
    """The scratch folder of the course's media pages and status (outside the course folder)."""
    return tmp_dir(target, "media")


def _media_labels(m: Messages) -> dict:
    """The player's strings in the learner's language, as templates (the page fills them)."""
    from . import media
    return {key: m.msg(key) for key in media.DEFAULT_LABELS}


def cmd_media(a, course):
    from . import media
    target, m = _media_context(a)
    folder = _media_folder(target)
    try:
        if a.action == "play":
            items = media.load_list(a.list) if a.list else [{"file": f} for f in a.files]
            if len(items) == 1 and (a.start or a.end):
                items[0].update(start=a.start, end=a.end)
            elif a.start or a.end:
                raise media.MediaError("--start and --end go with one file; give a list's segments in --list")
            result = media.play(items, folder, a.mode, a.bare, a.loop, a.speed, _media_labels(m), m.language,
                                a.wait, use_server=not a.no_server)
        elif a.action == "pdf":
            viewer = (target.config.get("media") or {}).get("pdf_viewer") if target is not None else None
            result = media.open_pdf(a.file, a.page, folder, viewer, _media_labels(m), m.language)
        elif a.action == "page-image":
            result = media.page_image(a.file, a.page, a.out or folder / f"page-{a.page}.png", a.dpi)
        else:
            result = media.status(folder)
    except media.MediaError as e:
        raise StudyError(str(e), e.code) from e
    out(result, True)


def _media_context(a):
    """The course (if any) and its learner-facing strings; English outside a course."""
    try:
        target = find_course(a.course)
        return target, Messages.for_course(target)
    except StudyError:
        return None, Messages()


def cmd_audio(a, course):
    from . import audio
    script = str(Path(__file__).resolve().parents[1] / "study.py")
    target, m = _media_context(a)
    if a.window and a.prefer == "browser":   # the browser player: media.py
        from . import media
        try:
            result = media.play([{"file": a.file, "start": a.start, "end": a.end}], _media_folder(target),
                                loop=a.loop, speed=a.speed, labels=_media_labels(m), language=m.language)
        except media.MediaError as e:
            raise StudyError(str(e), e.code) from e
        out(result, True)
    elif a.window:
        backend = audio.play_in_console_window(script, a.file, a.start, a.end, a.speed, loop=a.loop,
                                               course=str(target.root) if target is not None else None)
        print(f"played with: {backend}")
    else:
        backend = audio.play(a.file, a.start, a.end, a.speed, interactive=not a.no_controls, loop=a.loop, m=m)
        print(f"played with: {backend}")


def cmd_scaffold(a, course):
    from . import scaffold
    if a.action == "draft-config":
        cfg = scaffold.draft_config(a.id, a.title, a.language, [m for m in (a.modules or "").split(",") if m],
                                    a.material, a.adapter, learner_name=a.learner,
                                    material_language=a.material_language, target_language=a.target_language)
        text = scaffold.CONFIG_HEADER + dump_yaml(cfg)
        if a.out:
            atomic_write(a.out, text)
            print(f"draft course.yaml written to {a.out}")
        else:
            print(text)
    elif a.action == "new":
        out(scaffold.new_course(a.config, a.guide, a.index, a.dest, dry_run=a.dry_run, locale_path=a.locale), True)
    elif a.action == "upgrade-tools":
        out(scaffold.upgrade_tools(a.dest), True)
    elif a.action == "render":
        out(scaffold.render_adapter(a.dest), True)
    elif a.action == "set-kit":
        out(scaffold.set_kit(a.dest, a.kit), True)
    elif a.action == "set-language":
        out(scaffold.set_language(a.dest, a.language, a.locale, dry_run=a.dry_run), True)


# --------------------------------------------------------------------------- parser

NEEDS_COURSE = {"brief", "check", "state", "plan", "step", "next", "unit", "events", "note", "cards", "stats",
                "derive", "incident", "fix"}


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--course", help="course folder (default: nearest folder with course.yaml)")
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument("--dry-run", action="store_true", help="validate and show, write nothing")
    p = argparse.ArgumentParser(prog="study.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, help_, parent=sub):
        return parent.add_parser(name, help=help_, parents=[common])

    def group(name, help_):
        g = sub.add_parser(name, help=help_)
        return g.add_subparsers(dest="action", required=True)

    add("now", "real local date, time and weekday (never compute the weekday by hand)")
    add("brief", "everything a session needs to start, read-only, as JSON")
    add("check", "validate course.yaml, the index, the state, the event log and sync conflicts")
    x = add("doctor", "what is installed, what is missing and the one command that fixes it")
    x.add_argument("--extras", help="comma-separated extras (default: the course's `requires`)")
    x = add("setup", "create the shared environment and install the needed extras")
    x.add_argument("--extras")
    x.add_argument("--upgrade", action="store_true")

    g = group("state", "the learner's position (state.yaml)")
    x = add("init", "create state.yaml", g)
    x.add_argument("--unit")
    x.add_argument("--force", action="store_true")
    add("show", "print the state", g)
    x = add("set", "set a scalar field", g)
    x.add_argument("path")
    x.add_argument("value")
    x = add("list-add", "append an item to a list field", g)
    x.add_argument("path")
    x.add_argument("--from", dest="source", required=True)
    x = add("list-remove", "remove the item matching FIELD=VALUE", g)
    x.add_argument("path")
    x.add_argument("selector")

    g = group("plan", "today's session plan (a contract)")
    x = add("propose", "compute today's plan deterministically; --write stores it", g)
    x.add_argument("--write", action="store_true")
    x = add("create", "store a plan given as JSON/YAML", g)
    x.add_argument("--from", dest="source", required=True)
    x.add_argument("--replace", action="store_true", help="explicit re-plan of an open plan (recorded)")
    x.add_argument("--reason")
    add("close", "close the plan", g)

    x = add("step", "start / finish / leave partial / skip a plan step")
    x.add_argument("action", choices=["start", "done", "partial", "skip"])
    x.add_argument("n", type=int)
    x.add_argument("--detail")

    g = group("next", "the next session, computed at closing time")
    x = add("write", "compute and store it (or store the one given with --from)", g)
    x.add_argument("--from", dest="source")
    add("clear", "forget it", g)

    g = group("unit", "units: show, list, close, key")
    x = add("close", "close the current unit if its criteria pass", g)
    x.add_argument("--allow-cap", action="store_true", help="close by time cap even if criteria are missing")
    x = add("show", "one unit of the index (default: the current one)", g)
    x.add_argument("unit", nargs="?")
    x = add("key", "the answer key of a unit, or of one exercise with --exercise (only after the learner "
                   "answered), and what to do next", g)
    x.add_argument("unit", nargs="?")
    x.add_argument("--exercise")
    add("list", "all units", g)

    g = group("units", "the unit index (sources/units.yaml)")
    x = add("draft", "draft an index from an inventory or a material folder", g)
    x.add_argument("--inventory")
    x.add_argument("--material")
    x.add_argument("--out")
    x = add("merge", "merge a proposed index, preserving verified and hand-edited data", g)
    x.add_argument("--proposal", required=True)
    x.add_argument("--prune", action="store_true")
    x = add("set", "set a field of a unit, or of one of its segments with --segment", g)
    x.add_argument("unit")
    x.add_argument("path")
    x.add_argument("value")
    x.add_argument("--segment", help="segment id: the field is set on that segment")
    x = add("anchor", "save a verified printed-page = PDF-page anchor", g)
    x.add_argument("material")
    x.add_argument("printed", type=int)
    x.add_argument("pdf", type=int)
    x = add("page", "printed page -> PDF page through the anchors", g)
    x.add_argument("material")
    x.add_argument("printed", type=int)
    add("validate", "check the index", g)

    g = group("events", "the append-only event log")
    x = add("add", "validate and append one event or a list", g)
    x.add_argument("--from", dest="source", required=True)
    x.add_argument("--session")
    x.add_argument("--unit")
    x = add("query", "filter events (effective view unless --raw)", g)
    x.add_argument("--type")
    x.add_argument("--unit")
    x.add_argument("--tag")
    x.add_argument("--source", dest="source_name")
    x.add_argument("--session")
    x.add_argument("--last", type=int)
    x.add_argument("--raw", action="store_true")
    add("validate", "check the whole log", g)

    x = add("note", "add a journal line (the journal is a view of the log)")
    x.add_argument("kind", choices=events_mod.NOTE_KINDS)
    x.add_argument("text")
    x.add_argument("--session")

    g = group("cards", "spaced repetition of failures")
    add("due", "today's cards, without answers", g)
    x = add("answer", "the answer of one card (after the learner replied)", g)
    x.add_argument("card")
    x = add("review", "record a review result", g)
    x.add_argument("card")
    x.add_argument("result", choices=events_mod.REVIEW_RESULTS)
    x = add("add", "create cards from failures (daily cap enforced, severe first)", g)
    x.add_argument("--from", dest="source", required=True)
    add("list", "every card with its schedule", g)

    g = group("stats", "numbers computed from the log")
    x = add("report", "criteria and tags of a unit; with --day, the scores of one study day", g)
    x.add_argument("--unit")
    x.add_argument("--day", nargs="?", const="today",
                   help="YYYY-MM-DD or today (the default with a bare --day): every session of that day, "
                        "voids and amendments applied, with a day total")
    add("focus", "special-lesson triggers and foci", g)
    add("calibration", "median real vs estimated minutes per step kind", g)

    add("derive", "regenerate the Markdown views under progress/")

    g = group("locale", "the learner-language strings of a course (locale.yaml)")
    x = add("validate", "check a course's locale.yaml, or a --locale file (with --config: against that course)", g)
    x.add_argument("--file", help="a locale file to check, completed by the kit's catalog for its language")
    x.add_argument("--config", help="the course.yaml the file is meant for (labels and language are checked)")
    x = add("show", "the effective strings of the course (or one message with --key)", g)
    x.add_argument("--key")
    x = add("merge", "merge a partial locale file into the course's locale.yaml (validated)", g)
    x.add_argument("--from", dest="source", required=True)

    g = group("incident", "report problems to the maintenance session")
    x = add("add", "file an incident with evidence", g)
    x.add_argument("--from", dest="source", required=True)
    x.add_argument("--session")
    x = add("none", "record that the session closed with no incidents", g)
    x.add_argument("--session")
    x = add("list", "open incidents (--all for everything)", g)
    x.add_argument("--all", action="store_true")
    x = add("resolve", "mark an incident resolved (maintenance session only)", g)
    x.add_argument("ref")
    x.add_argument("--resolution", required=True)
    x.add_argument("--history-id")

    g = group("fix", "maintenance history (maintenance session only)")
    x = add("add", "append a history entry", g)
    x.add_argument("--from", dest="source", required=True)
    add("list", "history entries", g)
    add("render", "regenerate the history view", g)

    g = group("inventory", "inspect a material folder")
    x = add("scan", "classify every file and guess the material type", g)
    x.add_argument("material")
    x.add_argument("--out")
    x.add_argument("--no-probe", action="store_true", help="do not open PDFs")
    x.add_argument("--exclude", action="append", default=[], metavar="REL",
                   help="a subfolder to leave out (repeatable); nested course folders are always left out")

    g = group("pdf", "PDF probe, page images, text layer")
    x = add("probe", "pages, outline, kind of text layer", g)
    x.add_argument("file")
    x = add("pages", "render PDF pages as images (1-based PDF page numbers)", g)
    x.add_argument("file")
    x.add_argument("first", type=int)
    x.add_argument("last", type=int)
    x.add_argument("--out")
    x.add_argument("--dpi", type=int, default=120)
    x = add("text", "text layer of a page range, for locating only", g)
    x.add_argument("file")
    x.add_argument("first", type=int)
    x.add_argument("last", type=int)
    x.add_argument("--out")

    g = group("subs", "subtitles")
    x = add("clean", ".srt/.vtt -> timestamped Markdown transcript", g)
    x.add_argument("file")
    x.add_argument("--out")
    x.add_argument("--title")

    g = group("audio", "audio player: a segment with visible controls (browser page or console)")
    x = add("play", "play a file or a segment", g)
    x.add_argument("file")
    x.add_argument("--start", type=float)
    x.add_argument("--end", type=float)
    x.add_argument("--speed", type=float, default=1.0)
    x.add_argument("--loop", action="store_true", help="start again at the end of the segment")
    x.add_argument("--window", action="store_true",
                   help="open the player apart from the session: the browser player (`media play`)")
    x.add_argument("--prefer", choices=["browser", "console"], default="browser",
                   help="with --window: the console player in its own window instead (Windows, extra audio)")
    x.add_argument("--no-controls", action="store_true", help="play to the end without reading the keyboard")

    g = group("media", "audio in the browser (segments, numbered lists, confirmation), PDF pages, page images")
    x = add("play", "play audio in the browser and report whether it started", g)
    x.add_argument("files", nargs="*")
    x.add_argument("--list", help="a playlist: JSON [{file, start, end, label}] or one file per line")
    x.add_argument("--start", help="seconds or m:ss (one file only)")
    x.add_argument("--end", help="seconds or m:ss; omit it to play to the end of the track")
    x.add_argument("--mode", choices=["practice", "listen"], default="practice",
                   help="practice: each item stops at its end; listen: straight through at normal speed")
    x.add_argument("--bare", action="store_true", help="only the player and item numbers: no names or titles")
    x.add_argument("--loop", action="store_true")
    x.add_argument("--speed", type=float, default=1.0)
    x.add_argument("--wait", type=float, default=8.0, help="seconds to wait for the browser's confirmation")
    x.add_argument("--no-server", action="store_true", help="a local page only; its start cannot be confirmed")
    x = add("pdf", "show a PDF page: the course's viewer (media.pdf_viewer), else the browser, else an image", g)
    x.add_argument("file")
    x.add_argument("--page", type=int, required=True)
    x = add("page-image", "render one PDF page to a PNG, to read it as an image (extra pdf)", g)
    x.add_argument("file")
    x.add_argument("--page", type=int, required=True)
    x.add_argument("--out", help="the PNG to write (default: the scratch folder)")
    x.add_argument("--dpi", type=int, default=150)
    add("status", "whether the learner's browser loaded and started the last `media play`", g)

    g = group("scaffold", "generate a course (run from the kit, not from a course)")
    x = add("draft-config", "a complete course.yaml from core and module defaults", g)
    x.add_argument("--id", required=True)
    x.add_argument("--title", required=True)
    x.add_argument("--language", required=True,
                   help="the language the learner chose to learn in, as a BCP-47 tag (es-AR, pt-BR, ja, ...)")
    x.add_argument("--material-language", help="BCP-47 tag of the material's language (omit when mixed)")
    x.add_argument("--target-language", help="languages module: the language being learned, BCP-47")
    x.add_argument("--learner", default=None)
    x.add_argument("--modules", default="")
    x.add_argument("--material", required=True)
    x.add_argument("--adapter", default="claude")
    x.add_argument("--out")
    x = add("new", "create the course folder from an approved config, guide and index", g)
    x.add_argument("--config", required=True)
    x.add_argument("--guide", required=True)
    x.add_argument("--index", required=True)
    x.add_argument("--dest", required=True)
    x.add_argument("--locale", help="locale file: required when the kit has no catalog for the language")
    x = add("upgrade-tools", "refresh a course's copy of the tools", g)
    x.add_argument("--dest", required=True)
    x = add("render", "re-render a course's adapter files (skills, instructions) from the templates", g)
    x.add_argument("--dest", required=True)
    x = add("set-kit", "record where the kit is now (it moved): course.yaml kit_root, skills re-rendered", g)
    x.add_argument("--dest", required=True)
    x.add_argument("--kit", required=True, help="the kit folder (the one holding core/study.py)")
    x = add("set-language", "change the language the learner studies in (never touches the log or the guide)", g)
    x.add_argument("--dest", required=True)
    x.add_argument("--language", required=True, help="BCP-47 tag, e.g. pt-BR")
    x.add_argument("--locale", help="locale file: required when the kit has no catalog for the language")
    return p


# Commands that honour --dry-run (validate and show, write nothing). Every other command rejects the
# flag instead of silently writing: a dry run that writes is worse than no dry run at all.
# (None = every action of the command.) tests/test_dry_run.py checks both halves of this contract.
DRY_RUN_SUPPORTED = {
    ("state", "set"), ("state", "list-add"), ("state", "list-remove"),
    ("plan", "create"), ("plan", "close"),
    ("step", None), ("next", None),
    ("unit", "close"), ("units", "merge"), ("events", "add"),
    ("scaffold", "new"), ("scaffold", "set-language"), ("locale", "merge"),
}


def dry_run_supported(command: str, action: str | None) -> bool:
    return (command, None) in DRY_RUN_SUPPORTED or (command, action) in DRY_RUN_SUPPORTED


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.dry_run:
        action = getattr(args, "action", None) if args.command != "step" else None
        if not dry_run_supported(args.command, action):
            name = f"{args.command} {action}" if action else args.command
            raise StudyError(f"`{name}` does not support --dry-run; nothing was done. "
                             f"Run it without the flag, or use a read-only command to inspect.", 1)
    course = find_course(args.course) if args.command in NEEDS_COURSE else None
    if course is not None and args.command != "check":
        course.checked_config()
    handler = globals()["cmd_" + args.command.replace("-", "_")]
    code = handler(args, course) or 0
    if not code and not args.dry_run and course is not None and             (args.command, getattr(args, "action", None)) in REFRESHES_VIEWS:
        # The readable views follow the log at once: a note written after the closing `derive`
        # must not leave them stale (found by the end-to-end test).
        stats.derive(course, events_mod.effective(events_mod.load(course)))
    return code


# Commands that append to the event log; the views under progress/ are re-derived after them.
REFRESHES_VIEWS = {("note", None), ("events", "add"), ("cards", "add"), ("cards", "review")}
