"""Generating a course from the sample material produces a complete, valid tree."""
import json
import re

import pytest

from conftest import EXAMPLE, KIT, as_json
from coursechef import deps, scaffold
from coursechef.config import Course, normalize_config, validate_config
from coursechef.io import StudyError, dump_yaml, load_yaml, parse_yaml
from coursechef.locale import LOCALES, Messages, load_catalog

EXPECTED = [
    "course.yaml", "locale.yaml", "guide.md", "CLAUDE.md",
    "tools/locales/en.yaml",
    "sources/units.yaml", "sources/README.md", "keys/README.md",
    "progress/README.md", "progress/state.yaml", "progress/events.jsonl", "progress/journal.md",
    "progress/cards.md", "progress/errors.md", "progress/questions.md",
    "tools/study.py", "tools/KIT_VERSION", "tools/coursechef/cli.py", "tools/coursechef/state.py",
    ".claude/prompts/mini-sets-fix.md", ".claude/fix/inbox.jsonl", ".claude/fix/history.jsonl",
    ".claude/fix/history.md", ".claude/fix/others.md",
] + [f".claude/skills/mini-sets-{role}/SKILL.md"
     for role in ("session", "grader", "tutor", "progress", "special-lesson", "prepare", "fix")]


def frontmatter(text):
    assert text.startswith("---\n"), "SKILL.md must start with YAML frontmatter"
    head, _, body = text[4:].partition("\n---\n")
    return parse_yaml(head), body


def test_tree_is_complete_and_valid(course, run):
    missing = [p for p in EXPECTED if not (course.root / p).exists()]
    assert not missing, missing
    assert not (course.root / "tools" / "coursechef" / "__pycache__").exists()
    run("check")
    _, out = run("state", "show", "--json")
    s = as_json(out)
    assert s["unit_current"] == "01" and s["segment_current"] == "1.1"


def test_no_unrendered_placeholders_anywhere(course):
    for path in course.root.rglob("*"):
        if path.is_file() and path.suffix in (".md", ".yaml", ".txt") and "tools" not in path.parts:
            text = path.read_text(encoding="utf-8")
            assert not re.search(r"\{\{[>\w]", text), f"unrendered placeholder in {path}"


def test_skills_are_well_formed(course):
    for folder in (course.root / ".claude" / "skills").iterdir():
        meta, body = frontmatter((folder / "SKILL.md").read_text(encoding="utf-8"))
        assert meta["name"] == folder.name and re.fullmatch(r"[a-z0-9-]{1,64}", meta["name"])
        assert 80 < len(meta["description"]) <= 1024, folder.name
        assert "Use " in meta["description"], "the description must say when to use the skill"
        assert len(body) > 400


def test_the_session_skill_routes_in_both_languages(tmp_path, clock):
    """A skill is found by what the learner types, so its description carries the triggers in
    their language AND the English ones. Checked on a course that is not in English: against an
    English one the two sides of this are the same string, and the check would hold even if the
    learner's language never reached the description."""
    cfg = load_yaml(EXAMPLE / "proposal/course.yaml")
    cfg["learner"]["language"] = "es-AR"
    cfg_file = tmp_path / "spanish-course.yaml"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    dest = tmp_path / "spanish course"
    scaffold.new_course(str(cfg_file), str(EXAMPLE / "proposal/guide.md"),
                        str(EXAMPLE / "proposal/units.yaml"), dest,
                        locale_path=str(EXAMPLE / "proposal/locale.yaml"))
    course = Course(dest)
    session, _ = frontmatter((course.root / ".claude/skills/mini-sets-session/SKILL.md").read_text(encoding="utf-8"))
    es, en = load_yaml(course.locale_path), load_catalog(LOCALES / "en.yaml")
    assert es["language"] == "es-AR"
    for phrase in es["triggers"]["session"]:                     # triggers in the learner's language
        assert phrase in session["description"]
    assert en["triggers"]["session"][0] in session["description"]  # plus English: bilingual routing


def test_instructions_carry_course_data(course):
    text = (course.root / "CLAUDE.md").read_text(encoding="utf-8")
    assert "**en**" in text and "Sets and functions (mini course)" in text
    m = Messages.for_course(course)
    label = m.criterion_label(course.method["criteria"][0])
    # the instructions name the criterion by the label in the course's catalog, never by its id
    assert label == load_yaml(course.locale_path)["labels"]["criteria"]["exercises"]
    assert f"**{label}**" in text and "90 %" in text and "1–3–7–21" in text
    assert m.glossary()["card"]["term"] in text and m.msg("meta.language_name") in text
    assert "`membership_vs_subset`" in text and "mini-sets-fix" in text and "| `mini-sets-grader` |" in text


def test_generated_course_is_never_overwritten(course):
    with pytest.raises(StudyError, match="never overwritten"):
        scaffold.new_course(str(EXAMPLE / "proposal/course.yaml"), str(EXAMPLE / "proposal/guide.md"),
                            str(EXAMPLE / "proposal/units.yaml"), course.root)


def test_guide_must_exist_and_config_must_be_valid(tmp_path, clock):
    stub = tmp_path / "guide.md"
    stub.write_text("# todo\n", encoding="utf-8")
    with pytest.raises(StudyError, match="guide is empty or a stub"):
        scaffold.new_course(str(EXAMPLE / "proposal/course.yaml"), str(stub),
                            str(EXAMPLE / "proposal/units.yaml"), tmp_path / "a")
    bad = load_yaml(EXAMPLE / "proposal/course.yaml")
    bad["method"]["criteria"][0]["kind"] = "vibes"
    bad["course"]["id"] = "Mini Sets"
    cfg = tmp_path / "course.yaml"
    cfg.write_text(dump_yaml(bad), encoding="utf-8")
    with pytest.raises(StudyError) as e:
        scaffold.new_course(str(cfg), str(EXAMPLE / "proposal/guide.md"), str(EXAMPLE / "proposal/units.yaml"),
                            tmp_path / "b")
    assert "course.id" in str(e.value) and "kind must be one of" in str(e.value)
    assert not (tmp_path / "b" / "course.yaml").exists()


@pytest.mark.parametrize("modules", [["languages"], ["stem"], ["video"], ["stem", "video"]])
def test_every_module_generates_a_valid_course(tmp_path, clock, modules, capsys):
    # English: the only language with a catalog in the kit (any other needs the course's own translation)
    cfg = scaffold.draft_config("demo-course", "Demo: it's a \"test\"", "en-GB", modules, str(EXAMPLE / "material"))
    assert validate_config(normalize_config(cfg)) == []
    cfg_file = tmp_path / "course.yaml"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    dest = tmp_path / "out"
    scaffold.new_course(str(cfg_file), str(EXAMPLE / "proposal/guide.md"), str(EXAMPLE / "proposal/units.yaml"), dest)
    from coursechef import cli
    assert cli.main(["check", "--course", str(dest)]) == 0
    assert cli.main(["plan", "propose", "--course", str(dest)]) == 0
    claude = (dest / "CLAUDE.md").read_text(encoding="utf-8")
    for m in modules:
        assert f"{m.capitalize() if m != 'stem' else 'STEM'} module" in claude
    for folder in (dest / ".claude" / "skills").iterdir():
        meta, _ = frontmatter((folder / "SKILL.md").read_text(encoding="utf-8"))
        assert 'it\'s a "test"' in meta["description"]          # titles with quotes survive the YAML
    assert not re.search(r"\{\{[>\w]", claude)
    generated = Course(dest).config
    if "languages" in modules:
        assert generated["requires"] == ["audio"] and "dictation" in generated["method"]["sources"]
        assert [s["id"] for s in generated["method"]["protocol"]["daily"]] == ["note"]
        header = deps.read_header((dest / "tools" / "study.py").read_text(encoding="utf-8"))
        assert "miniaudio" in header            # the header is where a course declares its packages
    if modules == ["stem", "video"]:
        ids = [c["id"] for c in generated["method"]["criteria"]]
        assert ids == ["exercises", "problems", "explain_back", "recall"]
        locale = load_yaml(dest / "locale.yaml")
        assert locale["language"] == "en-GB"
        assert locale["triggers"]["session"] == load_catalog(LOCALES / "en.yaml")["triggers"]["session"]


def test_the_courses_tools_declare_exactly_the_extras_it_asked_for(course, tmp_path):
    """The generated `tools/study.py` carries a PEP 723 header, and that header is what decides
    the packages of every `uv run --script tools/study.py ...`: the course's extras, no more."""
    entry = course.root / "tools" / "study.py"
    text = entry.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env python3\n# /// script\n")
    assert deps.header_packages(text) == deps.packages(course.config.get("requires") or [])
    assert deps.header_packages(text) == ["pyyaml"]                 # the mini course needs no extra
    assert f'requires-python = "{deps.REQUIRES_PYTHON}"' in text and deps.REQUIRES_PYTHON == "==3.12.*"
    # an extra added to the method is in the header after the tools are refreshed, and only then
    raw = load_yaml(course.config_path)
    raw["requires"] = ["audio", "pdf"]
    course.config_path.write_text(dump_yaml(raw), encoding="utf-8")
    result = scaffold.upgrade_tools(course.root)
    assert result["declares"] == ["miniaudio", "pillow", "pypdf", "pypdfium2", "pyyaml"]
    assert deps.header_packages(entry.read_text(encoding="utf-8")) == result["declares"]
    # the kit's own entry point declares what generation needs (core + pdf), written the same way
    kit_header = deps.read_header((KIT / "core" / "study.py").read_text(encoding="utf-8"))
    assert kit_header == deps.script_header(["pdf"])


def test_upgrade_tools_and_render_leave_progress_alone(course, run):
    run("note", "info", "something happened")
    before = {p: p.read_bytes() for p in course.progress.iterdir() if p.is_file()}
    guide = course.guide.read_bytes()
    (course.root / "tools" / "KIT_VERSION").write_text("0.0.1\n", encoding="utf-8")
    result = scaffold.upgrade_tools(course.root)
    assert result["from"] == "0.0.1" and result["to"] == scaffold.kit_version()
    (course.root / "CLAUDE.md").write_text("stale", encoding="utf-8")
    scaffold.render_adapter(course.root)
    assert (course.root / "CLAUDE.md").read_text(encoding="utf-8").startswith("# Sets and functions")
    assert before == {p: p.read_bytes() for p in course.progress.iterdir() if p.is_file()}
    assert guide == course.guide.read_bytes()


def test_upgrade_tools_renames_a_course_from_before_the_rename(course):
    """A course generated when the package was still called by the kit's former name upgrades
    cleanly: the old package goes, the new one comes, its tools run, nothing else changes."""
    import shutil
    import subprocess
    import sys
    import os
    tools = course.root / "tools"
    legacy = tools / scaffold.LEGACY_PACKAGES[0]
    shutil.copytree(tools / "coursechef", legacy)
    shutil.rmtree(tools / "coursechef")
    entry = tools / "study.py"
    entry.write_text(entry.read_text(encoding="utf-8").replace("coursechef", scaffold.LEGACY_PACKAGES[0]),
                     encoding="utf-8")
    progress = {p.name: p.read_bytes() for p in course.progress.iterdir() if p.is_file()}
    scaffold.upgrade_tools(course.root)
    assert not legacy.exists() and (tools / "coursechef" / "cli.py").exists()
    assert "from coursechef import" in entry.read_text(encoding="utf-8")
    proc = subprocess.run([sys.executable, "-I", str(entry), "check", "--course", str(course.root)],
                          capture_output=True, text=True, env=dict(os.environ))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert {p.name: p.read_bytes() for p in course.progress.iterdir() if p.is_file()} == progress


def test_course_tools_run_isolated_from_the_kit(course):
    """The generated course is self-contained: its own copy of the tools, run with python -I."""
    import os
    import subprocess
    import sys
    env = dict(os.environ, STUDY_NOW="2026-03-02 10:00")
    proc = subprocess.run([sys.executable, "-I", str(course.root / "tools" / "study.py"), "brief"],
                          cwd=str(course.root), capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert as_json(proc.stdout.decode("utf-8"))["course"]["id"] == "mini-sets"
    proc = subprocess.run([sys.executable, "-I", str(course.root / "tools" / "study.py"), "scaffold", "new",
                           "--config", "x", "--guide", "x", "--index", "x", "--dest", "x"],
                          cwd=str(course.root), capture_output=True, env=env)
    assert proc.returncode != 0                                   # templates live in the kit only
    assert KIT.name  # silence unused import


# --------------------------------------------------------------------------- where the kit is (maintenance)

def test_doctor_names_the_study_py_that_was_run(course):
    tools = course.root / "tools" / "study.py"
    assert deps.run_command("doctor", script=tools).startswith('uv run --script "')
    assert deps.run_command("doctor", script=tools).endswith('tools/study.py" doctor')
    assert deps.run_command("scaffold render").endswith("core/study.py scaffold render")   # from the kit
    import subprocess
    import sys
    proc = subprocess.run([sys.executable, "-I", str(tools), "doctor", "--extras", "pdf", "--json"],
                          cwd=course.root, capture_output=True, text=True)
    report = json.loads(proc.stdout)
    assert report["kit"]["found"] is True and report["kit"]["path"] == KIT.as_posix()
    if report["fix"]:   # the mini course declares no `pdf`, so its header does not carry those packages
        assert "does not declare these packages" in report["fix"] and "pypdf" in report["fix"]
        assert "tools/study.py" in report["fix"] and "scaffold upgrade-tools" in report["fix"]


def test_set_kit_records_a_moved_kit(course, run, tmp_path, capsys):
    from coursechef import cli
    raw = load_yaml(course.config_path)
    assert raw["kit_root"] == KIT.as_posix()
    raw["kit_root"] = (tmp_path / "gone").as_posix()
    course.config_path.write_text(dump_yaml(raw), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(["doctor", "--extras", "", "--json", "--course", str(course.root)]) in (0, 1)
    kit = json.loads(capsys.readouterr().out)["kit"]
    assert kit["found"] is False and "scaffold set-kit" in kit["fix"]
    with pytest.raises(StudyError):
        cli.main(["scaffold", "set-kit", "--dest", str(course.root), "--kit", str(tmp_path)])
    _, out = run("scaffold", "set-kit", "--dest", course.root, "--kit", KIT)
    assert json.loads(out)["to"] == KIT.as_posix()
    assert load_yaml(course.config_path)["kit_root"] == KIT.as_posix()
    fix_skill = next((course.root / ".claude" / "skills").glob("*-fix/SKILL.md")).read_text(encoding="utf-8")
    assert f"{KIT.as_posix()}/core/study.py" in fix_skill
    events = course.events.read_bytes()
    run("check")
    assert course.events.read_bytes() == events            # nothing but course.yaml and the skills changed


# --------------------------------------------------------------------------- course inside its material

def nested_setup(tmp_path):
    """A copy of the example material with a proposal whose material_root points at it."""
    import shutil
    material = tmp_path / "my material"
    shutil.copytree(EXAMPLE / "material", material)
    cfg = load_yaml(EXAMPLE / "proposal/course.yaml")
    cfg["course"]["material_root"] = material.as_posix()
    config = tmp_path / "course.yaml"
    config.write_text(dump_yaml(cfg), encoding="utf-8")
    return material, config


def generate(config, dest, **kw):
    # No locale file: these tests are about where a course may live, and the English example needs none.
    return scaffold.new_course(str(config), str(EXAMPLE / "proposal/guide.md"), str(EXAMPLE / "proposal/units.yaml"),
                               dest, **kw)


def test_scaffold_new_accepts_a_course_inside_the_material(tmp_path, clock):
    from coursechef import inventory
    material, config = nested_setup(tmp_path)
    before = inventory.scan(material, probe_pdfs=False)
    dest = material / "my course"
    (dest / "_proposal").mkdir(parents=True)        # the proposal stage: only drafts so far
    for name in ("course.yaml", "units.yaml", "guide.md"):
        (dest / "_proposal" / name).write_text("draft\n", encoding="utf-8")
    during = inventory.scan(material, probe_pdfs=False)
    assert during["files"] == before["files"] and during["skipped_course_folders"] == ["my course"]
    assert generate(config, dest, dry_run=True)["valid"]
    generate(config, dest)
    assert (dest / "course.yaml").exists() and (dest / "tools" / "study.py").exists()
    after = inventory.scan(material, probe_pdfs=False)
    assert after["files"] == before["files"], "the nested course must never be inventoried as material"
    assert after["keys_detected"] == before["keys_detected"] and after["skipped_course_folders"] == ["my course"]


def test_inventory_ignores_a_nested_course_at_any_depth(tmp_path, clock):
    from coursechef import inventory
    material, config = nested_setup(tmp_path)
    before = [f["path"] for f in inventory.scan(material, probe_pdfs=False)["files"]]
    generate(config, material / "01_sets" / "course")
    scanned = inventory.scan(material, probe_pdfs=False)
    assert [f["path"] for f in scanned["files"]] == before
    assert scanned["skipped_course_folders"] == ["01_sets/course"]
    assert [f["path"] for f in inventory.scan(material, probe_pdfs=False, exclude=["02_functions"])["files"]] \
        == [p for p in before if not p.startswith("02_functions/")]


def test_a_course_is_never_the_material_folder_nor_inside_the_kit(tmp_path, clock):
    material, config = nested_setup(tmp_path)
    with pytest.raises(StudyError, match="is the material folder itself"):
        generate(config, material, dry_run=True)
    with pytest.raises(StudyError, match="inside the kit"):
        generate(config, KIT / "never-here", dry_run=True)
    assert not (KIT / "never-here").exists()
    problems = scaffold.location_problems(tmp_path / "course", KIT.parent.as_posix(), KIT)
    assert any("the kit" in p and "inside the material" in p for p in problems)
    assert scaffold.location_problems(material / "course", material.as_posix(), KIT) == []
