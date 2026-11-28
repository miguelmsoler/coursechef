"""Dependencies: one runtime (Python), one environment, one command to fix it.

Principle (docs/design.md, "Minimal installs"): the standard library first;
pip-installable packages with wheels when needed; no Node, no browser plugins,
no system binaries in the required path. Python itself is the one prerequisite;
when it is missing, the assistant installs it with the learner's permission
(skills/course-generator/python-setup.md), and everything else is installed here. Packages are grouped in extras that a
course declares in course.yaml (`requires:`), and `study.py setup` installs
exactly those into a single virtual environment shared by every course.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

from .io import StudyError

MIN_PYTHON = (3, 9)

# extra -> [(import name, pip name, why)]
EXTRAS: dict[str, list[tuple[str, str, str]]] = {
    "core": [("yaml", "pyyaml", "read and write the course's YAML files")],
    "pdf": [("pypdf", "pypdf", "PDF structure, outline and text layer"),
            ("pypdfium2", "pypdfium2", "render PDF pages as images (replaces poppler/pdftoppm)"),
            ("PIL", "pillow", "save page images")],
    "audio": [("miniaudio", "miniaudio", "play audio segments from the terminal (no external player)")],
    "speech": [("edge_tts", "edge-tts", "text-to-speech for dictations (languages module, optional)"),
               ("faster_whisper", "faster-whisper", "speech recognition for pronunciation checks (optional)")],
}
NO_VENV = ("this Python cannot create a virtual environment with pip (some Linux distributions ship it "
           "without the venv module, e.g. without the python3-venv package); use a Python that can, such as "
           "one installed with uv, and run setup with it")
OPTIONAL_BINARIES = {"pdftoppm": "fallback PDF renderer (not needed when pypdfium2 is installed)",
                     "ffmpeg": "only to cut or convert media by hand"}


def venv_dir() -> Path:
    return Path(os.environ.get("COURSECHEF_VENV") or Path.home() / ".coursechef" / "venv")


def venv_python(folder: Path | None = None) -> Path:
    folder = folder or venv_dir()
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_shared_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == venv_dir().resolve()
    except OSError:
        return False


def reexec_in_venv(script: str, argv: list[str]) -> None:
    """If the shared environment exists and we are not in it, run the same command there.
    Skills can then always call plain `python tools/study.py ...`."""
    if os.environ.get("COURSECHEF_NO_REEXEC") or in_shared_venv():
        return
    python = venv_python()
    if not python.exists() or (argv and argv[0] == "setup"):
        return
    env = dict(os.environ, COURSECHEF_NO_REEXEC="1")
    sys.exit(subprocess.call([str(python), "-I", script, *argv], env=env))


def invoked_script() -> Path:
    """The `study.py` that is running: the one next to this package (core/study.py in the kit,
    tools/study.py in a course)."""
    return Path(__file__).resolve().parents[1] / "study.py"


def shown_path(path: Path) -> str:
    """A path as the user should type it: relative to the current folder when it is inside it,
    with forward slashes, quoted when it contains spaces."""
    try:
        text = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (ValueError, OSError):
        text = path.resolve().as_posix()
    return f'"{text}"' if " " in text else text


def setup_command(extras: list[str], script: Path | None = None) -> str:
    wanted = ",".join(e for e in extras if e != "core") or "core"
    return f"python {shown_path(script or invoked_script())} setup --extras {wanted}"


def missing(extras: list[str]) -> dict[str, list[tuple[str, str, str]]]:
    out: dict[str, list[tuple[str, str, str]]] = {}
    for extra in extras:
        if extra not in EXTRAS:
            raise StudyError(f"unknown extra {extra!r}; known: {sorted(EXTRAS)}")
        lacking = [item for item in EXTRAS[extra] if importlib.util.find_spec(item[0]) is None]
        if lacking:
            out[extra] = lacking
    return out


def doctor(extras: list[str], script: Path | None = None) -> dict:
    """What is installed, what is missing, and the single command that fixes it (naming the
    `study.py` that was run: the kit's before a course exists, the course's inside one)."""
    extras = list(dict.fromkeys(["core", *extras]))
    lacking = missing(extras)
    python_ok = sys.version_info >= MIN_PYTHON
    report = {
        "python": {"version": ".".join(map(str, sys.version_info[:3])), "ok": python_ok,
                   "executable": sys.executable},
        "environment": {"shared_venv": str(venv_dir()), "exists": venv_python().exists(),
                        "active": in_shared_venv()},
        "extras": {e: {"ok": e not in lacking,
                       "missing": [{"package": pip, "why": why} for _, pip, why in lacking.get(e, [])]}
                   for e in extras},
        "optional_binaries": {name: {"found": bool(shutil.which(name)), "why": why}
                              for name, why in OPTIONAL_BINARIES.items()},
        "ok": python_ok and not lacking,
        "fix": None,
    }
    if lacking:
        report["fix"] = setup_command(extras, script)
    elif not python_ok:
        report["fix"] = f"install Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer"
    return report


def format_doctor(report: dict) -> str:
    lines = [f"Python {report['python']['version']}: {'ok' if report['python']['ok'] else 'TOO OLD'}",
             f"Shared environment: {report['environment']['shared_venv']} "
             f"({'active' if report['environment']['active'] else 'present' if report['environment']['exists'] else 'not created'})"]
    for extra, info in report["extras"].items():
        if info["ok"]:
            lines.append(f"[{extra}] ok")
        else:
            for m in info["missing"]:
                lines.append(f"[{extra}] MISSING {m['package']}: {m['why']}")
    for name, info in report["optional_binaries"].items():
        lines.append(f"(optional) {name}: {'found' if info['found'] else 'not found'} ({info['why']})")
    kit = report.get("kit")
    if kit is not None:
        if kit["found"]:
            lines.append(f"Kit (for maintenance): {kit['path']}")
        else:
            lines.append(f"Kit (for maintenance): {kit['path'] or 'not recorded'} NOT FOUND. Only the maintenance "
                         f"session needs it; to record where it is now:\n  {kit['fix']}")
    lines.append("Everything needed is installed." if report["ok"] else f"Fix with one command:\n  {report['fix']}")
    return "\n".join(lines)


def setup(extras: list[str], upgrade: bool = False) -> dict:
    """Create the shared virtual environment if needed and install the extras into it."""
    extras = list(dict.fromkeys(["core", *extras]))
    for extra in extras:
        if extra not in EXTRAS:
            raise StudyError(f"unknown extra {extra!r}; known: {sorted(EXTRAS)}")
    folder = venv_dir()
    python = venv_python(folder)
    created = False
    if not python.exists():
        folder.parent.mkdir(parents=True, exist_ok=True)
        try:
            venv.EnvBuilder(with_pip=True, clear=False).create(str(folder))
        except (OSError, subprocess.CalledProcessError) as e:
            shutil.rmtree(folder, ignore_errors=True)   # a half-made environment would look ready
            raise StudyError(NO_VENV + f" ({e})", 3) from e
        if not python.exists():
            shutil.rmtree(folder, ignore_errors=True)
            raise StudyError(NO_VENV, 3)
        created = True
    packages = sorted({pip for extra in extras for _, pip, _ in EXTRAS[extra]})
    cmd = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--quiet"]
    if upgrade:
        cmd.append("--upgrade")
    proc = subprocess.run(cmd + packages, capture_output=True, text=True)
    if proc.returncode != 0:
        raise StudyError(f"pip failed installing {packages}:\n{proc.stderr.strip()[-1500:]}", 3)
    return {"venv": str(folder), "created": created, "installed": packages, "python": str(python)}
