"""The console audio player: a fallback for the browser player of `media.py`.

`study.py audio play FILE --start S --end E --window` opens the browser player (media.py: the
browser's own controls, a segment, playlists, a confirmation that it started). Without
`--window`, or with `--window --prefer console`, this module plays in the terminal with the
`miniaudio` package (extra `audio`): Enter pause, r replay, b and n back and forward 5 s,
l loop, s and f slower and faster (the pitch drops with the speed), q quit. Files are decoded in
memory (paths with accents work). Without miniaudio the file goes to the operating system's
player, without segments. It never stops silently: the status line says when the segment ended.
The state machine is plain Python and tested without a device; docs/media.md lists the rest.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import threading
from pathlib import Path

from .io import StudyError

RATE = 22050
SPEEDS = [0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3]
STEP_S = 5
KEYS = {"": "pause", "r": "replay", "b": "back", "n": "forward", "l": "loop", "s": "slower", "f": "faster",
        "q": "quit"}


def segment_bounds(total_frames: int, rate: int, start: float | None, end: float | None) -> tuple[int, int]:
    """Frame range for [start, end) seconds, clamped to the file."""
    a = int(max(0.0, start or 0.0) * rate)
    b = total_frames if end is None else int(max(0.0, end) * rate)
    a = min(a, total_frames)
    b = min(max(b, a), total_frames)
    if a >= b:
        raise StudyError("the requested segment is empty (check start/end against the file length)")
    return a, b


def nearest_speed(speed: float) -> float:
    return min(SPEEDS, key=lambda s: abs(s - speed))


def check_segment(start: float | None, end: float | None) -> tuple[float, float | None]:
    """Seconds as given on the command line, checked before any player opens."""
    begin = float(start or 0.0)
    if begin < 0 or (end is not None and float(end) <= begin):
        raise StudyError("the requested segment is empty or reversed (end must be after start)", 1)
    return begin, None if end is None else float(end)


def _messages(m):
    if m is not None:
        return m
    from .locale import Messages
    return Messages()


# --------------------------------------------------------------------------- the console player

class PlayerState:
    """Position, speed, pause and loop of one segment, with no device: what every control does."""

    def __init__(self, samples, start: float | None, end: float | None, speed: float = 1.0,
                 loop: bool = False, rate: int = RATE):
        self.samples = samples
        self.rate = rate
        self.a, self.b = segment_bounds(len(samples), rate, start, end)
        self.pos = self.a
        self.speed = nearest_speed(speed)
        self.paused = False
        self.loop = loop
        self.finished = threading.Event()
        self.speed_changed = False

    def command(self, key: str) -> bool:
        """Apply one control (a console key: Enter, r, b, n, l, s, f, q). False means quit."""
        key = key.strip().lower()
        if key not in KEYS:
            return True
        action = KEYS[key]
        if action == "quit":
            return False
        if action == "pause":
            self.paused = not self.paused
        elif action == "replay":
            self.pos, self.paused = self.a, False
            self.finished.clear()
        elif action == "back":
            self.pos = max(self.a, self.pos - STEP_S * self.rate)
            self.finished.clear()
        elif action == "forward":
            self.pos = min(self.b, self.pos + STEP_S * self.rate)
        elif action == "loop":
            self.loop = not self.loop
            if self.loop:
                self.finished.clear()
        elif action in ("slower", "faster"):
            i = SPEEDS.index(self.speed) + (-1 if action == "slower" else 1)
            new = SPEEDS[max(0, min(len(SPEEDS) - 1, i))]
            self.speed_changed = new != self.speed
            self.speed = new
        return True

    def take(self, frames: int):
        """The next `frames` samples to play (silence while paused or finished). At the end of
        the segment it starts again when looping, else it is finished."""
        if self.paused:
            return self.samples[0:0], frames
        if self.pos >= self.b:
            if self.loop:
                self.pos = self.a
            else:
                self.finished.set()
                return self.samples[0:0], frames
        chunk = self.samples[self.pos:min(self.pos + frames, self.b)]
        self.pos += len(chunk)
        return chunk, frames - len(chunk)

    def status(self, m=None) -> str:
        m = _messages(m)
        line = m.msg("audio.status", speed=f"{self.speed:g}")
        if self.finished.is_set():
            line += " " + m.msg("audio.segment_end")
        elif self.paused:
            line += " " + m.msg("audio.paused")
        if self.loop:
            line += " " + m.msg("audio.looping")
        return line


def miniaudio_available() -> bool:
    return importlib.util.find_spec("miniaudio") is not None


class Player:
    """A PlayerState wired to a miniaudio playback device."""

    def __init__(self, path: Path, start: float | None, end: float | None, speed: float, loop: bool = False):
        import miniaudio  # type: ignore
        self.miniaudio = miniaudio
        # Decode from memory, not by file name: the C decoder cannot open paths with accents on Windows.
        try:
            decoded = miniaudio.decode(path.read_bytes(), output_format=miniaudio.SampleFormat.SIGNED16,
                                       nchannels=1, sample_rate=RATE)
        except miniaudio.DecodeError as e:
            raise StudyError(f"cannot decode {path.name} ({e}); supported: mp3, wav, flac, ogg/vorbis", 3) from e
        self.state = PlayerState(decoded.samples, start, end, speed, loop)
        self.device = None

    def _stream(self):
        required = yield b""
        while True:
            chunk, pad = self.state.take(required)
            required = yield chunk.tobytes() + bytes(pad * 2)

    def _open(self):
        if self.device is not None:
            self.device.close()
        try:
            self.device = self.miniaudio.PlaybackDevice(output_format=self.miniaudio.SampleFormat.SIGNED16,
                                                        nchannels=1, sample_rate=int(RATE * self.state.speed))
        except self.miniaudio.MiniaudioError as e:
            raise StudyError(f"no audio output device could be opened ({e}); check that speakers or headphones "
                             f"are connected and not used exclusively by another program", 3) from e
        stream = self._stream()
        next(stream)
        self.device.start(stream)

    def command(self, key: str) -> bool:
        keep = self.state.command(key)
        if self.state.speed_changed:
            self.state.speed_changed = False
            self._open()
        return keep

    def run(self, interactive: bool, m=None) -> None:
        m = _messages(m)
        self._open()
        try:
            if not interactive:
                self.state.finished.wait()
                return
            print(m.msg("audio.help"))
            while True:
                print(f"  {self.state.status(m)} > ", end="", flush=True)
                line = sys.stdin.readline()
                if not line or not self.command(line):
                    return
        finally:
            if self.device is not None:
                self.device.close()


# --------------------------------------------------------------------------- the system player

def open_with_os(path: Path) -> str:
    """Last resort: the operating system's default player (no segment control).

    Every system's way of asking can simply not be there: a Linux container without `xdg-open`
    (where this crashed with an uncaught FileNotFoundError), a stripped-down macOS image without
    `open`, a Windows file type with nothing registered. That is a clean failure with a reason,
    like the browser path, never a traceback in the middle of a study session."""
    if os.name == "nt":
        opener = "the Windows shell (os.startfile)"
    elif sys.platform == "darwin":
        opener = "open"
    else:
        opener = "xdg-open"
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen([opener, str(path)])
    except (OSError, ValueError) as e:
        raise StudyError(f"no player could be opened for {path.name}: this system could not run {opener} ({e}); "
                         f"install the `audio` extra (add it to `requires:` in course.yaml) to play here in "
                         f"the terminal, or open the file by hand", 3) from e
    return "os-default"


# --------------------------------------------------------------------------- entry points

def play(path: str | Path, start: float | None = None, end: float | None = None, speed: float = 1.0,
         interactive: bool = True, loop: bool = False, m=None) -> str:
    """Play here, in the terminal. Returns the backend used: 'miniaudio' or 'os-default'."""
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    check_segment(start, end)
    if not miniaudio_available():
        return open_with_os(path)
    Player(path, start, end, speed, loop).run(interactive, m)
    return "miniaudio"


def console_command(script: str, path: str | Path, start: float | None, end: float | None, speed: float,
                    loop: bool, course: str | None) -> list[str]:
    """The command line of the console player in a window of its own."""
    args = [sys.executable, "-I", script, "audio", "play", str(path), "--speed", str(speed)]
    if start is not None:
        args += ["--start", str(start)]
    if end is not None:
        args += ["--end", str(end)]
    if loop:
        args.append("--loop")
    if course:
        args += ["--course", str(course)]
    return args


def play_in_console_window(script: str, path: str | Path, start: float | None, end: float | None, speed: float,
                           loop: bool = False, course: str | None = None) -> str:
    """The console player in a console window of its own (Windows), so the chat session stays free;
    elsewhere the operating system's player. Returns the backend."""
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    check_segment(start, end)
    if miniaudio_available() and os.name == "nt":
        subprocess.Popen(console_command(script, path, start, end, speed, loop, course),
                         creationflags=subprocess.CREATE_NEW_CONSOLE)  # type: ignore[attr-defined]
        return "miniaudio-window"
    return open_with_os(path)
