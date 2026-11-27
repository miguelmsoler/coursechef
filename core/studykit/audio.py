"""Terminal audio player for listening practice (languages module).

Plays a file or a segment of it (start/end in seconds, usually taken from the
unit index) with replay and slower/faster controls, so the learner needs no
external player. Uses the `miniaudio` package (extra `audio`); without it, the
file is handed to the operating system's default player.

Slower playback is done by lowering the playback rate, so the pitch drops with
the speed. That is acceptable for dictation and shadowing practice and keeps
the player dependency-free; pitch-preserving stretch is listed as future work.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from .io import StudyError

RATE = 22050
SPEEDS = [0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3]
HELP = "[Enter] pause/resume   r replay   b back 5 s   s slower   f faster   q quit"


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


def open_with_os(path: Path) -> str:
    """Fallback: the operating system's default player (no segment control)."""
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
    return "os-default"


class Player:
    def __init__(self, path: Path, start: float | None, end: float | None, speed: float):
        import miniaudio  # type: ignore
        self.miniaudio = miniaudio
        # Decode from memory, not by file name: the C decoder cannot open paths with accents on Windows.
        try:
            decoded = miniaudio.decode(path.read_bytes(), output_format=miniaudio.SampleFormat.SIGNED16,
                                       nchannels=1, sample_rate=RATE)
        except miniaudio.DecodeError as e:
            raise StudyError(f"cannot decode {path.name} ({e}); supported: mp3, wav, flac, ogg/vorbis", 3) from e
        self.samples = decoded.samples
        self.a, self.b = segment_bounds(len(self.samples), RATE, start, end)
        self.pos = self.a
        self.speed = nearest_speed(speed)
        self.paused = False
        self.finished = threading.Event()
        self.device = None

    def _stream(self):
        required = yield b""
        while True:
            if self.paused or self.pos >= self.b:
                if self.pos >= self.b:
                    self.finished.set()
                required = yield bytes(required * 2)
                continue
            chunk = self.samples[self.pos:min(self.pos + required, self.b)]
            self.pos += len(chunk)
            data = chunk.tobytes()
            required = yield data + bytes((required - len(chunk)) * 2)

    def _open(self):
        if self.device is not None:
            self.device.close()
        self.device = self.miniaudio.PlaybackDevice(output_format=self.miniaudio.SampleFormat.SIGNED16,
                                                    nchannels=1, sample_rate=int(RATE * self.speed))
        stream = self._stream()
        next(stream)
        self.device.start(stream)

    def command(self, key: str) -> bool:
        """Apply one control. Returns False when the player should quit."""
        key = key.strip().lower()
        if key == "q":
            return False
        if key == "":
            self.paused = not self.paused
        elif key == "r":
            self.pos, self.paused = self.a, False
            self.finished.clear()
        elif key == "b":
            self.pos = max(self.a, self.pos - 5 * RATE)
            self.finished.clear()
        elif key in ("s", "f"):
            i = SPEEDS.index(self.speed) + (-1 if key == "s" else 1)
            self.speed = SPEEDS[max(0, min(len(SPEEDS) - 1, i))]
            self._open()
        return True

    def run(self, interactive: bool) -> None:
        self._open()
        try:
            if not interactive:
                self.finished.wait()
                return
            print(HELP)
            while True:
                print(f"  speed x{self.speed:g}{'  (paused)' if self.paused else ''} > ", end="", flush=True)
                line = sys.stdin.readline()
                if not line or not self.command(line):
                    return
        finally:
            if self.device is not None:
                self.device.close()


def play(path: str | Path, start: float | None = None, end: float | None = None, speed: float = 1.0,
         interactive: bool = True) -> str:
    """Play here. Returns the backend used: 'miniaudio' or 'os-default'."""
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    try:
        import miniaudio  # type: ignore  # noqa: F401
    except ImportError:
        return open_with_os(path)
    Player(path, start, end, speed).run(interactive)
    return "miniaudio"


def play_in_window(script: str, path: str | Path, start: float | None, end: float | None, speed: float) -> str:
    """Open the interactive player in its own console window so the learner controls it
    while the chat session stays free. Falls back to the OS default player."""
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    try:
        import miniaudio  # type: ignore  # noqa: F401
    except ImportError:
        return open_with_os(path)
    args = [sys.executable, "-I", script, "audio", "play", str(path), "--speed", str(speed)]
    if start is not None:
        args += ["--start", str(start)]
    if end is not None:
        args += ["--end", str(end)]
    if os.name == "nt":
        subprocess.Popen(args, creationflags=subprocess.CREATE_NEW_CONSOLE)  # type: ignore[attr-defined]
        return "miniaudio-window"
    return open_with_os(path)
