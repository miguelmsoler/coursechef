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
