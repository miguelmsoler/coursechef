"""Shared fixtures. Tests never touch the network, a real course or the user's home."""
import json
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "core"))

from coursechef import cli, scaffold  # noqa: E402
from coursechef.config import Course  # noqa: E402

EXAMPLE = KIT / "examples" / "mini-course"


@pytest.fixture
def clock(monkeypatch):
    """Set the 'real' time the tools see: clock('2026-03-02 10:00')."""
    def set_time(text):
        monkeypatch.setenv("STUDY_NOW", text)
    set_time("2026-03-02 10:00")
    return set_time


@pytest.fixture
def course(tmp_path, clock):
    """The mini course, freshly generated, with unit 01 extracted."""
    dest = tmp_path / "course dir with spaces ñ"
    # No catalog: the example course is in English, the kit's reference language. A test that
    # needs a course in another language generates its own with the catalog it wants.
    scaffold.new_course(str(EXAMPLE / "proposal" / "course.yaml"), str(EXAMPLE / "proposal" / "guide.md"),
                        str(EXAMPLE / "proposal" / "units.yaml"), dest)
    return Course(dest)


@pytest.fixture
def make_run(capsys, tmp_path):
    """Build a CLI runner bound to a course: make_run(course)('state', 'show').

    The runner cannot be tied to the shared course, because a test whose subject is the learner's
    language generates a course that speaks that language and has to drive that one instead.
    """
    def make(course):
        def call(*args, data=None, expect=0):
            argv = [str(a) for a in args]
            if data is not None:
                f = tmp_path / f"input-{len(list(tmp_path.glob('input-*')))}.json"
                f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                argv += ["--from", str(f)]
            argv += ["--course", str(course.root)]
            capsys.readouterr()
            try:
                code = cli.main(argv)
            except cli.StudyError as e:
                code, err = e.code, str(e)
                out = capsys.readouterr().out
                assert expect == code, f"{argv}: expected exit {expect}, got {code}: {err}"
                return code, err
            out = capsys.readouterr().out
            assert code == expect, f"{argv}: expected exit {expect}, got {code}: {out}"
            return code, out
        return call
    return make


@pytest.fixture
def run(course, make_run):
    """Run a CLI command in-process against the course: run('state', 'show') -> (code, stdout)."""
    return make_run(course)


def as_json(text):
    return json.loads(text)


def item(exercise, n, correct, **extra):
    base = {"type": "item", "source": "exercise", "exercise": str(exercise), "item": str(n),
            "response": "x", "key": "y", "correct": correct}
    base.update(extra)
    return base
