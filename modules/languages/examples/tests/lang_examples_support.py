"""Shared helpers for the example scripts' tests: they run in the kit and, once copied, in a course.

No network, no models, no real course: a throwaway course folder is built in a temp directory.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("COURSECHEF_NO_REEXEC", "1")   # tests never re-run themselves elsewhere

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent                      # kit: modules/languages/examples; course: <course>/scripts
sys.path.insert(0, str(SCRIPTS))


def _tools_folder() -> Path:
    for candidate in (SCRIPTS.parent / "tools", SCRIPTS.parents[2] / "core"):   # a course, then the kit
        if (candidate / "coursechef").is_dir():
            return candidate
    raise RuntimeError("no coursechef package found next to the scripts")


TOOLS = _tools_folder()
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def make_course(root: Path, units: list[tuple[str, bool]], languages: dict | None = None) -> Path:
    """A minimal course folder: course.yaml, sources/units.yaml (unit id, has audio) and a state."""
    import yaml
    from coursechef import state
    from coursechef.config import Course
    root.mkdir(parents=True, exist_ok=True)
    (root / "course.yaml").write_bytes(
        yaml.safe_dump({"module_config": {"languages": languages or {}}}).encode("utf-8"))
    index = {"meta": {}, "units": [
        {"id": uid, "order": n, "title": f"unit {uid}",
         "resources": [{"role": "audio", "file": f"track{uid}.mp3"}] if audio else []}
        for n, (uid, audio) in enumerate(units, 1)]}
    (root / "sources").mkdir(exist_ok=True)
    (root / "sources" / "units.yaml").write_bytes(yaml.safe_dump(index).encode("utf-8"))
    state.save(Course(root, {}), state.new_state(units[0][0]), [u for u, _ in units])
    return root


def crlf_files(root: Path) -> list[str]:
    return [p.relative_to(root).as_posix() for p in sorted(Path(root).rglob("*"))
            if p.is_file() and p.suffix in {".txt", ".json", ".yaml", ".md"} and b"\r\n" in p.read_bytes()]
