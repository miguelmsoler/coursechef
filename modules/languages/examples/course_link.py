"""The link between a language course's own scripts and the course's tools.

Copied into <course>/scripts/ together with any script that reads the course or keeps a queue in
`progress/state.yaml`. It never writes the state file itself: it goes through the course's own
`tools/coursechef` package (the same lock, validation and atomic write as `tools/study.py`).

Layout assumed: <course>/scripts/<this file>, <course>/tools/coursechef/, <course>/course.yaml.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

NAMESPACE = "languages"


def course_root(given: str | None = None) -> Path:
    """The course folder: the one given, else the parent of scripts/ when it holds course.yaml,
    else the nearest folder upwards from the working directory that holds course.yaml."""
    if given:
        return Path(given).resolve()
    here = Path(__file__).resolve().parent.parent
    if (here / "course.yaml").exists():
        return here
    for folder in (Path.cwd().resolve(), *Path.cwd().resolve().parents):
        if (folder / "course.yaml").exists():
            return folder
    raise SystemExit("no course.yaml found: run inside the course or pass --course DIR")


def use_shared_environment(script: str) -> None:
    """Run this script again inside the course's shared environment (where `study.py setup`
    installed the extras: PyYAML, speech packages), as `tools/study.py` does. No-op when that
    environment does not exist, when already inside it, or with COURSECHEF_NO_REEXEC set."""
    folder = Path(script).resolve().parent.parent / "tools"
    if not (folder / "coursechef").is_dir():
        return
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    from coursechef import deps     # standard library only: safe before the re-exec
    deps.reexec_in_venv(str(Path(script).resolve()), sys.argv[1:])


def tools(root: Path):
    """The course's `coursechef` package (imported from <course>/tools when it is there)."""
    folder = Path(root) / "tools"
    if (folder / "coursechef").is_dir() and str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    import coursechef.config as config
    import coursechef.io as io
    import coursechef.state as state
    import coursechef.units as units
    return config, io, state, units


def course(root: Path, cfg: dict | None = None):
    config, _, _, _ = tools(root)
    return config.Course(root, cfg)


def language_config(root: Path) -> dict:
    """module_config.languages of course.yaml (empty when the course has none)."""
    return ((course(root).config.get("module_config") or {}).get(NAMESPACE)) or {}


def read_namespace(root: Path, key: str, default=None):
    _, _, state, _ = tools(root)
    data = state.load(course(root, {}))
    return ((data.get("modules") or {}).get(NAMESPACE) or {}).get(key, default)


def write_namespace(root: Path, key: str, value, dry_run: bool = False) -> None:
    """state.modules.languages.<key> = value, through the course's state module."""
    _, _, state, units = tools(root)
    c = course(root, {})
    order = units.unit_ids(units.load_index(c)) or None
    with state.Session(c, order, dry_run) as s:
        s.state.setdefault("modules", {}).setdefault(NAMESPACE, {})[key] = value


def unit_order(root: Path) -> list[str]:
    _, _, _, units = tools(root)
    return units.unit_ids(units.load_index(course(root, {})))


def units_with_audio(root: Path) -> set[str]:
    """Units of the index with at least one audio resource (theirs or a segment's)."""
    _, _, _, units = tools(root)
    found = set()
    for unit in units.load_index(course(root, {})).get("units", []):
        parts = [unit, *(unit.get("segments") or [])]
        for part in parts:
            if part.get("audio") or any((r or {}).get("role") == "audio" for r in part.get("resources") or []):
                found.add(str(unit["id"]))
    return found


def today(root: Path):
    _, io, _, _ = tools(root)
    return io.today()


def write_text(path: Path, text: str) -> None:
    """Whole file or nothing, LF line endings, UTF-8."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    tmp.replace(path)


def read_structured(path: str):
    """JSON, or YAML when PyYAML is available, from a UTF-8 file ('-' = stdin)."""
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        import yaml
        return yaml.safe_load(text)


def emit(data) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
