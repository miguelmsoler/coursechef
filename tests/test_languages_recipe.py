"""The languages recipe is knowledge for the generator: a course that is not a language course gets
nothing of it, a language course gets only the module's defaults and fragments (the generator, not
`scaffold`, copies example scripts), and the recipe, examples and schemas stay consistent."""
import ast
import re
import sys

from conftest import EXAMPLE, KIT
from coursechef import deps, scaffold
from coursechef.config import Course
from coursechef.io import dump_yaml

MODULE = KIT / "modules" / "languages"
NEEDLES = ("phonetics", "dictation_build", "audio_review_queue", "pair_queue", "tts_build", "recipe/00", "modules/languages",
           "input_substitutions")


# A PEP 723 header is static text, so the speech scripts' headers cannot be derived from
# deps.EXTRAS["speech"] when they run; this test is what ties them together. Every package of the
# speech group is either declared by those headers (the synthesis engine they run by default) or
# listed here with the reason it is not. A package added to the group fails the next test until
# someone decides which of the two it is.
SPEECH_IN_HEADERS = {"edge-tts"}
SPEECH_NOT_IN_HEADERS = {"faster-whisper": "optional recogniser, large; tts_build.py asks for it with `uv run --with` "
                                           "and the learner's approval (recipe/20-tts.md)"}


def test_speech_script_headers_follow_the_speech_group():
    """The speech group in deps.EXTRAS, the headers of tts_build.py and dictation_build.py and the
    list above were three hand-kept copies of one set; adding a package to the group updated none of
    them and nothing said so. Headers cannot be derived at run time, so this fails instead, naming the
    package and the two places to decide."""
    group = {pip for _, pip, _ in deps.EXTRAS["speech"]}
    undecided = group - SPEECH_IN_HEADERS - set(SPEECH_NOT_IN_HEADERS)
    assert not undecided, (f"{sorted(undecided)} joined the speech group in deps.EXTRAS but no script header says "
                           f"whether it belongs: add it to the `dependencies` of modules/languages/examples/"
                           f"tts_build.py and dictation_build.py and to SPEECH_IN_HEADERS here, or to "
                           f"SPEECH_NOT_IN_HEADERS with the reason")
    stale = (SPEECH_IN_HEADERS | set(SPEECH_NOT_IN_HEADERS)) - group
    assert not stale, f"{sorted(stale)} left the speech group in deps.EXTRAS: remove it from the headers and from this test"
    assert not SPEECH_IN_HEADERS & set(SPEECH_NOT_IN_HEADERS)
    for name in ("tts_build.py", "dictation_build.py"):
        declared = set(deps.header_packages((MODULE / "examples" / name).read_text(encoding="utf-8")))
        assert declared & group == SPEECH_IN_HEADERS, (
            f"{name} declares {sorted(declared & group)} from the speech group, this test says "
            f"{sorted(SPEECH_IN_HEADERS)}")
        assert declared - group == set(deps.packages([])), f"{name} declares something besides the speech group and core"


def course_text(root):
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in root.rglob("*") if p.is_file() and p.suffix in (".md", ".yaml", ".txt", ".json")
            and "tools" not in p.relative_to(root).parts}


def language_course(tmp_path):
    cfg = scaffold.draft_config("lang-demo", "Demo", "en", ["languages"], str(EXAMPLE / "material"),
                                target_language="it")
    cfg_file = tmp_path / "course.yaml"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    dest = tmp_path / "lang"
    args = (str(cfg_file), str(EXAMPLE / "proposal/guide.md"), str(EXAMPLE / "proposal/units.yaml"))
    assert scaffold.new_course(*args, tmp_path / "dry", dry_run=True)["valid"]   # the new defaults validate
    scaffold.new_course(*args, dest)
    return dest


def test_a_course_that_is_not_a_language_course_gets_nothing_of_it(course):
    assert not (course.root / "scripts").exists() and not (course.root / "data").exists()
    assert "languages" not in (course.config.get("module_config") or {})
    for rel, text in course_text(course.root).items():
        for needle in NEEDLES:
            assert needle not in text, f"{rel} mentions {needle!r}"


def test_a_language_course_gets_defaults_and_fragments_but_no_scripts(tmp_path, clock):
    dest = language_course(tmp_path)
    assert not (dest / "scripts").exists() and not (dest / "data").exists()   # copied by the generator only
    langs = Course(dest).config["module_config"]["languages"]
    assert langs["target_language"] == "it" and langs["audio"]["review_offsets"] == [[1, 1], [3, 3], [7, 6]]
    assert langs["notation"] == {"distinctive_is_error": True, "input_substitutions": []}
    grader = (dest / ".claude/skills/lang-demo-grader/SKILL.md").read_text(encoding="utf-8")
    assert "dictation_build.py" in grader and '"reason": "media_defect"' in grader and '"item": "3"' in grader
    assert "whole sentence" in grader and "tagged once" in grader
    rendered = "\n".join(course_text(dest).values())
    assert "{{tool}}" not in rendered and "audio play" not in rendered and "--window" not in rendered
    assert "media play FILE --start S --end E" in rendered


def test_the_generator_follows_a_module_recipe_and_every_recipe_file_exists():
    skill = (KIT / "skills/course-generator/SKILL.md").read_text(encoding="utf-8")
    assert "recipe/00-overview.md" in skill
    overview = (MODULE / "recipe/00-overview.md").read_text(encoding="utf-8")
    for name in re.findall(r"`(\d\d-[a-z-]+\.md)`", overview):
        assert (MODULE / "recipe" / name).exists(), name


def test_every_script_the_recipe_names_exists_and_has_tests():
    text = "\n".join(p.read_text(encoding="utf-8") for p in (MODULE / "recipe").glob("*.md"))
    text += "\n".join(p.read_text(encoding="utf-8") for p in (MODULE / "fragments").glob("*.md"))
    named = set(re.findall(r"\b([a-z_]+)\.py\b", text)) - {"study", "media", "lang_examples_support"}
    assert named, "the recipe names no script"
    tests = "\n".join(p.read_text(encoding="utf-8") for p in (MODULE / "examples/tests").glob("test_*.py"))
    for name in named:
        assert (MODULE / "examples" / f"{name}.py").exists(), f"{name}.py is named but not in examples/"
        if name != "course_link":   # exercised through the scripts that use it
            assert re.search(rf"^import {name}\b", tests, re.M), f"{name}.py has no test"
    assert (MODULE / "examples/tests/lang_examples_support.py").exists()


def test_examples_import_only_the_standard_library_at_load_time():
    """Third-party packages are imported lazily (inside functions), so a script loads anywhere."""
    siblings = {p.stem for p in (MODULE / "examples").glob("*.py")}
    for path in (MODULE / "examples").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                assert name in sys.stdlib_module_names or name in siblings, f"{path.name} imports {name} at load"


def test_speech_packages_the_recipe_uses_are_declared_or_documented():
    declared = {pip for items in deps.EXTRAS.values() for _, pip, _ in items}
    assert {"edge-tts", "faster-whisper"} <= declared
    tts = (MODULE / "recipe/20-tts.md").read_text(encoding="utf-8")
    assert "piper-tts" in tts and "63 MB" in tts and "480 MB" in tts       # the optional local voice, with sizes
    pron = (MODULE / "recipe/40-pronunciation.md").read_text(encoding="utf-8")
    for size in ("0.5 GB", "1.3 GB", "1–2 GB", "5 GB"):
        assert size in pron, size


def test_copied_scripts_run_in_a_course_with_python_isolated(tmp_path, clock):
    """Once copied to <course>/scripts/, a script finds the course's tools and its own siblings
    under `python -I`. Each one is run the way the course's own tools are, `uv run --script
    scripts/<name>.py`, so it carries its own PEP 723 header and needs no environment to exist."""
    import os
    import shutil
    import subprocess
    from coursechef import deps
    dest = language_course(tmp_path)
    shutil.copytree(MODULE / "examples", dest / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    core = deps.packages([])                                        # what every script that reads YAML declares
    runnable = {"pair_queue.py": core, "audio_review_queue.py": core, "phonetics_validate.py": core, "wer.py": [],
                "tts_build.py": sorted({*core, *SPEECH_IN_HEADERS}),
                "dictation_build.py": sorted({*core, *SPEECH_IN_HEADERS})}
    for name, packages in runnable.items():
        text = (dest / "scripts" / name).read_text(encoding="utf-8")
        assert sorted(deps.header_packages(text)) == packages, name
        assert f'requires-python = "{deps.REQUIRES_PYTHON}"' in text, name
    # course_link.py is imported by the others, never run: no header, and no environment hook
    link = (dest / "scripts" / "course_link.py").read_text(encoding="utf-8")
    assert deps.read_header(link) is None and "shared environment" not in link

    env = dict(os.environ, STUDY_NOW="2026-03-02 10:00")
    for args in (["pair_queue.py", "show"], ["audio_review_queue.py", "due"]):
        done = subprocess.run([sys.executable, "-I", str(dest / "scripts" / args[0]), *args[1:]], cwd=str(tmp_path),
                              capture_output=True, text=True, env=env, timeout=120)
        assert done.returncode == 0, done.stderr
    done = subprocess.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider", "scripts/tests"],
                          cwd=str(dest), capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-2000:]                 # the copied tests pass inside the course


def test_doctor_tells_a_broken_uv_from_a_missing_one(monkeypatch, tmp_path):
    """With uv present but failing, "install uv" is useless advice: the report must name the binary
    that was found and what it said, and differ from the report for no uv at all."""
    broken = tmp_path / "uv"
    broken.write_text("#!/bin/sh\necho 'dyld: library not loaded' >&2\nexit 3\n", encoding="utf-8")
    broken.chmod(0o755)
    monkeypatch.setattr(deps, "find_uv", lambda: str(broken))
    report = deps.doctor([])
    assert report["ok"] is False and report["uv"]["found"] is True and report["uv"]["version"] is None
    assert "code 3" in report["uv"]["error"] and "dyld: library not loaded" in report["uv"]["error"]
    assert str(broken) in report["fix"] and "dyld: library not loaded" in report["fix"]
    assert not report["fix"].startswith("install uv")
    shown = deps.format_doctor(report)
    assert f"FOUND at {broken}" in shown and "CANNOT RUN" in shown and "NOT FOUND" not in shown


def test_upgrade_tools_still_refreshes_when_course_yaml_is_unreadable(tmp_path):
    """upgrade-tools is the repair path (deps.packages_fix sends people to it), so a course.yaml with
    invalid YAML must not stop it: the tools are refreshed keeping the header they had, and the
    result says what it could not read."""
    import shutil
    from coursechef.io import StudyError
    dest = tmp_path / "c"
    (dest / "tools").mkdir(parents=True)
    (dest / "tools" / "study.py").write_text(
        deps.set_header("print('old')\n", ["pdf"]), encoding="utf-8")
    (dest / "course.yaml").write_text("course: {id: 'x\n  broken: [", encoding="utf-8")
    result = scaffold.upgrade_tools(dest)
    assert "course.yaml could not be read" in result["warning"] and "pypdf" in result["warning"]
    text = (dest / "tools" / "study.py").read_text(encoding="utf-8")
    assert "print('old')" not in text and deps.header_packages(text) == deps.packages(["pdf"])
    assert result["declares"] == deps.packages(["pdf"]) and (dest / "tools" / "coursechef").is_dir()
    # with no study.py to read either, it falls back to the core packages
    shutil.rmtree(dest / "tools")
    result = scaffold.upgrade_tools(dest)
    assert result["declares"] == deps.packages([]) and "only the core packages" in result["warning"]
