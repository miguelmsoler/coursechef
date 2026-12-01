"""Dependencies: uv is the only thing a user installs, and every command runs through it.

Principle (docs/design.md, "Minimal installs"): the standard library first; pip-installable
packages with wheels when needed; no Node, no browser plugins, no system binaries in the
required path. uv is the single prerequisite: when it is missing the assistant installs it with
the learner's permission (skills/course-generator/python-setup.md), and uv brings the
interpreter and the packages by itself.

Each `study.py` carries a PEP 723 inline metadata header with the Python it needs and the
packages it may import, so `uv run --script <path> <command>` resolves them per run from uv's
cache: nothing is written into a course folder and there is no environment to create, activate
or repair. Packages are grouped in extras that a course declares in course.yaml (`requires:`);
the generator writes that course's header from them (`scaffold._copy_tools`).
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .io import StudyError

# The Python every script asks uv for, as an exact minor version: a floor (">=3.12") is not a
# pin, and uv then downloads the newest CPython there is (measured on a clean Debian container:
# ">=3.12" fetched 3.15.2). Pinning keeps every machine on the version the packages were checked
# against, and uv installs it when the machine has none.
PINNED_PYTHON = "3.12"
REQUIRES_PYTHON = f"=={PINNED_PYTHON}.*"
# The floor for running the tools by hand, outside uv (the pin above is what the header asks for).
MIN_PYTHON = tuple(int(part) for part in PINNED_PYTHON.split("."))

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
OPTIONAL_BINARIES = {"pdftoppm": "fallback PDF renderer (not needed when pypdfium2 is installed)",
                     "ffmpeg": "only to cut or convert media by hand"}

UV_DOCS = "https://docs.astral.sh/uv/getting-started/installation/"

# Every place uv can be, in the order to try, after the PATH itself: a session that started
# before uv was installed does not see it on its PATH, and each installer puts it somewhere else.
# Written as the documentation writes them ($HOME, %LOCALAPPDATA%); `uv_candidates()` turns them
# into real paths and `uv_shell_candidates()` into what a POSIX shell understands.
#
# ONE list. The project hooks' shell command (adapters/claude/adapter.py), the instructions the
# model reads and the generator's prose all come from here, because two hand-kept copies of a
# list like this drift, and a hook that looks in the wrong place disables its guard in silence.
UV_PLACES: tuple[tuple[str, str], ...] = (
    ("$HOME/.local/bin/uv", "the official installer"),
    ("$HOME/.local/bin/uv.exe", "the official installer on Windows"),
    ("/opt/homebrew/bin/uv", "Homebrew on Apple silicon"),
    ("/usr/local/bin/uv", "Homebrew on Intel Macs, and manual installs on Linux"),
    ("$HOME/.cargo/bin/uv", "an install through cargo"),
    ("/home/linuxbrew/.linuxbrew/bin/uv", "Linuxbrew"),
    ("%LOCALAPPDATA%\\Microsoft\\WinGet\\Links\\uv.exe", "the winget link on Windows"),
)


def uv_shell_candidates() -> list[str]:
    """UV_PLACES as a POSIX shell expands them (what a project hook puts in its command line)."""
    out = []
    for place, _ in UV_PLACES:
        if place.startswith("%"):
            variable, _, rest = place[1:].partition("%")
            place = f"${variable}" + rest.replace("\\", "/")
        out.append(place)
    return out


def uv_prose_places() -> list[str]:
    """UV_PLACES as prose names them (`~` for the home folder), to keep documents in step."""
    return [place.replace("$HOME/", "~/") for place, _ in UV_PLACES]


def uv_candidates() -> list[Path]:
    """UV_PLACES as real paths on this machine, skipping the ones whose variable is not set."""
    out = []
    for place, _ in UV_PLACES:
        if place.startswith("$HOME/"):
            out.append(Path.home() / place[len("$HOME/"):])
        elif place.startswith("%"):
            variable, _, rest = place[1:].partition("%")
            value = os.environ.get(variable)
            if value:
                out.append(Path(value) / rest.replace("\\", "/").lstrip("/"))
        else:
            out.append(Path(place))
    return out

HEADER_RE = re.compile(r"(?m)^# /// script\n(?:#[^\n]*\n)*?# ///\n")


def find_uv() -> str | None:
    """uv as a command to run: the uv that is already running us, else the PATH, else wherever an
    install left it (UV_PLACES).

    uv exports `UV` with the full path of the binary it is running as -- verified to survive a
    reduced PATH, which is what a hook-launched process gets. Under this kit's contract everything
    runs through uv, so that variable is an exact answer where the list below is only a search;
    asking for it first also sidesteps separator and extension differences on Windows."""
    running = os.environ.get("UV")
    if running:
        try:
            if Path(running).is_file():
                return running
        except OSError:
            pass
    found = shutil.which("uv")
    if found:
        return found
    for path in uv_candidates():
        try:
            if path.is_file() and (os.name == "nt" or os.access(path, os.X_OK)):
                return str(path)
        except OSError:
            continue
    return None


def uv_probe(uv: str | None = None) -> tuple[str | None, str | None]:
    """Run `uv --version`: (version, None) when uv answers, (None, why) when the binary exists but
    cannot be run (it fails, hangs or is not executable), (None, None) when there is no uv."""
    uv = uv or find_uv()
    if not uv:
        return None, None
    try:
        done = subprocess.run([uv, "--version"], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return None, "it did not answer `--version` within 30 seconds"
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"it could not be started: {e}"
    if done.returncode != 0:
        said = (done.stderr or done.stdout or "").strip().splitlines()
        return None, f"`--version` exited with code {done.returncode}" + (f": {said[0]}" if said else "")
    parts = done.stdout.split()
    version = parts[1] if len(parts) > 1 and parts[0] == "uv" else (done.stdout.strip() or None)
    return (version, None) if version else (None, "`--version` printed nothing")


def uv_version(uv: str | None = None) -> str | None:
    """The version uv reports ("0.12.18"), or None when uv cannot be run at all."""
    return uv_probe(uv)[0]


def known_extras(extras: list[str]) -> list[str]:
    """`core` first, then the course's own, each one checked against EXTRAS."""
    out = list(dict.fromkeys(["core", *extras]))
    for extra in out:
        if extra not in EXTRAS:
            raise StudyError(f"unknown extra {extra!r}; known: {sorted(EXTRAS)}")
    return out


def packages(extras: list[str]) -> list[str]:
    """The pip names a script that uses these extras must declare in its header."""
    return sorted({pip for extra in known_extras(extras) for _, pip, _ in EXTRAS[extra]})


def extras_declared_by(pips: list[str]) -> list[str]:
    """The extras whose packages a header already declares in full (what a header says about the
    course's `requires:` when course.yaml cannot be read)."""
    return [extra for extra in EXTRAS if extra != "core" and all(pip in pips for _, pip, _ in EXTRAS[extra])]


def script_header(extras: list[str]) -> str:
    """The PEP 723 inline metadata block that makes a `study.py` runnable with `uv run --script`."""
    names = ", ".join(f'"{pip}"' for pip in packages(extras))
    return ("# /// script\n"
            f'# requires-python = "{REQUIRES_PYTHON}"\n'
            f"# dependencies = [{names}]\n"
            "# ///\n")


DEPENDENCIES_RE = re.compile(r"(?m)^#\s*dependencies\s*=\s*\[([^\]]*)\]")


def read_header(text: str) -> str | None:
    match = HEADER_RE.search(text)
    return match.group(0) if match else None


def header_packages(text: str) -> list[str] | None:
    """The pip names a script's PEP 723 header declares, None when it carries no header."""
    header = read_header(text)
    if header is None:
        return None
    found = DEPENDENCIES_RE.search(header)
    return [p.strip().strip("\"'") for p in found.group(1).split(",") if p.strip()] if found else []


def declared_packages(script: Path | None = None) -> list[str] | None:
    """What the `study.py` being reported on declares, read from the file itself: the header is
    the only thing that decides which packages a run has."""
    try:
        return header_packages((script or invoked_script()).read_text(encoding="utf-8"))
    except OSError:
        return None


def set_header(text: str, extras: list[str]) -> str:
    """The same script with its PEP 723 header replaced by the one these extras need."""
    header = script_header(extras)
    if HEADER_RE.search(text):
        return HEADER_RE.sub(lambda _: header, text, count=1)
    lines = text.split("\n")
    at = 1 if lines and lines[0].startswith("#!") else 0     # after the shebang, before the docstring
    return "\n".join(lines[:at]) + ("\n" if at else "") + header + "\n".join(lines[at:])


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


def run_command(args: str = "<command>", script: Path | None = None) -> str:
    """How every command is run: `uv run --script <the study.py that is running> <command>`."""
    return f"uv run --script {shown_path(script or invoked_script())} {args}".rstrip()


def missing(extras: list[str]) -> dict[str, list[tuple[str, str, str]]]:
    out: dict[str, list[tuple[str, str, str]]] = {}
    for extra in known_extras(extras):
        lacking = [item for item in EXTRAS[extra] if importlib.util.find_spec(item[0]) is None]
        if lacking:
            out[extra] = lacking
    return out


def packages_fix(undeclared: dict[str, list[str]], script: Path | None = None) -> str:
    """What to do when a package cannot be imported. Two different causes, and the header of the
    `study.py` that ran says which: a package it declares is missing only because the command was
    not run through uv; a package it does not declare will never arrive until the extra that
    brings it is in the course's `requires:` and the tools are refreshed."""
    if undeclared:
        named = "; ".join(f"{extra}: {', '.join(pips)}" for extra, pips in undeclared.items())
        return (f"the header of {shown_path(script or invoked_script())} does not declare these packages "
                f"({named}); add the extra to `requires:` in course.yaml and refresh the tools with "
                f"`scaffold upgrade-tools --dest .` from the kit")
    return f"run it through uv: {run_command('<command>', script)}"


def extra_fix(extra: str, script: Path | None = None) -> str:
    """The one thing to do when the packages of one extra cannot be imported, for the error
    message of a command that needs them."""
    pips = [pip for _, pip, _ in EXTRAS[extra]]
    header = declared_packages(script)
    lacking = [pip for pip in pips if pip not in header] if header is not None else []
    return packages_fix({extra: lacking} if lacking else {}, script)


def doctor(extras: list[str], script: Path | None = None) -> dict:
    """Is the machine ready? uv and the Python it pins, the packages this course's header brings,
    and the one thing to do when something is missing (naming the `study.py` that was run: the
    kit's before a course exists, the course's inside one)."""
    extras = known_extras(extras)
    lacking = missing(extras)
    uv = find_uv()
    version, uv_error = uv_probe(uv)
    python_ok = sys.version_info >= MIN_PYTHON
    header = declared_packages(script)
    undeclared = {extra: [pip for _, pip, _ in items if header is not None and pip not in header]
                  for extra, items in lacking.items()}
    undeclared = {extra: pips for extra, pips in undeclared.items() if pips}
    report = {
        # `found`: a uv binary exists. `error` appears only when it exists and cannot be run.
        "uv": {"found": bool(uv), "path": uv, "version": version, "install": UV_DOCS,
               **({"error": uv_error} if uv and not version else {})},
        "python": {"pinned": PINNED_PYTHON, "requires": REQUIRES_PYTHON, "ok": python_ok,
                   "version": ".".join(map(str, sys.version_info[:3])), "executable": sys.executable},
        "declares": header,
        "extras": {e: {"ok": e not in lacking,
                       "declared": header is None or all(pip in header for _, pip, _ in EXTRAS[e]),
                       "missing": [{"package": pip, "why": why} for _, pip, why in lacking.get(e, [])]}
                   for e in extras},
        "optional_binaries": {name: {"found": bool(shutil.which(name)), "why": why}
                              for name, why in OPTIONAL_BINARIES.items()},
        "ok": bool(version) and python_ok and not lacking,
        "fix": None,
    }
    if uv and not version:
        # installed but broken: installing it again is the wrong advice, the binary and its error are the data
        report["fix"] = (f"uv is installed at {uv} but cannot be run ({uv_error}); run `{uv} --version` to see it "
                         f"yourself, then repair or reinstall uv: {UV_DOCS}")
    elif not version:
        report["fix"] = f"install uv, the only prerequisite: {UV_DOCS}"
    elif lacking:
        report["fix"] = packages_fix(undeclared, script)
    elif not python_ok:
        report["fix"] = (f"run it through uv ({run_command('<command>', script)}): the header asks for "
                         f"Python {REQUIRES_PYTHON} and uv installs {PINNED_PYTHON} when the machine has "
                         f"no such version")
    return report


# A deterministic guard an assistant installs in a course (a hook, a wrapper) appends one line
# here when it could not run at all. Core does not know which guards exist -- that is the
# adapter's business -- but it does report that one of them was off, because a guard that stops
# silently is worse than no guard: nothing looks wrong and the rule it enforces is simply gone.
GUARD_LOG = ".guard-off.log"


def guard_report(root: Path | str) -> list[dict]:
    """What the guards of this course recorded about themselves, for `doctor`."""
    path = Path(root) / GUARD_LOG
    try:
        lines = [ln.strip() for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return []
    if not lines:
        return []
    detail = (f"{len(lines)} call(s) ran with a guard disabled, first {lines[0]!r}, last {lines[-1]!r} "
              f"(recorded in {path.name})")
    return [{"name": "course guards", "ok": False, "path": str(path), "entries": len(lines), "detail": detail,
             "fix": (f"the guard could not run: make uv findable (install it: {UV_DOCS}) and then delete "
                     f"{shown_path(path)} to clear this report")}]


def with_guards(report: dict, guards: list[dict]) -> dict:
    """Fold the assistant's own deterministic guards into the report (the adapter knows them;
    core only passes them through). A guard that is not running makes `doctor` fail: one that
    stopped silently is exactly what this is for."""
    report["guards"] = guards
    broken = [g for g in guards if not g.get("ok")]
    if broken:
        report["ok"] = False
        report["fix"] = report["fix"] or broken[0].get("fix")
    return report


def format_doctor(report: dict) -> str:
    uv = report["uv"]
    python = report["python"]
    if uv["version"]:
        uv_line = f"uv {uv['version']} at {uv['path']}"
    elif uv["found"]:
        uv_line = f"uv: FOUND at {uv['path']} BUT IT CANNOT RUN ({uv.get('error')})"
    else:
        uv_line = f"uv: NOT FOUND (tried the PATH and {', '.join(uv_prose_places())})"
    lines = [uv_line,
             f"Python {python['pinned']} pinned by the script headers ({python['requires']}); "
             f"this run: {python['version']}" + ("" if python["ok"] else " TOO OLD")]
    for extra, info in report["extras"].items():
        if info["ok"]:
            lines.append(f"[{extra}] ok")
        else:
            for m in info["missing"]:
                state = "MISSING" if info["declared"] else "NOT IN THE HEADER:"
                lines.append(f"[{extra}] {state} {m['package']}: {m['why']}")
    for name, info in report["optional_binaries"].items():
        lines.append(f"(optional) {name}: {'found' if info['found'] else 'not found'} ({info['why']})")
    for guard in report.get("guards") or []:
        lines.append(f"Guard {guard['name']}: ok" if guard.get("ok")
                     else f"Guard {guard['name']}: NOT RUNNING. {guard.get('detail', '')}")
    kit = report.get("kit")
    if kit is not None:
        if kit["found"]:
            lines.append(f"Kit (for maintenance): {kit['path']}")
        else:
            lines.append(f"Kit (for maintenance): {kit['path'] or 'not recorded'} NOT FOUND. Only the maintenance "
                         f"session needs it; to record where it is now:\n  {kit['fix']}")
    lines.append("Everything needed is installed." if report["ok"] else f"Fix with one command:\n  {report['fix']}")
    return "\n".join(lines)
