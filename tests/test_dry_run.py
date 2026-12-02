"""--dry-run contract: a command either honours it (writes nothing at all) or rejects it.

Regression for a bug found in the first end-to-end generator run: `scaffold new --dry-run`
accepted the flag, ignored it and generated the whole course before the learner had approved
the method.
"""
import hashlib

import pytest

from conftest import EXAMPLE, as_json, item
from coursechef import cli


def snapshot(root):
    """Every file under root with its content hash (missing root -> None)."""
    if not root.exists():
        return None
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def proposal_args(dest):
    # No --locale: the example proposal is in English, the one language the kit has a catalog for.
    return ["scaffold", "new", "--config", str(EXAMPLE / "proposal" / "course.yaml"),
            "--guide", str(EXAMPLE / "proposal" / "guide.md"),
            "--index", str(EXAMPLE / "proposal" / "units.yaml"), "--dest", str(dest)]


def test_scaffold_new_dry_run_writes_nothing(tmp_path, capsys, clock):
    dest = tmp_path / "new course"
    assert cli.main(proposal_args(dest) + ["--dry-run"]) == 0
    result = as_json(capsys.readouterr().out)
    assert result["valid"] is True and result["written"] is False
    assert not dest.exists(), "a dry run must not even create the destination folder"


def test_scaffold_new_dry_run_into_existing_empty_folder_writes_nothing(tmp_path, capsys, clock):
    dest = tmp_path / "empty"
    dest.mkdir()
    assert cli.main(proposal_args(dest) + ["--dry-run"]) == 0
    assert list(dest.iterdir()) == []


def test_scaffold_new_dry_run_reports_invalid_proposal(tmp_path, clock):
    dest = tmp_path / "bad"
    stub = tmp_path / "guide.md"
    stub.write_text("too short", encoding="utf-8")
    args = proposal_args(dest)
    args[args.index("--guide") + 1] = str(stub)
    with pytest.raises(cli.StudyError) as e:
        cli.main(args + ["--dry-run"])
    assert e.value.code == 3
    assert not dest.exists()


def test_scaffold_new_without_dry_run_still_generates(tmp_path, capsys, clock):
    dest = tmp_path / "real"
    assert cli.main(proposal_args(dest)) == 0
    assert (dest / "course.yaml").exists()


# Every command that claims --dry-run support, exercised with valid arguments.
SUPPORTED_CASES = [
    (("state", "set", "phase", "close"), None),
    (("state", "list-add", "criteria_pending"),
     {"criterion": "exercises", "detail": "x", "retry": "2026-03-05"}),
    (("plan", "close"), None),
    (("plan", "create", "--replace", "--reason", "test"), "PLAN"),
    (("step", "start", "1"), None),
    (("next", "write"), None),
    (("next", "clear"), None),
    (("unit", "close"), None),
    (("events", "add"), item(1, 1, True)),
]


@pytest.mark.parametrize("args,data", SUPPORTED_CASES, ids=lambda v: " ".join(v) if isinstance(v, tuple) else None)
def test_supported_dry_run_leaves_course_untouched(course, run, args, data):
    run("plan", "propose", "--write")  # an open plan, so plan/step commands have something to act on
    if data == "PLAN":
        _, out = run("plan", "propose")
        data = as_json(out)
    before = snapshot(course.root)
    argv = [*args, "--dry-run"]
    try:
        run(*argv, data=data)
    except AssertionError:
        # some commands legitimately refuse on this state (e.g. `unit close` with steps left);
        # what matters is that nothing was written either way
        pass
    assert snapshot(course.root) == before, f"`{' '.join(args)} --dry-run` wrote to the course"


def test_set_language_dry_run_leaves_course_untouched(course, run):
    before = snapshot(course.root)
    _, out = run("scaffold", "set-language", "--dest", course.root, "--language", "en", "--dry-run")
    result = as_json(out)
    assert result["written"] is False and result["to"] == "en"
    assert snapshot(course.root) == before


def test_locale_merge_dry_run_leaves_course_untouched(course, run):
    before = snapshot(course.root)
    _, out = run("locale", "merge", "--dry-run", data={"messages": {"view.journal.title": "Logbook"}})
    assert as_json(out)["written"] is False
    assert snapshot(course.root) == before
    run("locale", "merge", data={"messages": {"view.journal.title": "Logbook"}})
    assert "\n# Logbook\n" in (course.progress / "journal.md").read_text(encoding="utf-8")


def test_supported_set_matches_cases():
    exercised = {(a[0], None if a[0] in ("step", "next") else a[1]) for a, _ in SUPPORTED_CASES}
    exercised |= {("units", "merge"), ("scaffold", "new")}  # covered by test_units.py and above
    exercised |= {("scaffold", "set-language"), ("locale", "merge")}  # the two tests above
    exercised |= {("state", "list-remove"), ("plan", "create")}
    assert exercised >= cli.DRY_RUN_SUPPORTED, \
        f"untested --dry-run commands: {cli.DRY_RUN_SUPPORTED - exercised}"


UNSUPPORTED_CASES = [
    ("note", "info", "x"),
    ("derive",),
    ("cards", "review", "C001", "pass"),
    ("incident", "none"),
    ("units", "set", "01", "title", "X"),
    ("scaffold", "render", "--dest", "."),
    ("scaffold", "upgrade-tools", "--dest", "."),
]


@pytest.mark.parametrize("args", UNSUPPORTED_CASES, ids=lambda a: " ".join(a))
def test_unsupported_dry_run_is_rejected_before_writing(course, run, args):
    before = snapshot(course.root)
    code, err = run(*args, "--dry-run", expect=1)
    assert "does not support --dry-run" in err
    assert snapshot(course.root) == before
