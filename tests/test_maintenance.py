"""Incidents and the fix history: structured, append-only, with generated views."""
from conftest import as_json

INCIDENT = {"category": "wrong_data", "severity": "normal", "summary": "key of ex. 2 item 3 is shifted",
            "evidence": "keys/01/solutions.md line 12: '4. {3}'; the learner said: \"that cannot be right\""}


def test_incident_needs_evidence_and_closed_values(run):
    run("incident", "add", data={"summary": "something felt off"}, expect=1)
    run("incident", "add", data=dict(INCIDENT, category="vibes"), expect=1)
    run("incident", "add", data=dict(INCIDENT, severity="huge"), expect=1)
    _, out = run("incident", "add", data=INCIDENT)
    assert as_json(out)["id"] == "I20260302-01"
    _, out = run("brief")
    assert as_json(out)["open_incidents"] == 1


def test_no_incidents_is_recorded_so_silence_is_detectable(course, run):
    run("incident", "none")
    _, out = run("incident", "list", "--all")
    assert as_json(out)[0]["record"] == "no_incidents"
    _, out = run("incident", "list")
    assert as_json(out) == []


def test_resolve_links_to_history_and_history_view_is_generated(course, run):
    run("incident", "add", data=INCIDENT)
    entry = {"title": "Keys read twice", "problem": "a key was shifted by one item",
             "detected": "incident I20260302-01", "solution": "keys from scans are read twice; doubts are marked",
             "references": "skills/prepare", "applies_elsewhere": "yes: any course with scanned keys",
             "evidence": "re-extracted unit 01"}
    run("fix", "add", data={"title": "x"}, expect=1)
    _, out = run("fix", "add", data=entry)
    hid = as_json(out)["id"]
    assert hid == "2026-03-02-mini-sets-02"                     # 01 is "Course generated"
    run("incident", "resolve", "I20260302-01", "--resolution", "key fixed", "--history-id", hid)
    run("incident", "resolve", "I20260302-01", "--resolution", "again", expect=2)
    _, out = run("incident", "list")
    assert as_json(out) == []
    view = (course.maintenance / "history.md").read_text(encoding="utf-8")
    assert view.startswith("<!-- GENERATED") and "Keys read twice" in view
    assert "regression eval: MISSING" in view                   # every fix should name its regression check
    lines = (course.maintenance / "inbox.jsonl").read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 2                                       # resolution appended, incident untouched
