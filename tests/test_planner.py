"""Planning is deterministic: same state + same log + same date -> same plan."""
import datetime as dt
import json

from conftest import as_json, item
from coursechef.locale import Messages


def test_same_inputs_same_plan(course, run):
    _, a = run("plan", "propose")
    _, b = run("plan", "propose")
    assert a == b
    plan = as_json(a)
    assert plan["resume"] is False and 25 <= plan["est_min"] <= 40
    assert [s["ref"]["key"] for s in plan["steps"]] == ["study/1.1/input", "study/1.1/exercises", "study/1.2/input"]
    assert all("«" in s["what"] for s in plan["steps"])          # units and sections by number and title
    m = Messages.for_course(course)
    assert m.msg("plan.not_extracted", unit_term=m.term("unit"), unit="01") in plan["notes"]


def test_due_cards_come_first_and_fill_respects_the_ceiling(run, clock):
    run("cards", "add", data=[{"prompt": f"{i} ∈ ___", "answer": f"A{i}", "origin": "u1"} for i in range(3)])
    clock("2026-03-03 10:00")
    _, out = run("plan", "propose")
    plan = as_json(out)
    assert plan["steps"][0]["kind"] == "cards" and "C001, C002, C003" in plan["steps"][0]["what"]
    assert plan["est_min"] <= 40


def test_position_advances_through_segments_then_close(run):
    for expected in (["study/1.1/input", "study/1.1/exercises", "study/1.2/input"],
                     ["study/1.2/exercises", "close/-/explain_back"]):
        _, out = run("plan", "propose", "--write")
        steps = as_json(out)["steps"]
        assert [s["ref"]["key"] for s in steps] == expected
        for s in steps:
            run("step", "start", s["n"])
            run("step", "done", s["n"])
        run("plan", "close")
    _, out = run("brief")
    b = as_json(out)
    assert b["phase"] == "close" and b["segment"] is None and b["open_plan"] is None


def test_unit_close_requires_criteria_then_advances(course, run, clock):
    for _ in range(2):
        _, out = run("plan", "propose", "--write")
        for s in as_json(out)["steps"]:
            run("step", "start", s["n"])
            run("step", "done", s["n"])
        run("plan", "close")
    _, out = run("unit", "close")
    r = as_json(out)
    m = Messages.for_course(course)
    labels = ", ".join(m.criterion_label(c) for c in course.method["criteria"])
    assert r["closed"] is False and m.msg("unit.no_data", criteria=labels) in r["why"]
    run("events", "add", data=[item(1, n, True) for n in range(1, 5)])
    run("events", "add", data={"type": "production", "source": "production", "units": 5, "errors": []})
    _, out = run("unit", "close", "--dry-run")
    assert as_json(out)["would"] == "advance"
    _, out = run("unit", "close")
    r = as_json(out)
    assert r["closed"] and r["outcome"] == "advance" and r["next_unit"] == "02"
    _, out = run("state", "show", "--json")
    s = as_json(out)
    assert s["unit_current"] == "02" and s["segment_current"] == "2.1" and s["protocol_done"] == []
    assert [q["date"] for q in s["review_queue"]] == ["2026-03-04", "2026-03-09"]
    _, out = run("events", "query", "--type", "unit_close")
    assert '"result": "advance"' in out
    assert m.msg("result.advance") in (course.progress / "journal.md").read_text(encoding="utf-8")
    run("check")


def test_close_by_cap_defers_the_unit(run, clock):
    _, out = run("unit", "close", "--allow-cap")
    r = as_json(out)
    assert r["outcome"] == "cap"
    _, out = run("state", "show", "--json")
    assert as_json(out)["deferred_units"][0]["unit"] == "01"


def test_next_session_uses_the_same_algorithm(run):
    run("plan", "propose", "--write")
    run("step", "start", 1)
    run("step", "done", 1)
    run("plan", "close")
    _, out = run("next", "write")
    nxt = as_json(out)
    assert nxt["for"] == "2026-03-03" and nxt["steps"][0]["ref"]["key"] == "study/1.1/exercises"


def test_scheduled_special_lesson_replaces_main_block(run):
    run("state", "set", "special_lesson.scheduled", "2026-03-02")
    _, out = run("plan", "propose")
    kinds = [s["kind"] for s in as_json(out)["steps"]]
    assert kinds == ["special_lesson"]


def test_brief_has_everything_a_session_needs(course, run):
    _, out = run("brief")
    b = as_json(out)
    for key in ("now", "weekday", "learner_language", "unit", "phase", "open_plan", "next_step", "cards_due",
                "criteria", "special_lesson", "recent_journal", "sync_conflicts", "open_incidents", "scratch_dir"):
        assert key in b
    weekday = Messages.for_course(course).weekday(dt.date(2026, 3, 2))
    assert b["weekday"] == weekday and b["learner_language"] == "es-AR" and b["unit"]["title"] == "Sets"


def _finish_protocol(run):
    for _ in range(2):
        _, out = run("plan", "propose", "--write")
        for s in as_json(out)["steps"]:
            run("step", "start", s["n"])
            run("step", "done", s["n"])
        run("plan", "close")


def test_refused_close_dates_and_plans_the_single_retry(course, run, clock):
    """e2e S5 (first live run): after a refused close the tools gave no way to date or plan the
    retry the guide promises, so the session filed a blocking incident. The tool now records the
    retry (tomorrow), plans it on that day, gives it once, and clears it when the unit closes."""
    _finish_protocol(run)
    run("events", "add", data=[item(1, n, n != 1) for n in range(1, 5)])                 # 3/4 < 90 %
    run("events", "add", data={"type": "production", "source": "production", "units": 5, "errors": []})
    _, out = run("unit", "close", "--dry-run")
    assert as_json(out)["closed"] is False
    assert as_json(run("state", "show", "--json")[1])["criteria_pending"] == []          # a dry run writes nothing
    r = as_json(run("unit", "close")[1])
    m = Messages.for_course(course)
    assert r["closed"] is False and r["retry_used"] == []
    assert r["criteria_pending"] == [{"criterion": "exercises", "detail": r["criteria"][0]["detail"],
                                      "retry": "2026-03-03", "unit": "01"}]
    assert m.msg("unit.retry_on", criteria=m.criterion_label(course.method["criteria"][0]), date="2026-03-03") in r["why"]
    assert all(s["kind"] != "review" for s in as_json(run("plan", "propose")[1])["steps"])   # not today
    clock("2026-03-03 10:00")
    plan = as_json(run("plan", "propose")[1])
    assert plan["steps"][0]["kind"] == "review" and plan["steps"][0]["ref"] == {"retry": "exercises"}
    assert m.criterion_label(course.method["criteria"][0]) in plan["steps"][0]["what"]
    r = as_json(run("unit", "close")[1])                                                     # retry failed again
    assert r["retry_used"] == ["exercises"] and len(r["criteria_pending"]) == 1
    run("events", "add", data=[item(1, 1, True, attempt=2)])
    r = as_json(run("unit", "close")[1])
    assert r["closed"] and r["outcome"] == "advance"
    assert as_json(run("state", "show", "--json")[1])["criteria_pending"] == []
    run("check")


def test_a_due_special_lesson_is_scheduled_by_the_tool(course, run):
    """e2e S4 (first live run): the skill asked the model to write a date for the next session,
    which the rules forbid computing by hand, and the special lesson stayed unscheduled. Writing
    today's plan now schedules a due special lesson for tomorrow, with the reason as a note."""
    run("events", "add", data=[item(1, n, False, tags=["empty_set"]) for n in range(1, 4)])
    preview = as_json(run("plan", "propose")[1])
    assert "special_lesson_scheduled" not in preview
    assert as_json(run("state", "show", "--json")[1])["special_lesson"]["scheduled"] is None
    written = as_json(run("plan", "propose", "--write")[1])
    assert written["special_lesson_scheduled"] == "2026-03-03"
    m = Messages.for_course(course)
    detail = as_json(run("stats", "focus")[1])["triggers"][0]["detail"]
    assert m.msg("plan.special_scheduled", date="2026-03-03", reasons=detail) in written["notes"]
    assert as_json(run("state", "show", "--json")[1])["special_lesson"]["scheduled"] == "2026-03-03"
    run("plan", "close")
    again = as_json(run("plan", "propose", "--write")[1])                                  # never twice
    assert "special_lesson_scheduled" not in again


# --------------------------------------------------------------------------- two sessions a day, offer to advance

def _do_plan(run, items=None):
    """Write today's plan, do every step (logging `items` during the first exercise step), close it."""
    plan = as_json(run("plan", "propose", "--write")[1])
    for s in plan["steps"]:
        run("step", "start", s["n"])
        if items and (s.get("ref") or {}).get("key", "").endswith("/exercises"):
            run("events", "add", data=items)
            items = None
        run("step", "done", s["n"])
    run("plan", "close")
    return plan


def test_second_session_the_same_day_gets_its_own_id(course, run):
    """latin-14: two sessions on one day must work. Events of a later session the same day get
    the session id of its plan (2026-03-02b); notes written after a plan closed still belong to
    it; a bare date still finds every session of that day."""
    _do_plan(run, items=[item(1, n, True) for n in range(1, 5)])
    run("note", "session_close", "first")                       # after `plan close`: still session one
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer["allowed"] is True
    second = as_json(run("plan", "propose", "--write")[1])
    assert [s["ref"]["key"] for s in second["steps"]] == ["study/1.2/exercises", "close/-/explain_back"]
    state = as_json(run("state", "show", "--json")[1])
    assert state["session_plan"]["session"] == "2026-03-02b" and state["unit_days"] == ["2026-03-02"]
    run("note", "session_open", "second")
    run("events", "add", data=[item(2, 1, True)])
    run("incident", "none")
    log = [json.loads(line) for line in course.events.read_text(encoding="utf-8").splitlines() if line.strip()]
    notes = [e["session"] for e in log if e["type"] == "note" and e["kind"] in ("session_close", "session_open")]
    assert notes == ["2026-03-02", "2026-03-02b"]
    assert {e["session"] for e in log if e["type"] == "item"} == {"2026-03-02", "2026-03-02b"}
    assert as_json(run("brief")[1])["advance_offer"]["reason"] == "plan_open"
    _, out = run("events", "query", "--type", "item", "--session", "2026-03-02")
    assert len(out.strip().splitlines()) == 5                    # both sessions of the day
    _, out = run("events", "query", "--type", "item", "--session", "2026-03-02b")
    assert len(out.strip().splitlines()) == 1
    # a re-plan keeps the session it replaces
    run("plan", "create", "--replace", "--reason", "less time", data={"steps": second["steps"][:1]})
    assert as_json(run("state", "show", "--json")[1])["session_plan"]["session"] == "2026-03-02b"
    run("check")


def test_daily_steps_are_left_out_of_a_later_session_the_same_day(course):
    from coursechef import planner
    from coursechef import state as state_mod
    from coursechef import units as units_mod
    course.method["protocol"]["daily"] = [{"id": "note", "label": "daily note", "minutes": 5, "mode": "chat"}]
    index = units_mod.load_index(course)
    state = state_mod.load(course)
    today = dt.date(2026, 3, 2)
    assert planner.propose(course, state, index, [], today)["steps"][0]["kind"] == "daily"
    state["session_plan"] = {"date": "2026-03-02", "session": "2026-03-02", "status": "closed", "steps": []}
    assert all(s["kind"] != "daily" for s in planner.propose(course, state, index, [], today)["steps"])
    assert planner.propose(course, state, index, [], dt.date(2026, 3, 3))["steps"][0]["kind"] == "daily"
    assert state_mod.session_id(state["session_plan"], "2026-03-02") == "2026-03-02b"
    assert state_mod.session_id(dict(state["session_plan"], session="2026-03-02b"), "2026-03-02") == "2026-03-02c"
    assert state_mod.session_id(dict(state["session_plan"], status="open"), "2026-03-02", replace=True) == "2026-03-02"
    assert state_mod.session_id(state["session_plan"], "2026-03-03") == "2026-03-03"


def test_offer_to_advance_is_decided_by_the_tool(course, run):
    """latin-15 / portugues-08: after a complete close the next session is offered for today unless
    a method block applies; the block is computed, never judged by the model."""
    _do_plan(run, items=[item(1, n, True) for n in range(1, 5)])
    offer = as_json(run("next", "write")[1])["advance_offer"]
    m = Messages.for_course(course)
    assert offer["allowed"] is True and offer["reason"] == "ok"
    assert offer["text"] == m.msg("advance.offer", steps="; ".join(s["what"] for s in offer["steps"]),
                                  minutes=offer["est_min"])
    assert "advance_offer" not in as_json(run("state", "show", "--json")[1])["next_session"]   # never stored
    assert as_json(run("brief")[1])["advance_offer"] == offer
    # something due appears (a revisit dated today): blocked
    run("state", "list-add", "review_queue", data={"unit": "01", "date": "2026-03-02", "kind": "retrieval"})
    assert as_json(run("brief")[1])["advance_offer"] == {"allowed": False, "reason": "due", "revisits": ["01"]}
    run("state", "list-remove", "review_queue", "date=2026-03-02")
    # a special lesson scheduled for today: blocked
    run("state", "set", "special_lesson.scheduled", "2026-03-02")
    assert as_json(run("brief")[1])["advance_offer"]["reason"] == "due"
    run("state", "set", "special_lesson.scheduled", "null")
    # a criterion's retry pending: blocked
    run("state", "list-add", "criteria_pending", data={"criterion": "exercises", "detail": "x", "retry": "2026-03-05"})
    assert as_json(run("brief")[1])["advance_offer"]["reason"] == "criteria_pending"
    run("state", "list-remove", "criteria_pending", "criterion=exercises")
    # the second session finishes the protocol of the unit: nothing can be brought forward
    _do_plan(run, items=[item(2, n, True) for n in range(1, 5)])
    offer = as_json(run("brief")[1])["advance_offer"]
    assert offer == {"allowed": False, "reason": "not_advanceable", "first_step_kind": None}


def test_offer_blocked_by_an_unfinished_plan_or_low_accuracy(run, clock):
    plan = as_json(run("plan", "propose", "--write")[1])
    run("step", "start", 1)
    run("step", "done", 1)
    run("plan", "close")
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer["reason"] == "plan_unfinished" and offer["steps"] == [2, 3] and len(plan["steps"]) == 3
    clock("2026-03-03 10:00")
    assert as_json(run("brief")[1])["advance_offer"]["reason"] == "no_session_today"
    _do_plan(run, items=[item(1, n, n % 2 == 0, attempt=2) for n in range(1, 5)])   # 2/4 below 90 %
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer["reason"] == "accuracy_below" and offer["accuracy"]["value"] == 0.5
    assert offer["criterion"] == "exercises" and offer["threshold"] == 0.9


def test_no_scoring_item_today_does_not_block_the_offer(run):
    _do_plan(run)
    assert as_json(run("next", "write")[1])["advance_offer"]["allowed"] is True


def test_cards_left_for_today_block_the_offer(run, clock):
    run("cards", "add", data=[{"prompt": f"{i} in ___", "answer": f"A{i}", "origin": "u1"} for i in range(2)])
    clock("2026-03-03 10:00")
    plan = as_json(run("plan", "propose", "--write")[1])
    assert plan["steps"][0]["kind"] == "cards"
    for s in plan["steps"]:
        run("step", "start", s["n"])
        run("step", "done", s["n"])
    run("plan", "close")
    run("cards", "review", "C001", "pass")
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer == {"allowed": False, "reason": "due", "cards": ["C002"]}
    run("cards", "review", "C002", "fail")
    assert as_json(run("next", "write")[1])["advance_offer"]["allowed"] is True


def test_cards_left_out_only_by_the_daily_cap_do_not_block_the_offer(run, clock):
    """Method change approved by the owner: cards over the daily review cap wait for tomorrow and
    no longer block the offer to advance; cards within the cap and not reviewed still do (above)."""
    run("cards", "add", data=[{"prompt": f"{i} in ___", "answer": f"A{i}", "origin": "u1"} for i in range(10)])
    clock("2026-03-03 09:00")
    run("cards", "add", data=[{"prompt": f"{i} in ___", "answer": f"A{i}", "origin": "u1"} for i in range(10, 12)])
    clock("2026-03-04 10:00")
    plan = as_json(run("plan", "propose", "--write")[1])
    due = as_json(run("cards", "due")[1])
    assert len(due["today"]) == 10 and len(due["overflow"]) == 2      # the cap leaves two for tomorrow
    for s in plan["steps"]:
        run("step", "start", s["n"])
        run("step", "done", s["n"])
    run("plan", "close")
    for c in due["today"][:9]:
        run("cards", "review", c["card"], "pass")
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer == {"allowed": False, "reason": "due", "cards": [due["today"][9]["card"]]}   # within the cap
    run("cards", "review", due["today"][9]["card"], "pass")
    offer = as_json(run("next", "write")[1])["advance_offer"]
    assert offer["reason"] != "due"                                      # only the cap's overflow is left


def test_a_done_revisit_leaves_the_queue(run, clock):
    """A revisit of a closed unit used to stay in `review_queue` for ever, planned every day after
    its date (and it would have blocked the offer to advance for ever). Done, it leaves the queue."""
    run("state", "list-add", "review_queue", data={"unit": "01", "date": "2026-03-02", "kind": "retrieval"})
    plan = as_json(run("plan", "propose", "--write")[1])
    assert plan["steps"][0]["kind"] == "review" and plan["steps"][0]["ref"] == {"revisit": "01", "date": "2026-03-02"}
    run("step", "start", 1)
    run("step", "done", 1)
    assert as_json(run("state", "show", "--json")[1])["review_queue"] == []
    run("plan", "close")
    clock("2026-03-03 10:00")
    assert all(s["kind"] != "review" for s in as_json(run("plan", "propose")[1])["steps"])
