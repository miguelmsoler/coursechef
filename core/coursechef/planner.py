"""Deterministic session planning, the daily brief and unit closing.

Same state + same log + same date -> same plan. The plan is a contract: it is
written to state.yaml, followed step by step and only changed by an explicit,
recorded re-plan. The model's judgment is spent on teaching, not on deciding
what comes next or on arithmetic.
"""
from __future__ import annotations

import copy
import datetime as dt
import math

from . import cards as cards_mod
from . import deps
from . import events as events_mod
from . import state as state_mod
from . import stats
from . import units as units_mod
from .config import Course
from .io import StudyError, find_conflicts, scratch_dir, stamp
from .locale import KEYS, Messages

RETRY_AFTER_DAYS = 1   # the single retry of a failed criterion happens in another session: the next day


def protocol_keys(course: Course, unit: dict) -> list[dict]:
    """Every protocol step of a unit, in order: study steps per segment, then close steps."""
    protocol = course.method["protocol"]
    segments = unit.get("segments") or [{"id": "-", "title": None}]
    out = []
    for seg in segments:
        for step in protocol.get("study") or []:
            out.append({"key": f"study/{seg['id']}/{step['id']}", "phase": "study", "segment": str(seg["id"]),
                        "segment_title": seg.get("title"), "step": step})
    for step in protocol.get("close") or []:
        out.append({"key": f"close/-/{step['id']}", "phase": "close", "segment": None,
                    "segment_title": None, "step": step})
    return out


def remaining(course: Course, state: dict, index: dict) -> list[dict]:
    if not state.get("unit_current"):
        return []
    unit = units_mod.get_unit(index, state["unit_current"])
    done = set(state.get("protocol_done") or [])
    return [k for k in protocol_keys(course, unit) if k["key"] not in done]


def sync_position(course: Course, state: dict, index: dict) -> None:
    """Derive phase and segment from what is left of the protocol."""
    if not state.get("unit_current") or state.get("phase") in ("review", "done"):
        return
    left = remaining(course, state, index)
    if not left:
        state["phase"], state["segment_current"] = "close", None
        return
    state["phase"] = left[0]["phase"]
    state["segment_current"] = left[0]["segment"] if left[0]["segment"] not in (None, "-") else None


def _describe(m: Messages, unit: dict, item: dict) -> str:
    common = {"unit_term": m.term("unit"), "unit": unit["id"], "unit_title": unit["title"],
              "label": m.step_label(item["phase"], item["step"])}
    if item["segment"] not in (None, "-"):
        common.update(segment_term=m.term("segment"), segment=item["segment"])
        if item["segment_title"]:
            return m.msg("plan.step_segment_titled", segment_title=item["segment_title"], **common)
        return m.msg("plan.step_segment", **common)
    if item["phase"] == "close":
        return m.msg("plan.step_close", **common)
    return m.msg("plan.step", **common)


def propose(course: Course, state: dict, index: dict, events: list[dict], today: dt.date) -> dict:
    """The plan for today. If a plan is still open it is returned untouched (resume)."""
    plan = state.get("session_plan")
    if plan and plan.get("status") != "closed":
        return {"resume": True, "plan": plan, "next": state_mod.next_step(state)}
    m = Messages.for_course(course)
    method = course.method
    lo, hi = method["session_minutes"]["min"], method["session_minutes"]["max"]
    steps: list[dict] = []
    notes: list[str] = []

    def add(what, minutes, kind, ref=None):
        step = {"n": len(steps) + 1, "what": what, "min": minutes, "kind": kind}
        if ref:
            step["ref"] = ref
        steps.append(step)

    def total():
        return sum(s["min"] for s in steps)

    effective = events_mod.effective(events)
    deck = cards_mod.replay(effective, method["srs"])
    due = cards_mod.due(deck, today, method["srs"]["review_cap_per_day"])
    if due["today"]:
        ids = ", ".join(c["card"] for c in due["today"])
        add(m.msg("plan.review_cards", n=len(due["today"]), ids=ids), max(3, math.ceil(len(due["today"]))), "cards")
    if due["overflow"]:
        notes.append(m.msg("plan.cards_overflow", n=len(due["overflow"]), cap=due["cap"]))
    if due["deferred"]:
        notes.append(m.msg("plan.cards_deferred", n=len(due["deferred"]),
                           ids=", ".join(c["card"] for c in due["deferred"])))
    for item in state.get("review_queue") or []:
        if item["date"] <= str(today):
            kind = m.msg(f"review_kind.{item['kind']}") if f"review_kind.{item['kind']}" in KEYS else item["kind"]
            add(m.msg("plan.revisit", unit_term=m.term("unit"), unit=item["unit"], kind=kind), 5, "review",
                {"revisit": str(item["unit"]), "date": str(item["date"])})
    for item in state.get("criteria_pending") or []:
        if str(item.get("unit", state.get("unit_current"))) == str(state.get("unit_current")) \
                and str(item["retry"]) <= str(today):
            crit = next((c for c in method["criteria"] if c["id"] == item["criterion"]), None)
            add(m.msg("plan.criterion_retry", unit_term=m.term("unit"), unit=state.get("unit_current"),
                      label=m.criterion_label(crit) if crit else item["criterion"]),
                10, "review", {"retry": item["criterion"]})
    # Daily steps happen once a day: a later session of the same day (a plan of today was already
    # closed) leaves them out.
    for step in [] if state_mod.second_session(state, str(today)) else method["protocol"].get("daily") or []:
        add(m.step_label("daily", step), step["minutes"], "daily", {"key": f"daily/-/{step['id']}"})

    scheduled = (state.get("special_lesson") or {}).get("scheduled")
    if scheduled and scheduled <= str(today):
        add(m.msg("plan.special_lesson"), max(lo - total(), 20), "special_lesson")
    elif state.get("unit_current") and state.get("phase") in ("study", "close"):
        unit = units_mod.get_unit(index, state["unit_current"])
        left = remaining(course, state, index)
        added = 0
        for item in left:
            minutes = item["step"]["minutes"]
            if added and total() + minutes > hi:
                break
            add(_describe(m, unit, item), minutes, "protocol",
                {"key": item["key"], "step": item["key"], "mode": item["step"].get("mode", "chat")})
            added += 1
            if total() >= lo:
                break
        if not left:
            notes.append(m.msg("plan.all_done", unit_term=m.term("unit")))
        if not unit.get("extracted"):
            notes.append(m.msg("plan.not_extracted", unit_term=m.term("unit"), unit=unit["id"]))
    elif state.get("phase") == "done":
        notes.append(m.msg("plan.course_done"))
    return {"resume": False, "date": str(today), "est_min": total(), "steps": steps, "notes": notes,
            "fill_rule": m.msg("plan.fill_rule", min=lo, max=hi)}


def brief(course: Course, today: dt.date) -> dict:
    """Everything a session needs to start, in one read-only call."""
    cfg = course.checked_config()
    index = units_mod.load_index(course)
    order = units_mod.unit_ids(index)
    state = state_mod.load(course)
    raw = events_mod.load(course)
    eff = events_mod.effective(raw)
    deck = cards_mod.replay(eff, course.method["srs"])
    due = cards_mod.due(deck, today, course.method["srs"]["review_cap_per_day"])
    m = Messages.for_course(course)
    unit = None
    criteria = []
    if state.get("unit_current"):
        u = units_mod.get_unit(index, state["unit_current"])
        cap = (u.get("est_days") or {}).get("max")
        unit = {"id": u["id"], "title": u["title"], "extracted": bool(u.get("extracted")),
                "days_used": len(state["unit_days"]),
                "day_cap": cap * course.method["unit_day_cap_factor"] if cap else None,
                "ceiling_closed_units": order[:order.index(str(u["id"]))]}
        criteria = stats.unit_criteria(course, eff, state["unit_current"], m)
    from . import maintenance  # local import: maintenance imports nothing from here
    last_note = [e for e in raw if e.get("type") == "note"][-5:]
    return {
        "now": stamp(), "weekday": m.weekday(today),
        "course": {"id": cfg["course"]["id"], "title": cfg["course"]["title"]},
        "learner_language": cfg["learner"]["language"],
        "locale_missing_keys": len(m.missing),
        "state_problems": state_mod.validate(state, order),
        "unit": unit, "phase": state["phase"], "segment": state["segment_current"],
        "open_plan": state["session_plan"] if (state["session_plan"] or {}).get("status") != "closed" else None,
        "next_step": state_mod.next_step(state),
        "step_in_progress": state["step_in_progress"],
        "next_session": state["next_session"],
        "cards_due": [c["card"] for c in due["today"]], "cards_overflow": len(due["overflow"]),
        "cards_deferred": [c["card"] for c in due["deferred"]],
        "criteria": [{k: c[k] for k in ("id", "label", "passed", "detail", "blocking")} for c in criteria],
        "special_lesson": stats.triggers(course, eff, order, state, today, m),
        "recent_journal": [f"{e['t']} {e['kind']}: {e['text']}" for e in last_note],
        "sync_conflicts": [str(p.relative_to(course.root)) for p in find_conflicts(course.progress)],
        "open_incidents": len(maintenance.open_incidents(course)),
        # A guard the assistant installs in this course that could not run. It is read at the
        # start of every session because the failure it reports is invisible by nature: the
        # rule it enforces is simply gone, and nothing else looks wrong (a hook of another
        # course ran with a missing interpreter for days without anyone noticing).
        "guards_off": [g["detail"] for g in deps.guard_report(course.root)],
        "scratch_dir": scratch_dir(cfg["course"]["id"]).as_posix(),
        "advance_offer": advance_offer(course, state, index, raw, today, m),
    }


ADVANCE_REASONS = ["ok", "plan_open", "no_session_today", "plan_unfinished", "due", "criteria_pending",
                   "accuracy_below", "not_advanceable"]


def advance_offer(course: Course, state: dict, index: dict, events: list[dict], today: dt.date,
                  m: Messages | None = None) -> dict:
    """Whether the closing message may offer to do the next session today. Deterministic.

    After a complete close, the next session is offered for today unless a method block applies
    (`reason`, checked in this order): today's plan still open (no extras while a plan runs), no
    session today, today's plan not completed (every step done), something due (cards due today
    within the daily review cap and not reviewed yet, a revisit of a closed unit, a special lesson;
    cards left out only by the daily cap wait for tomorrow and do not block),
    a criterion's retry pending, today's accuracy below the threshold of the course's first ratio
    criterion (no scoring item today does not block), or a next session that does not start with
    a step that can be brought forward (only protocol steps can; retries, card reviews, revisits,
    special lessons and once-a-day steps never are). When allowed, `text` is the learner's line.
    """
    m = m if m is not None else Messages.for_course(course)
    day = str(today)

    def no(reason, **data):   # model-facing: a closed reason code plus the data behind it, no prose
        return {"allowed": False, "reason": reason, **data}

    plan = state.get("session_plan")
    if plan and plan.get("status") != "closed":
        return no("plan_open")
    if not plan or str(plan.get("date")) != day:
        return no("no_session_today")
    unfinished = [s["n"] for s in plan["steps"] if s.get("status") != "done"]
    if unfinished:
        return no("plan_unfinished", steps=unfinished)
    eff = events_mod.effective(events)
    deck = cards_mod.replay(eff, course.method["srs"])
    due = cards_mod.due(deck, today, course.method["srs"]["review_cap_per_day"])
    left = [c["card"] for c in due["today"]]   # within the daily cap; what the cap left out waits
    if left:
        return no("due", cards=left)
    revisits = [q for q in state.get("review_queue") or [] if str(q["date"]) <= day]
    if revisits:
        return no("due", revisits=[str(q["unit"]) for q in revisits])
    scheduled = (state.get("special_lesson") or {}).get("scheduled")
    if scheduled and scheduled <= day:
        return no("due", special_lesson=scheduled)
    pending = [p for p in state.get("criteria_pending") or []
               if str(p.get("unit", state.get("unit_current"))) == str(state.get("unit_current"))]
    if pending:
        return no("criteria_pending", criteria=[str(p["criterion"]) for p in pending])
    first_ratio = next((c for c in course.method["criteria"] if c["kind"] == "ratio"), None)
    report = stats.day_report(course, eff, day, m=m)
    if first_ratio and report["total"]["total"] and report["total"]["value"] < first_ratio["threshold"]:
        return no("accuracy_below", accuracy=report["total"], threshold=first_ratio["threshold"],
                  criterion=first_ratio["id"])
    probe = copy.deepcopy(state)
    proposal = propose(course, probe, index, events, today)
    steps = proposal.get("steps") or []
    if not steps or steps[0]["kind"] != "protocol":
        return no("not_advanceable", first_step_kind=steps[0]["kind"] if steps else None)
    return {"allowed": True, "reason": "ok", "steps": steps, "est_min": proposal["est_min"],
            "notes": proposal["notes"], "accuracy": report["total"],
            "text": m.msg("advance.offer", steps="; ".join(s["what"] for s in steps), minutes=proposal["est_min"])}


def close_unit(course: Course, today: dt.date, allow_cap: bool = False, dry_run: bool = False) -> dict:
    """Close the current unit if its blocking criteria pass (or its day cap is reached)."""
    index = units_mod.load_index(course)
    order = units_mod.unit_ids(index)
    with state_mod.Session(course, order, dry_run=dry_run) as s:
        state = s.state
        unit_id = state.get("unit_current")
        if not unit_id:
            raise StudyError("there is no current unit to close", 2)
        unit = units_mod.get_unit(index, unit_id)
        eff = events_mod.effective(events_mod.load(course))
        m = Messages.for_course(course)
        criteria = stats.unit_criteria(course, eff, unit_id, m)
        verdict = stats.unit_verdict(criteria)
        names = {c["id"]: c["label"] for c in criteria}
        cap = (unit.get("est_days") or {}).get("max")
        over_cap = bool(cap) and len(state["unit_days"]) >= cap * course.method["unit_day_cap_factor"]
        left = remaining(course, state, index)
        result = {"unit": unit_id, "criteria": criteria, "verdict": verdict, "over_day_cap": over_cap,
                  "steps_left": [k["key"] for k in left], "closed": False}
        if verdict["ready"] and not left:
            outcome = "advance"
        elif over_cap or allow_cap:
            outcome = "cap"
        else:
            reasons = [m.msg("unit.steps_left", n=len(left)) if left else "",
                       m.msg("unit.failing", criteria=", ".join(names[c] for c in verdict["failing"]))
                       if verdict["failing"] else "",
                       m.msg("unit.no_data", criteria=", ".join(names[c] for c in verdict["missing"]))
                       if verdict["missing"] else ""]
            if not left and verdict["failing"]:
                # The single retry of each failing criterion, dated by the tool (never by hand) and
                # planned by `plan propose` on that day. A criterion that already had its retry is not
                # given another one: the result says so (`retry_used`).
                pending = state["criteria_pending"]
                had = {str(p["criterion"]) for p in pending if str(p.get("unit", unit_id)) == str(unit_id)}
                day = str(today + dt.timedelta(days=RETRY_AFTER_DAYS))
                added = []
                for cid in verdict["failing"]:
                    if cid not in had:
                        entry = {"criterion": cid, "detail": next(c["detail"] for c in criteria if c["id"] == cid),
                                 "retry": day, "unit": str(unit_id)}
                        pending.append(entry)
                        added.append(entry)
                if added:
                    reasons.append(m.msg("unit.retry_on", criteria=", ".join(names[e["criterion"]] for e in added),
                                         date=day))
                result["criteria_pending"] = [p for p in pending if str(p.get("unit", unit_id)) == str(unit_id)]
                result["retry_used"] = sorted(set(verdict["failing"]) & had)
            result["why"] = m.msg("unit.not_closed", reasons="; ".join(filter(None, reasons)))
            return result
        if dry_run:
            result.update(closed=False, would=outcome)
            return result
        events_mod.add(course, {"type": "unit_close", "unit": unit_id, "result": outcome,
                                "criteria": {c["id"]: c["passed"] for c in criteria}},
                       session=state_mod.current_session(state, str(today)), unit_ids=set(order))
        if outcome == "cap":
            missing = ", ".join(f"{c['label']}: {c['detail']}" for c in criteria
                                if c["blocking"] and c["passed"] is not True)
            state["deferred_units"].append({"unit": unit_id, "missing": missing or m.msg("unit.steps_unfinished")})
        state["criteria_pending"] = [p for p in state["criteria_pending"]
                                     if str(p.get("unit", unit_id)) != str(unit_id)]
        for days in course.method.get("revisit_after_close_days") or []:
            state["review_queue"].append({"unit": unit_id, "date": str(today + dt.timedelta(days=days)),
                                          "kind": "retrieval"})
        nxt = units_mod.next_unit(index, unit_id)
        first_seg = None
        if nxt:
            segs = units_mod.get_unit(index, nxt).get("segments") or []
            first_seg = str(segs[0]["id"]) if segs else None
        state_mod.advance_unit(state, nxt, first_seg)
        result.update(closed=True, outcome=outcome, next_unit=nxt)
        return result
