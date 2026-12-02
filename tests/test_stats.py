"""Scores, criteria, error tags, triggers and generated views come only from the log."""
import datetime as dt

from conftest import as_json, item
from coursechef import events as events_mod
from coursechef import stats
from coursechef.locale import Messages


def ev(n, **fields):
    base = {"id": f"20260302-{n:03d}", "t": "2026-03-02 10:00", "unit": "01", "session": "2026-03-02"}
    base.update(fields)
    return base


def it(n, exercise, item_n, correct, **extra):
    return ev(n, type="item", source="exercise", exercise=str(exercise), item=str(item_n), response="r",
              key="k", correct=correct, scores=extra.pop("scores", True), attempt=extra.pop("attempt", 1), **extra)


def test_ratio_official_and_floor():
    events = [it(1, 1, 1, True), it(2, 1, 2, False), it(3, 1, 3, True),
              it(4, 1, 4, False, scores=False, reason="induced"),      # excluded, lowers the floor
              it(5, 1, 5, None, scores=False, reason="open")]          # excluded, not in the floor
    r = stats.ratio(events, "01", ["exercise"])
    assert (r["correct"], r["total"]) == (2, 3)
    assert r["value"] == round(2 / 3, 4) and r["floor"] == round(2 / 4, 4)
    assert [x["reason"] for x in r["excluded"]] == ["induced", "open"]


def test_highest_attempt_wins_and_aggregate_replaces_items():
    events = [it(1, 1, 1, False), it(2, 1, 1, True, attempt=2), it(3, 2, 1, False),
              ev(4, type="aggregate", source="exercise", exercise="2", correct=9, total=10)]
    r = stats.ratio(events, "01", ["exercise"])
    assert (r["correct"], r["total"]) == (10, 11)


def test_other_units_and_sources_do_not_leak():
    events = [it(1, 1, 1, True), dict(it(2, 1, 1, False), unit="02"), dict(it(3, 1, 2, False), source="entry_test")]
    assert stats.ratio(events, "01", ["exercise"])["total"] == 1


def test_voids_and_amends_change_scores():
    raw = [it(1, 1, 1, False), it(2, 1, 2, True),
           {"id": "20260302-003", "t": "2026-03-02 10:05", "type": "void", "ref": ["20260302-001"],
            "reason_code": "induced", "reason": "x"},
           {"id": "20260302-004", "t": "2026-03-02 10:06", "type": "amend", "ref": "20260302-002",
            "changes": {"correct": False}, "reason": "x"}]
    r = stats.ratio(events_mod.effective(raw), "01", ["exercise"])
    assert (r["correct"], r["total"], r["floor"]) == (0, 1, 0.0)


def agg(n, item_n=None, correct=9, total=10, **extra):
    fields = dict(type="aggregate", source="exercise", exercise="d1", correct=correct, total=total, **extra)
    if item_n is not None:
        fields["item"] = str(item_n)
    return ev(n, **fields)


def test_a_voided_aggregate_stops_scoring():
    """A void on an aggregate used to be ignored: the aggregate kept counting."""
    raw = [agg(1, 1, 3, 10), agg(2, 2, 8, 8),
           {"id": "20260302-003", "t": "2026-03-02 10:05", "type": "void", "ref": ["20260302-001"],
            "reason_code": "induced", "reason": "x"}]
    r = stats.ratio(events_mod.effective(raw), "01", ["exercise"])
    assert (r["correct"], r["total"]) == (8, 8)
    assert [x["reason"] for x in r["excluded"]] == ["induced"]
    assert r["floor"] == round(8 / 18, 4)            # an induced exclusion lowers the floor, as for items


def test_a_redictated_sentence_counts_once_its_last_attempt():
    """Defective audio: attempt 1 is logged with scores: false (media_defect), the sentence is
    dictated again with another voice and attempt 2 is what counts."""
    events = [agg(1, 1, 2, 10, attempt=1, scores=False, reason="media_defect"),
              agg(2, 1, 9, 10, attempt=2), agg(3, 2, 6, 6)]
    r = stats.ratio(events, "01", ["exercise"])
    assert (r["correct"], r["total"]) == (15, 16) and r["floor"] == r["value"]   # media_defect never lowers the floor
    assert r["excluded"] == []                    # a superseded attempt is neither counted nor listed
    # a non-scoring last attempt does not bring an earlier one back
    events.append(agg(4, 2, 0, 6, attempt=2, scores=False, reason="media_defect"))
    r = stats.ratio(events, "01", ["exercise"])
    assert r["total"] == 10 and [x["reason"] for x in r["excluded"]] == ["media_defect"]


def test_aggregates_without_item_each_count():
    events = [agg(1), agg(2), agg(3, correct=5)]
    assert (lambda r: (r["correct"], r["total"]))(stats.ratio(events, "01", ["exercise"])) == (23, 30)


def test_aggregate_attempt_fields_are_validated(run):
    dictated = {"type": "aggregate", "source": "exercise", "exercise": "d1", "item": 1, "correct": 2, "total": 10}
    run("events", "add", data=dict(dictated, scores=False), expect=3)                  # needs a reason
    run("events", "add", data=dict(dictated, scores=False, reason="bad"), expect=3)
    run("events", "add", data=dict(dictated, attempt=4), expect=3)
    run("events", "add", data=dict(dictated, scores=False, reason="media_defect"))
    run("events", "add", data=dict(dictated, correct=9, attempt=2))
    _, out = run("stats", "report", "--json")
    assert (as_json(out)["criteria"][0]["correct"], as_json(out)["criteria"][0]["total"]) == (9, 10)
    _, out = run("stats", "report", "--day", "--json")
    day = as_json(out)
    assert (day["total"]["correct"], day["total"]["total"]) == (9, 10)
    _, out = run("events", "query", "--type", "aggregate")
    assert '"item": "1"' in out                                  # identifiers are stored as text


def test_rubric_and_rating_criteria():
    rubric = {"id": "p", "label": "production", "kind": "rubric", "sources": ["production"],
              "min_units": 4, "max_severe": 1}
    events = [ev(1, type="production", source="production", units=5,
                 errors=[{"tag": "a", "error": "e", "severity": "severe"},
                         {"tag": "a", "error": "e", "severity": "notation"}])]
    assert stats.criterion_status(rubric, events, "01")["passed"] is True
    events.append(ev(2, type="production", source="production", units=3, errors=[]))
    assert stats.criterion_status(rubric, events, "01")["passed"] is False      # the latest one counts
    assert stats.criterion_status(rubric, [], "01")["passed"] is None
    rating = {"id": "r", "label": "self check", "kind": "rating", "sources": ["self_check"], "min": 2}
    events = [ev(3, type="rating", source="self_check", value=1, scale_max=3)]
    assert stats.criterion_status(rating, events, "01")["passed"] is False


def test_error_records_notation_does_not_count():
    events = [it(1, 1, 1, False, tags=["a", "b"]),                                     # implicit: one per tag
              it(2, 1, 2, False, tags=["a"], errors=[]),                               # explicitly none
              it(3, 1, 3, True, errors=[{"tag": "n", "error": "\u00e9", "form": "e", "severity": "notation"}]),
              it(4, 1, 4, False, scores=False, reason="induced", tags=["a"])]          # induced: no record
    records = stats.error_records(events)
    assert [(r["tag"], r["counts"]) for r in records] == [("a", True), ("b", True), ("n", False)]
    assert stats.tag_counts(events, ["01"]) == {"a": 1, "b": 1}


def test_report_and_unit_close_use_script_numbers(course, run):
    run("plan", "propose", "--write")
    run("events", "add", data=[item(1, n, True) for n in range(1, 5)] + [item(2, n, n != 3, tags=["empty_set"])
                                                                         for n in range(1, 5)])
    _, out = run("stats", "report", "--json")
    rep = as_json(out)
    crit = {c["id"]: c for c in rep["criteria"]}
    m = Messages.for_course(course)
    score = m.msg("score.value", correct=7, total=8, pct=m.number(87.5))
    assert score == "7/8 = 87.5 %"                               # the decimal point comes from the catalog
    assert crit["exercises"]["detail"].startswith(score) and crit["exercises"]["passed"] is False
    assert crit["explain_back"]["passed"] is None and rep["verdict"]["ready"] is False
    _, out = run("unit", "close")
    assert as_json(out)["closed"] is False                    # steps left and criteria not met
    _, out = run("stats", "report")
    assert f"{crit['exercises']['label']} [exercises]: {m.msg('verdict.fail')}; {score}" in out


def test_special_lesson_triggers(course, run, clock):
    run("events", "add", data=[item(1, n, False, tags=["empty_set"]) for n in (1, 2)])
    _, out = run("stats", "focus")
    assert as_json(out)["triggers"] == []
    run("events", "add", data={"type": "question", "text": "why is ∅ a subset?", "level": 2,
                               "status": "resolved", "tags": ["empty_set"]})
    _, out = run("stats", "focus")
    f = as_json(out)
    assert f["triggers"][0]["kind"] == "tag" and f["foci"] == ["empty_set"] and f["due"] is True
    run("state", "set", "special_lesson.last", "2026-03-02")   # one just happened: counts restart
    _, out = run("stats", "focus")
    assert as_json(out)["triggers"] == []


def test_leech_card_triggers(run, clock):
    run("cards", "add", data=[{"prompt": "∅ ⊆ ___", "answer": "every set", "origin": "u1", "tags": ["empty_set"]}])
    for day in ("2026-03-03", "2026-03-04"):
        clock(f"{day} 10:00")
        run("cards", "review", "C001", "fail")
    _, out = run("stats", "focus")
    kinds = [t["kind"] for t in as_json(out)["triggers"]]
    assert "leech" in kinds


def test_views_are_generated_idempotent_and_flagged(course, run):
    run("events", "add", data=[item(1, 1, False, tags=["empty_set"])])
    run("derive")
    first = {p.name: p.read_bytes() for p in course.progress.glob("*.md") if p.name != "README.md"}
    assert set(first) == {"journal.md", "cards.md", "errors.md", "questions.md"}
    assert all(b.startswith(b"<!-- GENERATED") for b in first.values())
    run("derive")
    assert first == {p.name: p.read_bytes() for p in course.progress.glob("*.md") if p.name != "README.md"}
    (course.progress / "errors.md").write_text("hand edit", encoding="utf-8")
    _, out = run("check", "--json")
    assert as_json(out)["stale_views"] == ["errors.md"]
    run("derive")
    assert b"empty_set" in (course.progress / "errors.md").read_bytes()


def test_calibration_medians():
    events = [ev(n, type="session", steps=[{"kind": "cards", "est_min": 10, "real_min": real},
                                           {"kind": "protocol", "est_min": 15, "real_min": None}])
              for n, real in enumerate([8, 12, 20], 1)]
    assert stats.calibration(events) == {"cards": {"n": 3, "median_real": 12, "median_est": 10}}


def test_views_follow_the_log_without_an_explicit_derive(course, run):
    """e2e S1 (final live run): a note written after the session's closing `derive` left
    journal.md stale. Commands that append to the log now refresh the views themselves."""
    run("derive")
    run("note", "info", "written after the closing derive")
    run("events", "add", data=[item(1, 1, False, tags=["empty_set"])])
    run("cards", "add", data=[{"prompt": "x ___", "answer": "y", "origin": "o", "tags": ["empty_set"]}])
    _, out = run("check", "--json")
    assert as_json(out)["stale_views"] == []
    assert "written after the closing derive" in (course.progress / "journal.md").read_text(encoding="utf-8")
    before = (course.progress / "journal.md").read_bytes()
    run("note", "info", "a dry run writes nothing", "--dry-run", expect=1)
    assert (course.progress / "journal.md").read_bytes() == before


def test_day_report_counts_every_session_of_the_day(course, run, clock):
    """latin-14: today's accuracy by script, not by hand. Every session of the day (2026-03-02 and
    2026-03-02b), voids and amendments applied over the whole log (also those logged on a later
    day), the highest attempt among the day's items, aggregates, a session that runs past
    midnight stays on its day; other days do not leak in."""
    run("events", "add", data=[item(1, 1, True, session="2026-03-02"),
                               item(1, 2, False, session="2026-03-02", tags=["definition"]),
                               item(1, 3, True, session="2026-03-02")])
    clock("2026-03-02 18:00")
    _, out = run("events", "add", data=[item(1, 2, True, attempt=2, session="2026-03-02b"),
                                        item(2, 1, False, session="2026-03-02b"),
                                        item(2, 2, True, session="2026-03-02b"),
                                        {"type": "aggregate", "source": "exercise", "exercise": "d1",
                                         "correct": 3, "total": 4, "session": "2026-03-02b"}])
    to_void = as_json(out)["ids"][1]
    clock("2026-03-03 00:30")                                      # past midnight, same session
    run("events", "add", data=[item(3, 1, False, session="2026-03-02b"),
                               item(3, 1, True, session="2026-03-03")])      # the next day: not counted
    clock("2026-03-04 09:00")
    run("events", "add", data={"type": "void", "ref": [to_void], "reason_code": "induced", "reason": "my prompt"})
    _, out = run("stats", "report", "--day", "2026-03-02", "--json")
    r = as_json(out)
    # hand count: ex1 = 3/3 (item 2: attempt 2 wins), ex2 = 1/1 (item 1 voided), d1 = 3/4, ex3 = 0/1
    assert (r["total"]["correct"], r["total"]["total"]) == (7, 9)
    assert r["total"]["value"] == round(7 / 9, 4) and r["total"]["floor"] == round(7 / 10, 4)
    assert [(c["unit"], c["id"], c["correct"], c["total"]) for c in r["criteria"]] == [("01", "exercises", 7, 9)]
    assert all(c["id"] != "explain_back" for c in r["criteria"])     # rubric criteria judge a whole unit
    m = Messages.for_course(course)
    _, text = run("stats", "report", "--day", "2026-03-02")
    assert m.msg("report.day_total", score=stats.fmt_pct(7, 9, m)) in text
    assert m.msg("report.day_title", date="2026-03-02") in text
    day3 = as_json(run("stats", "report", "--day", "2026-03-03", "--json")[1])
    assert (day3["total"]["correct"], day3["total"]["total"]) == (1, 1)
    clock("2026-03-05 09:00")
    empty = as_json(run("stats", "report", "--day", "--json")[1])        # bare --day = today
    assert empty["day"] == "2026-03-05" and empty["total"]["value"] is None and empty["criteria"] == []


def test_day_report_separates_units_and_keeps_the_unit_report_unchanged(course, run):
    run("events", "add", data=[item(1, 1, True), item(1, 2, False)])
    run("events", "add", "--unit", "02", data=[item(1, 1, False)])
    r = as_json(run("stats", "report", "--day", "--json")[1])
    assert [(c["unit"], c["correct"], c["total"]) for c in r["criteria"]] == [("01", 1, 2), ("02", 0, 1)]
    assert (r["total"]["correct"], r["total"]["total"]) == (1, 3)     # exercise "1" of two units: not merged
    only = as_json(run("stats", "report", "--day", "--unit", "02", "--json")[1])
    assert (only["total"]["correct"], only["total"]["total"]) == (0, 1)
    unit = as_json(run("stats", "report", "--json")[1])
    assert (unit["criteria"][0]["correct"], unit["criteria"][0]["total"]) == (1, 2)
