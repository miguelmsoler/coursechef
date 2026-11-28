"""Shared fixtures. Tests never touch the network, a real course or the user's home."""
import json
import os
import sys
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "core"))
os.environ["COURSECHEF_NO_REEXEC"] = "1"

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
    scaffold.new_course(str(EXAMPLE / "proposal" / "course.yaml"), str(EXAMPLE / "proposal" / "guide.md"),
                        str(EXAMPLE / "proposal" / "units.yaml"), dest,
                        locale_path=str(EXAMPLE / "proposal" / "locale.yaml"))
    return Course(dest)


@pytest.fixture
def run(course, capsys, tmp_path):
    """Run a CLI command in-process against the course: run('state', 'show') -> (code, stdout)."""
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


def as_json(text):
    return json.loads(text)


def item(exercise, n, correct, **extra):
    base = {"type": "item", "source": "exercise", "exercise": str(exercise), "item": str(n),
            "response": "x", "key": "y", "correct": correct}
    base.update(extra)
    return base
