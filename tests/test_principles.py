"""Design principles enforced mechanically (docs/design.md).

1. Deterministic first: skills drive scripts; they never tell the model to edit data files.
2. Every command a template or document mentions really exists (no silent drift when the CLI
   or a skill changes).
3. Core is assistant-neutral; nothing personal or machine-specific is hardcoded.
4. Minimal installs: Python only.
"""
import argparse
import re
from pathlib import Path

import pytest

from conftest import KIT
from coursechef import cli

TEXT_SOURCES = [
    *sorted((KIT / "adapters").rglob("*.md")), *sorted((KIT / "modules").rglob("*.md")),
    *sorted((KIT / "core" / "templates").rglob("*.md")), *sorted((KIT / "skills").rglob("*.md")),
    *sorted((KIT / "docs").rglob("*.md")), KIT / "README.md",
    *sorted((KIT / "evals").rglob("*.md")), *sorted((KIT / "evals").rglob("*.yaml")),
]
TEXT_SOURCES = [p for p in TEXT_SOURCES if p.exists() and "results" not in p.parts]
SKILL_TEMPLATES = sorted((KIT / "adapters" / "claude" / "templates" / "skills").glob("*/SKILL.md"))
COMMAND_RE = re.compile(r"(?:\{\{tool\}\}|study\.py\"?) +([a-z][a-z-]*)(?: +([a-z][a-z_-]*))?")


def command_tree():
    parser = cli.build_parser()
    top = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    tree = {}
    for name, sub in top.choices.items():
        nested = [a for a in sub._actions if isinstance(a, argparse._SubParsersAction)]
        positional_choices = [a.choices for a in sub._actions if a.choices and not a.option_strings
                              and not isinstance(a, argparse._SubParsersAction)]
        tree[name] = set(nested[0].choices) if nested else (set(positional_choices[0]) if positional_choices else None)
    return tree


@pytest.mark.parametrize("path", TEXT_SOURCES, ids=lambda p: str(p.relative_to(KIT)))
def test_every_mentioned_command_exists(path):
    tree = command_tree()
    text = path.read_text(encoding="utf-8")
    for match in COMMAND_RE.finditer(text):
        command, action = match.group(1), match.group(2)
        assert command in tree, f"{path.name}: `study.py {command}` is not a command"
        if tree[command] and action and not action.isupper():
            assert action in tree[command], f"{path.name}: `study.py {command} {action}` is not a valid action"


@pytest.mark.parametrize("path", SKILL_TEMPLATES, ids=lambda p: p.parent.name)
def test_skills_drive_scripts_not_text_edits(path):
    text = path.read_text(encoding="utf-8")
    assert "{{tool}}" in text, "a skill must call the tools for state, logging and queries"
    for forbidden in ("old_string", "new_string", "Get-Date", "with Edit", "append with", "edit state.yaml",
                      "edit the state", "write to events.jsonl", "by counting"):
        assert forbidden not in text, f"{path.parent.name}: '{forbidden}' asks the model to do a script's job"
    assert "{{language}}" in text, "every skill states the learner's language"


def test_instruction_template_forbids_manual_edits_and_states_the_rules():
    text = (KIT / "adapters/claude/templates/CLAUDE.md").read_text(encoding="utf-8")
    for needle in ("If a script can do it, the script does it", "Never edit anything under `progress/`",
                   "Questions go at the end", "Gloss every method term", "never repairs the system",
                   "{{tool}} brief", "{{>claude_md}}", "asked **once**"):
        assert needle in text, needle


def test_core_is_assistant_neutral():
    for path in (KIT / "core").rglob("*"):
        if path.is_file() and path.suffix in (".py", ".md", ".yaml") and "__pycache__" not in path.parts:
            text = path.read_text(encoding="utf-8")
            for needle in ("CLAUDE.md", ".claude/", "SKILL.md", "Anthropic"):
                assert needle not in text, f"{path.relative_to(KIT)} mentions {needle}: that belongs in an adapter"


def test_nothing_personal_or_machine_specific():
    # absolute user-home paths (Windows, macOS, Linux) and e-mail addresses. `/home/linuxbrew/`
    # is not a person's home: it is Linuxbrew's fixed prefix, one of the places uv is installed.
    pattern = re.compile(r"\b[A-Za-z]:[\\/]+Users[\\/]+\w|/Users/\w|/home/(?!linuxbrew/)\w|"
                         r"\b[\w.+-]+@[\w-]+\.(com|org|net|io|edu)\b", re.I)
    for path in public_text_files():
        assert not pattern.search(path.read_text(encoding="utf-8", errors="replace")), path.relative_to(KIT)


PUBLIC_SUFFIXES = (".py", ".md", ".yaml", ".yml", ".json", ".txt", ".toml", ".cfg")


def published_paths():
    """What a clone or a zip of this repository would carry: the tracked files plus the new ones
    that are not ignored. Asked of the repository itself, so no list of local folders has to be
    kept in step with the ignore rules (a file ignored through .git/info/exclude counts too)."""
    import subprocess
    try:
        done = subprocess.run(["git", "-C", str(KIT), "ls-files", "-z", "--cached", "--others",
                               "--exclude-standard"], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:          # pragma: no cover - no git here
        pytest.skip(f"this guard reads the published file list from git, which did not run: {e}")
    if done.returncode != 0:                                    # pragma: no cover - not a clone
        pytest.skip("this guard reads the published file list from git; this is not a repository")
    return sorted(n for n in done.stdout.decode("utf-8", "replace").split("\0") if n)


def public_text_files():
    """Every text file that is published with the repository."""
    for name in published_paths():
        path = KIT / name
        if path.suffix in PUBLIC_SUFFIXES and path.is_file():
            yield path


def test_no_dependency_on_a_personal_setup():
    """The repository is public: nothing may assume one person's machine, sync provider or
    user-level assistant configuration. (Patterns are split so this file does not match itself.)"""
    provider = re.compile("drop" + "box", re.I)
    user_config = re.compile(r"~/\.claude/" + "CLAUDE" + r"\.md|global " + "CLAUDE" + r"\.md", re.I)
    allowed = {"examples/statistics-openstax/ATTRIBUTION.md"}
    for path in public_text_files():
        rel = path.relative_to(KIT).as_posix()
        if rel in allowed:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        assert not provider.search(text), f"{rel} mentions a specific sync provider"
        assert not user_config.search(text), f"{rel} depends on a user-level assistant configuration"


def test_python_is_the_only_runtime():
    """No shell, PowerShell, batch or JavaScript file is published: per-system logic lives inside
    Python scripts, with `os.name` / `sys.platform`. Asked of the published file list, which
    settles on its own what used to need exclusions by hand: a virtual environment (`uv run` from
    the root makes one, full of console scripts) is ignored, so it is not published, and so is
    everything else that is not part of what a user downloads."""
    published = published_paths()
    offenders = [name for name in published if Path(name).suffix in (".js", ".mjs", ".ts", ".ps1", ".sh", ".bat")]
    assert not offenders, offenders
    assert "package.json" not in published


# --------------------------------------------------------------------------- one install: uv

def test_every_script_header_pins_the_same_python():
    """Several files carry a PEP 723 header (the kit's entry point, a course's copy of it, the
    media player, the hook, the language examples), so the Python version exists in more than one
    place. Duplication that cannot be removed is enforced: every header asks for the same pin,
    and it is a pin (`==3.12.*`), not a floor -- with `>=3.12` uv downloads the newest CPython
    there is, which is not what a course was checked against."""
    from coursechef import deps
    assert deps.REQUIRES_PYTHON == f"=={deps.PINNED_PYTHON}.*"
    found = {}
    for path in public_text_files():
        if path.suffix != ".py":
            continue
        header = deps.read_header(path.read_text(encoding="utf-8", errors="replace"))
        if header:
            line = [ln for ln in header.splitlines() if "requires-python" in ln]
            found[path.relative_to(KIT).as_posix()] = line[0].split("=", 1)[1].strip() if line else None
    assert found, "no PEP 723 header anywhere: the scripts are run with `uv run --script`"
    for rel, declared in sorted(found.items()):
        assert declared == f'"{deps.REQUIRES_PYTHON}"', f"{rel} declares {declared}"
    must_declare = {"core/study.py", "core/coursechef/media.py",
                    "adapters/claude/templates/hooks/feedback_first.py"}
    assert must_declare <= set(found), f"these are run on their own and need a header: {must_declare - set(found)}"


DOCUMENT_REQUIRES_PYTHON_RE = re.compile(r"requires-python\s*=\s*[\"']?([^\"'`\s]+)")


def test_no_document_states_another_python_pin():
    """Every published document that writes `requires-python` writes what the code asks uv for,
    which is `deps.REQUIRES_PYTHON` and nowhere else. `docs/design.md` and
    `docs/pending-decisions.md` both recorded the floor `">=3.12"` as if it were the decision,
    which is the very mistake the decision avoids: a reader who trusts the document and
    "corrects" a header to match it sends every machine to the newest CPython there is. The
    guard above only reads `.py` headers, so prose escaped it. (`pyproject.toml` is not a
    document: it declares the project's own floor for the development environment, which is not
    the pin a script header asks uv for.)"""
    from coursechef import deps
    found = [(path.relative_to(KIT).as_posix(), declared)
             for path in public_text_files() if path.suffix == ".md"
             for declared in DOCUMENT_REQUIRES_PYTHON_RE.findall(path.read_text(encoding="utf-8", errors="replace"))]
    assert found, "no document states the Python the scripts ask for: the decision is written down somewhere"
    for rel, declared in sorted(found):
        assert declared == deps.REQUIRES_PYTHON, \
            f"{rel} states requires-python = {declared!r}; deps.REQUIRES_PYTHON is {deps.REQUIRES_PYTHON!r}"


def test_where_uv_can_be_is_written_in_one_place():
    """The places a hook, the generator and the model look for uv come from `deps.UV_PLACES` and
    nowhere else. The instruction file renders them ({{uv_places}}), so the only hand-written
    copy left is the generator's prose, and this keeps it honest: a list that drifts sends a hook
    looking in the wrong place, and the guard then switches itself off in silence."""
    from coursechef import deps
    places = deps.uv_prose_places()
    assert "/opt/homebrew/bin/uv" in places, "Homebrew on Apple silicon is where uv is on a modern Mac"
    assert len(set(places)) == len(places) >= 7
    claude_md = _template("CLAUDE.md")
    assert "{{uv_places}}" in claude_md and not any(p in claude_md for p in places), \
        "the instruction file renders the list; it never carries its own copy"
    prose = (KIT / "skills" / "course-generator" / "python-setup.md").read_text(encoding="utf-8")
    missing = [p for p in places if p not in prose]
    assert not missing, f"skills/course-generator/python-setup.md does not name {missing}"


def test_core_imports_only_stdlib_and_declared_packages():
    import ast
    import sys
    declared = {name for items in cli.deps.EXTRAS.values() for name, _, _ in items}
    for path in (KIT / "core" / "coursechef").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                assert name in sys.stdlib_module_names or name in declared or name == "coursechef", \
                    f"{path.name} imports {name}, which is neither stdlib nor declared in deps.EXTRAS"


def test_module_metadata_is_consistent():
    from coursechef import scaffold
    from coursechef.config import CRITERION_KINDS
    slots = {"claude_md", "session", "grader", "tutor", "special_lesson", "prepare"}
    for folder in (KIT / "modules").iterdir():
        if not folder.is_dir():
            continue
        meta = scaffold.load_module(folder.name)
        assert meta.get("summary")
        for frag in (folder / "fragments").glob("*.md"):
            assert frag.stem in slots, f"{frag}: unknown slot (templates only pull {sorted(slots)})"
        for crit in (meta.get("config", {}).get("method", {}).get("criteria") or []):
            assert crit["kind"] in CRITERION_KINDS and crit.get("label")


def test_every_slot_is_pulled_by_some_template():
    pulled = set()
    for path in (KIT / "adapters" / "claude" / "templates").rglob("*.md"):
        pulled |= set(re.findall(r"\{\{>(\w+)\}\}", path.read_text(encoding="utf-8")))
    used = {f.stem for f in (KIT / "modules").rglob("fragments/*.md")}
    assert used <= pulled, f"fragments never inserted anywhere: {used - pulled}"


def test_plugin_manifest_points_at_the_generator():
    import json
    manifest = json.loads((KIT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert re.fullmatch(r"[a-z0-9-]+", manifest["name"]) and not manifest["name"].startswith(("claude-", "anthropic-"))
    assert (KIT / "skills" / "course-generator" / "SKILL.md").exists()
    assert (KIT / "core" / "VERSION").read_text(encoding="utf-8").strip() == manifest["version"]
    assert Path(KIT / manifest["experimental"]["evals"]).is_dir()


def test_an_unfinished_question_is_still_logged():
    """e2e S1 (final live run): the session closed while the tutor was still giving hints and the
    learner's question never reached the log. Tutor and session skills now log it as open."""
    for role in ("tutor", "session"):
        text = (KIT / "adapters/claude/templates/skills" / role / "SKILL.md").read_text(encoding="utf-8")
        assert '"status": "open"' in text, role


def _template(rel):
    return (KIT / "adapters/claude/templates" / rel).read_text(encoding="utf-8")


def test_internal_hand_offs_never_reach_the_learner():
    """e2e S1 (live run): the tutor showed the learner an internal English line, "Hand over to
    grader.", echoing the session skill's own wording. Skills now name the skill to follow
    without a hand-off phrase, and the instructions forbid writing internal text to the learner."""
    sources = SKILL_TEMPLATES + sorted((KIT / "modules").glob("*/fragments/*.md"))
    for path in sources:
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\bhand(?:s|ing)?\s+(?:it\s+)?over\b", text, re.I), path
    claude_md = _template("CLAUDE.md")
    assert "Instructions are for you, never for the learner" in claude_md
    assert "Moving from one skill to another is invisible" in claude_md


def test_feedback_comes_first_then_the_record():
    """latin-20: when the learner hands something in, only what grading needs runs before the
    feedback; recording follows in the same turn and never delays it."""
    claude_md = _template("CLAUDE.md")
    assert "record first, then write" not in claude_md
    assert "Feedback first, then the record" in claude_md and "**before** any logging call" in claude_md
    assert "Recording is never sent to the background" in claude_md
    grader = _template("skills/grader/SKILL.md")
    assert "**Feedback first**" in grader and "then log (step 5)" in grader


def test_keys_are_read_through_the_command_that_says_correct_first():
    """grader-feedback-first: a rule read a turn earlier did not stop the model from grading into
    the events file and only reporting the record. The key is read through `unit key`, whose
    output carries the next move (the correction, as a message, before any recording call)."""
    grader = _template("skills/grader/SKILL.md")
    assert "{{tool}} unit key <unit id> --exercise N" in grader
    assert "read them only through" in grader
    assert "drafting the correction in your thinking, is not correcting" in " ".join(grader.split())
    assert "{{tool}} unit key" in _template("CLAUDE.md")
    assert "drafted in your thinking has NOT been sent" in cli.KEY_NEXT and "not a tool call" in cli.KEY_NEXT
    # prose alone did not hold (the correction stayed in the model's thinking): a hook enforces it
    claude_md = " ".join(_template("CLAUDE.md").split())
    assert "A project hook enforces it" in claude_md and "a correction drafted in your thinking" in claude_md
    assert (KIT / "adapters" / "claude" / "templates" / "hooks" / "feedback_first.py").exists()


def test_corrections_use_a_teachers_tone_without_losing_rigour():
    """latin-19: acknowledge what was achieved, errors as normal, concrete encouragement; never a
    bare verdict, never empty praise, same rigour and length."""
    claude_md = _template("CLAUDE.md")
    for phrase in ("A teacher's tone, not a scoresheet's", "Never open with a bare verdict",
                   "Warmth never costs rigour or length"):
        assert phrase in claude_md, phrase
    assert "A teacher's tone" in _template("skills/grader/SKILL.md")
    assert "A teacher's tone" in _template("skills/tutor/SKILL.md")


def test_card_corrections_never_give_another_card_away():
    """latin-17: an explanation never contains the answer of a card still pending in the batch;
    a hit after a give-away is recorded as conditioned; same-answer cards are deferred by the tool."""
    grader = _template("skills/grader/SKILL.md")
    assert "A correction never gives away a card still to come" in grader
    assert "pass|fail|conditioned" in grader and "`deferred`" in grader


def test_the_offer_to_advance_comes_from_the_tool():
    """latin-15 / portugues-08: the close offers the next session for today only when the tool
    says so (`advance_offer`), with its own line; while a plan is open, still no extras."""
    session = _template("skills/session/SKILL.md")
    assert "advance_offer" in session and "word for word" in session
    assert "No new work offered" not in session
    assert "While it is open, never\noffer extra work" in session


# --------------------------------------------------------------------------- the user only talks to Claude

DEVELOPER_HEADING = "## For developers and contributors"
# What a command looks like in prose or a code block. Case-sensitive: "Claude Code" is the product,
# `claude plugin ...` is a command.
USER_COMMAND_RE = re.compile(r"\bpython3?\s|study\.py|(?:^|\s|`)cd\s|\bclaude\s+[-a-z]|\bgit\s+[a-z]|\bpip\s+install|"
                             r"\bwinget\b|\bcurl\b|\bbrew\s|\bsudo\b|\buv\s+[a-z]|(?:^|\s|`)/plugin\b|--[a-z]")


def test_readme_user_sections_have_no_commands():
    """The learner uses only Claude Code and asks in words: commands live in the developer section."""
    text = (KIT / "README.md").read_text(encoding="utf-8")
    assert text.count(DEVELOPER_HEADING) == 1, "the README needs exactly one developer section"
    user, developer = text.split(DEVELOPER_HEADING)
    found = [line for line in user.splitlines() if USER_COMMAND_RE.search(line)]
    assert not found, f"commands in the README's user sections: {found}"
    for asked in ("Generate a course from", "Update this course's tools", "I want to study in", "I moved the kit"):
        assert asked in user, f"the README should show the user asking: {asked!r}"
    for command in ("scaffold upgrade-tools", "scaffold render", "scaffold set-language", "scaffold set-kit",
                    "-m pytest", "claude plugin install"):
        assert command in developer, f"the developer section should document `{command}`"


def test_readme_command_detector_catches_commands():
    for line in ("python core/study.py doctor", "cd /path/to/course", "run `claude plugin install x`",
                 "/plugin marketplace add .", "git pull", "pip install pyyaml", "use --dest"):
        assert USER_COMMAND_RE.search(line), line
    for line in ("Open Claude Code in the kit folder", "a handful of pip packages", "say \"what's on today\""):
        assert not USER_COMMAND_RE.search(line), line


def test_generator_installs_uv_with_permission():
    """uv is the only thing a user ever installs, and the generator installs it itself, after
    asking, on any of the three systems. No interpreter hunting and no second route: when uv
    cannot be installed the generation stops instead of falling back to a system Python."""
    skill = (KIT / "skills" / "course-generator" / "SKILL.md").read_text(encoding="utf-8")
    setup = (KIT / "skills" / "course-generator" / "python-setup.md").read_text(encoding="utf-8")
    assert "python-setup.md" in skill and "after asking permission" in skill
    assert "never types commands" in skill
    for needle in ("uv --version", "astral.sh/uv/install.ps1", "astral.sh/uv/install.sh", "winget install",
                   "Do not install anything before a yes", "~/.local/bin/uv",
                   r"%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe",
                   "uv run --script", "There is no second route", "doctor"):
        assert needle in setup, needle
    for gone in ("python --version", "python3 --version", "py -3 --version", "Microsoft Store",
                 "shared environment", "setup --extras"):
        assert gone not in setup, f"the interpreter search is deleted, not kept: {gone!r}"


def test_generator_accepts_a_course_inside_the_material_only_by_choice():
    skill = (KIT / "skills" / "course-generator" / "SKILL.md").read_text(encoding="utf-8")
    assert "never inside the material folder" not in skill
    assert "A subfolder of the material folder is fine" in skill and "never\n   propose it yourself" in skill
    readme = (KIT / "README.md").read_text(encoding="utf-8").split(DEVELOPER_HEADING)[0]
    assert "must not be inside" not in readme


def test_maintenance_skill_covers_what_the_learner_asks_in_words():
    fix = _template("skills/fix/SKILL.md")
    for command in ("scaffold upgrade-tools --dest .", "scaffold render --dest .", "scaffold set-language --dest .",
                    "scaffold set-kit --dest .", "claude plugin marketplace add"):
        assert command in fix, command
    assert "## What the learner asks for in words" in fix and "## The kit moved" in fix
    description = fix.split("\n---\n")[0]
    for phrase in ("update the course tools", "I want to study in English", "I moved the kit"):
        assert phrase in description, phrase


def test_courses_run_through_uv_and_find_it_off_the_path():
    """A session that started before uv was installed does not see it on its PATH; the course's
    instructions name the places an install leaves it instead of hunting for an interpreter.
    And when the guard hook could not run at all, the model says so rather than carrying on."""
    from coursechef import deps, scaffold
    from coursechef.config import normalize_config
    from coursechef.io import load_yaml
    claude_md = _template("CLAUDE.md")
    cfg = normalize_config(load_yaml(KIT / "examples" / "mini-course" / "proposal" / "course.yaml"))
    ctx = scaffold.build_context(cfg, [])
    assert ctx["tool"] == "uv run --script tools/study.py"
    assert ctx["uv_places"] == ", ".join(f"`{p}`" for p in deps.uv_prose_places())
    assert "runs through uv" in claude_md and "{{uv_places}}" in claude_md
    for gone in ("python3", "py -3", "~/.coursechef/venv"):
        assert gone not in claude_md, f"the interpreter fallbacks are deleted: {gone!r}"
    assert "guards_off" in claude_md, "a guard that could not run must reach the learner"
    assert "Requests about the system, not the studying" in claude_md
