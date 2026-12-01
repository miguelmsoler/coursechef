"""File and console helpers shared by every coursechef command.

Design constraints (see docs/design.md, "Platform lessons"):
- Course folders are often synced between devices, and other programs (sync
  clients, antivirus scanners, editors) may hold a file open for a moment, so every
  read/write retries on transient locks and every full-file write is atomic
  (temp file + os.replace).
- Output is frequently piped and cut short (`| head`, `Select-Object -First`).
  A closed pipe is a normal way to stop, not an error.
- Paths contain spaces and non-ASCII characters; everything is UTF-8 without
  BOM and LF line endings.
"""
from __future__ import annotations

import datetime as dt
import errno
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

RETRIES = 8
CONFLICT_RE = re.compile(r"(conflicted copy|copia en conflicto|conflicto de|\(conflict\))", re.I)


class StudyError(Exception):
    """A user-facing error. `code` becomes the process exit code.

    1 = invalid usage or input; 2 = target not found; 3 = validation failed.
    """

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- time

def now() -> dt.datetime:
    """Real local time. STUDY_NOW ("YYYY-MM-DD HH:MM") overrides it for tests."""
    forced = os.environ.get("STUDY_NOW")
    if forced:
        return dt.datetime.strptime(forced, "%Y-%m-%d %H:%M")
    return dt.datetime.now().replace(second=0, microsecond=0)


def today() -> dt.date:
    return now().date()


def parse_date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(str(text))
    except ValueError as e:
        raise StudyError(f"invalid date {text!r} (expected YYYY-MM-DD)") from e


def stamp(moment: dt.datetime | None = None) -> str:
    return (moment or now()).strftime("%Y-%m-%d %H:%M")


# --------------------------------------------------------------------------- retrying I/O

def _retry(fn, what: str):
    delay = 0.1
    last: Exception | None = None
    for _ in range(RETRIES):
        try:
            return fn()
        except FileNotFoundError:
            raise
        except (PermissionError, OSError) as e:  # transient lock held by another program
            if isinstance(e, OSError) and e.errno not in (errno.EACCES, errno.EBUSY, errno.EPERM, 13, 32, 33, None):
                raise
            last = e
            time.sleep(delay)
            delay = min(delay * 2, 2.0)
    raise StudyError(
        f"could not {what} after {RETRIES} attempts ({last}). The file is probably held open by "
        f"another program (a sync client, an antivirus scanner, an editor); retry in a moment.", 3)


def read_text(path: Path | str) -> str:
    path = Path(path)
    data = _retry(lambda: path.read_bytes(), f"read {path}")
    return data.decode("utf-8-sig").replace("\r\n", "\n")


def atomic_write(path: Path | str, text: str) -> None:
    """Write the whole file or nothing. Never leaves a half-written file behind."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.replace("\r\n", "\n").encode("utf-8")

    def write():
        fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    _retry(write, f"write {path}")
    if _retry(lambda: path.read_bytes(), f"verify {path}") != data:
        raise StudyError(f"verification failed after writing {path}", 3)


def append_lines(path: Path | str, lines: list[str]) -> None:
    """Append lines to an append-only file, making sure it ends with a newline first."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(line.rstrip("\n") + "\n" for line in lines).encode("utf-8")

    def write():
        prefix = b""
        if path.exists() and path.stat().st_size:
            with open(path, "rb") as fh:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    prefix = b"\n"
        with open(path, "ab") as fh:
            fh.write(prefix + payload)
            fh.flush()
            os.fsync(fh.fileno())

    _retry(write, f"append to {path}")


class Lock:
    """Coarse lock so two sessions do not interleave a read-modify-write."""

    def __init__(self, target: Path, timeout: float = 15.0, stale: float = 120.0):
        self.path = Path(str(target) + ".lock")
        self.timeout, self.stale = timeout, stale

    def __enter__(self):
        deadline = time.time() + self.timeout
        self.path.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except (FileExistsError, PermissionError):
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale:
                        os.remove(self.path)
                        continue
                except OSError:
                    pass
                if time.time() > deadline:
                    raise StudyError(f"{self.path} is held by another process; retry in a moment", 3)
                time.sleep(0.15)

    def __exit__(self, *exc):
        try:
            os.remove(self.path)
        except OSError:
            pass


def scratch_dir(course_id: str | None = None) -> Path:
    """Where temporary files go (input files for --from, page images): outside the course
    folder, so a synced folder never carries them. COURSECHEF_TMP overrides the system temp dir."""
    base = Path(os.environ.get("COURSECHEF_TMP") or Path(tempfile.gettempdir()) / "coursechef")
    folder = base / course_id if course_id else base
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def find_conflicts(folder: Path | str) -> list[Path]:
    """Conflict copies a sync tool leaves when two devices wrote the same file at once
    (detected by the usual file-name patterns, in several languages)."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file() and CONFLICT_RE.search(p.name))


# --------------------------------------------------------------------------- YAML / JSON

def _yaml():
    try:
        import yaml  # type: ignore
    except ImportError as e:  # pragma: no cover
        raise StudyError("PyYAML is required: run this through uv, which installs what the script's "
                         "header declares (uv run --script <the study.py you just ran> ...)", 1) from e
    return yaml


def load_yaml(path: Path | str):
    return parse_yaml(read_text(path), str(path))


def parse_yaml(text: str, origin: str = "<input>"):
    yaml = _yaml()
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise StudyError(f"{origin} is not valid YAML: {e}", 3) from e


def dump_yaml(obj) -> str:
    return _yaml().safe_dump(obj, allow_unicode=True, sort_keys=False, width=100, default_flow_style=False)


def read_structured(path: str | None):
    """Read a JSON or YAML object from a UTF-8 file, or from stdin when path is '-'/None.

    Shells (PowerShell 5.1 in particular) strip inner quotes from arguments, so
    structured input always travels through a file or stdin, never an argument.
    """
    if path in (None, "-"):
        text = sys.stdin.buffer.read().decode("utf-8-sig")
        origin = "<stdin>"
    else:
        text, origin = read_text(path), str(path)
    text = text.strip()
    if not text:
        raise StudyError(f"{origin} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return parse_yaml(text, origin)


def dumps_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


# --------------------------------------------------------------------------- console

def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _pipe_closed(e: BaseException) -> bool:
    if isinstance(e, BrokenPipeError):
        return True
    return isinstance(e, OSError) and e.errno in (errno.EPIPE, errno.EINVAL) and not e.filename


def run(main) -> None:
    """Run a CLI main() mapping StudyError to exit codes and closed pipes to success."""
    setup_console()
    try:
        code = main()
        sys.stdout.flush()
    except StudyError as e:
        print(f"error: {e}", file=sys.stderr)
        code = e.code
    except OSError as e:
        if not _pipe_closed(e):
            raise
        try:
            sys.stdout = open(os.devnull, "w")
        except OSError:
            pass
        code = 0
    sys.exit(code or 0)
