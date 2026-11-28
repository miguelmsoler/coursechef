"""The unit index: regeneration never loses verified or hand-edited data."""
import copy

from conftest import EXAMPLE, as_json
from coursechef import inventory
from coursechef import units as units_mod


def base_index():
    return {"meta": {"page_maps": {"book": [{"printed": 1, "pdf": 6, "verified": True}]}},
            "units": [
                {"id": "01", "title": "Old title", "order": 1, "extracted": True, "ceiling": ["sets"],
                 "segments": [{"id": "A", "title": "First", "pages": [6, 9], "verified": True,
                               "audio": {"start_s": 0.0, "end_s": 117.6, "verified": True}},
                              {"id": "B", "title": "Second", "pages": None}],
                 "resources": [{"role": "text", "path": "book.pdf", "pages": [6, 12], "verified": True}]},
                {"id": "02", "title": "Hand made", "order": 2, "hand_edited": True, "notes": "fixed by hand"},
                {"id": "09", "title": "Orphan", "order": 9},
            ]}


def proposal():
    return {"meta": {"page_maps": {"book": [{"printed": 1, "pdf": 5}, {"printed": 61, "pdf": 65}]}},
            "units": [
                {"id": "01", "title": "New title", "order": 1, "extracted": False, "ceiling": [],
                 "segments": [{"id": "A", "title": "First (renamed)", "pages": None,
                               "audio": {"start_s": 1.0, "end_s": 100.0}},
                              {"id": "B", "title": "Second", "pages": [10, 12]}],
                 "resources": []},
                {"id": "02", "title": "Regenerated", "order": 2},
                {"id": "03", "title": "Brand new", "order": 3},
            ]}


def test_merge_preserves_verified_and_hand_edited():
    old = base_index()
    merged, report = units_mod.merge_index(copy.deepcopy(old), proposal())
    by = {u["id"]: u for u in merged["units"]}
    u1 = by["01"]
    assert u1["title"] == "New title"                          # plain data follows the proposal
    assert u1["extracted"] is True and u1["ceiling"] == ["sets"]   # facts learned while studying stay
    seg = {s["id"]: s for s in u1["segments"]}
    assert seg["A"]["pages"] == [6, 9]                         # known data is never replaced by nothing
    assert seg["A"]["audio"] == {"start_s": 0.0, "end_s": 117.6, "verified": True}   # verified wins
    assert seg["B"]["pages"] == [10, 12]                       # null gets filled
    assert u1["resources"] == old["units"][0]["resources"]
    assert by["02"] == old["units"][1]                         # hand_edited untouched
    assert "03" in by and "09" in by                           # added; orphan kept
    assert any("09" in line and "kept" in line for line in report)
    anchors = merged["meta"]["page_maps"]["book"]
    assert {"printed": 1, "pdf": 6, "verified": True} in anchors and {"printed": 61, "pdf": 65} in anchors
    assert units_mod.validate_index(merged) == []


def test_merge_is_idempotent():
    once, _ = units_mod.merge_index(base_index(), proposal())
    twice, report = units_mod.merge_index(copy.deepcopy(once), proposal())
    assert once == twice and not any("updated" in line for line in report)


def test_prune_never_removes_hand_edited():
    idx = base_index()
    idx["units"][2]["hand_edited"] = True
    merged, _ = units_mod.merge_index(idx, proposal(), prune=True)
    assert "09" in [u["id"] for u in merged["units"]]


def test_page_map_never_interpolates_silently():
    idx = {"meta": {"page_maps": {"book": [{"printed": 1, "pdf": 6}, {"printed": 60, "pdf": 65},
                                           {"printed": 61, "pdf": 65}, {"printed": 100, "pdf": 104}]}}}
    assert units_mod.resolve_page(idx, "book", 1) == {"status": "exact", "pdf": 6}
    assert units_mod.resolve_page(idx, "book", 30)["status"] == "exact"         # same offset on both sides
    assert units_mod.resolve_page(idx, "book", 80) == {"status": "exact", "pdf": 84}
    r = units_mod.resolve_page({"meta": {"page_maps": {"book": [{"printed": 1, "pdf": 6},
                                                                {"printed": 61, "pdf": 65}]}}}, "book", 30)
    assert r["status"] == "estimate" and "offset changes" in r["reason"]
    assert units_mod.resolve_page(idx, "book", 150)["status"] == "estimate"
    assert units_mod.resolve_page(idx, "other", 5)["status"] == "unknown"


def test_validate_index_rejects_bad_data():
    bad = {"units": [{"id": "01", "order": 1}, {"id": "01", "title": "x", "order": 1,
                                                "resources": [{"role": "answers"}]}]}
    problems = " ".join(units_mod.validate_index(bad))
    assert "title is required" in problems and "duplicate id" in problems and "resource role" in problems


def test_cli_set_anchor_and_merge(course, run):
    run("units", "set", "01", "ceiling", "[set, element, subset]")
    run("units", "set", "01", "pages", "[3, 4]", "--segment", "1.1")
    run("units", "set", "01", "extracted", "true")
    run("units", "anchor", "notes", 1, 3)
    _, out = run("units", "page", "notes", 1)
    assert as_json(out) == {"status": "exact", "pdf": 3}
    _, out = run("unit", "show", "01", "--json")
    u = as_json(out)
    assert u["ceiling"] == ["set", "element", "subset"] and u["extracted"] is True
    assert u["segments"][0]["pages"] == [3, 4]
    _, out = run("units", "merge", "--proposal", EXAMPLE / "proposal" / "units.yaml")   # regenerate
    _, out = run("unit", "show", "01", "--json")
    u = as_json(out)
    assert u["ceiling"] == ["set", "element", "subset"] and u["extracted"] is True
    assert u["segments"][0]["pages"] == [3, 4]
    assert course.units_index.read_text(encoding="utf-8").startswith("# Unit index. Written by")
    run("units", "set", "77", "title", "x", expect=2)
    run("units", "set", "01", "pages", "[1, 2]", "--segment", "9.9", expect=2)


def test_draft_from_example_material():
    inv = inventory.scan(EXAMPLE / "material", probe_pdfs=False)
    draft = units_mod.draft_from_inventory(inv)
    assert [u["id"] for u in draft["units"]] == ["01", "02"]
    assert draft["units"][0]["title"] == "Sets"
    roles = {r["path"]: r["role"] for u in draft["units"] for r in u["resources"]}
    assert roles["01_sets/03_solutions.md"] == "key" and roles["01_sets/02_exercises.md"] == "exercises"
    assert roles["02_functions/02_lecture.srt"] == "subtitles"
    assert all(r["verified"] is False for u in draft["units"] for r in u["resources"])
    assert units_mod.validate_index(draft) == []


def test_draft_from_numbered_files_and_outline():
    files = [{"path": n, "kind": "pdf", "role": r, "number": k} for n, r, k in [
        ("lec01.pdf", "text", 1), ("lec02.pdf", "text", 2), ("ps1.pdf", "exercises", 1), ("ps1_sol.pdf", "key", 1)]]
    draft = units_mod.draft_from_inventory({"files": files})
    assert [u["id"] for u in draft["units"]] == ["01", "02"] and len(draft["units"][0]["resources"]) == 3
    book = {"path": "book.pdf", "kind": "pdf", "role": "text", "number": None,
            "outline": [{"title": "Ch 1", "page": 5, "level": 0}, {"title": "1.1", "page": 6, "level": 1},
                        {"title": "Ch 2", "page": 20, "level": 0}]}
    draft = units_mod.draft_from_inventory({"files": [book]})
    assert [u["title"] for u in draft["units"]] == ["Ch 1", "Ch 2"]
    assert draft["units"][0]["resources"][0]["pages"] == [5, 19]
    assert draft["units"][1]["resources"][0]["pages"] is None        # unknown stays null


def test_unit_key_returns_one_exercise_and_says_correct_first(course, run):
    """The key is read through a command whose output says what comes next: the correction goes
    to the learner as a message before any recording call (grader-feedback-first)."""
    folder = course.keys / "01"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "solutions.md").write_text("# Unit 01 — Solutions\n\n## Exercise 1\n1. true\n2. false\n\n"
                                         "## Exercise 10\n1. x\n\n## Exercise 2\n1. {1}\n", encoding="utf-8")
    import json
    _, out = run("unit", "key", "01", "--exercise", "1")
    got = json.loads(out)
    assert got["section_found"] and got["key"] == {"keys/01/solutions.md": "## Exercise 1\n1. true\n2. false"}
    assert "drafted in your thinking has NOT been sent" in got["next"]
    assert "events add" in got["next"]
    _, out = run("unit", "key", "01", "--exercise", "7")
    got = json.loads(out)
    assert not got["section_found"] and "## Exercise 2" in got["key"]["keys/01/solutions.md"]
    run("unit", "key", "99", expect=2)
