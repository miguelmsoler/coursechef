"""Audio player for any course with recordings: a segment with start and end, visible controls.

Requirements learned from real sessions (an external player closed or stopped silently, the
system player had controls but no segment): play exactly a SEGMENT, with VISIBLE pause and
rewind controls, and never stop or close without saying so.

Backends, in order:
1. **A local page in the browser** (default for `--window`): `player_page()` writes a small HTML
   file with an `<audio controls>` element and a few lines of inline JavaScript (no external
   script, no server): it starts at `start`, stops at `end` and says so, and has buttons for
   pause/play, replay the segment, back and forward 5 s, slower, faster and loop. Opened with the
   standard library's `webbrowser`, like PDF pages. Browsers may refuse to start sound by
   themselves: the page then shows, prominently, that the learner must press play.
2. **The console player** (`miniaudio`, extra `audio`): the same controls from the keyboard, in
   the terminal or in a console window of its own. Decodes in memory (paths with accents work).
3. **The operating system's player**: the whole file, no segment; the session says where to stop.

Slower playback in the console player lowers the pitch; the browser keeps it.
The page generator and the console player's state machine are plain Python, tested without a
device; the rest is in docs/manual-tests.md.
"""
from __future__ import annotations

import html
import importlib.util
import json
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from .io import StudyError, atomic_write

RATE = 22050
SPEEDS = [0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3]
STEP_S = 5
KEYS = {"": "pause", "r": "replay", "b": "back", "n": "forward", "l": "loop", "s": "slower", "f": "faster",
        "q": "quit"}
# The buttons of the browser page: (message key of the label, the page's action name)
PAGE_BUTTONS = [("audio.button.play_pause", "toggle"), ("audio.button.replay", "replay"),
                ("audio.button.back", "back"), ("audio.button.forward", "forward"),
                ("audio.button.slower", "slower"), ("audio.button.faster", "faster")]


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


# --------------------------------------------------------------------------- 1. the browser page

PAGE_SCRIPT = """
const a = document.getElementById("player");
const S = %(start)s, E = %(end)s, SPEEDS = %(speeds)s;
const hint = document.getElementById("hint"), status = document.getElementById("status");
const loop = document.getElementById("loop");
let ended = false;
function show(text) { status.textContent = text; }
function speedLine() { show(%(speed_label)s.replace("{speed}", a.playbackRate)); }
function seek(t) { a.currentTime = Math.max(S, E === null ? t : Math.min(E, t)); ended = false; }
function start() { a.play().then(() => { hint.hidden = true; speedLine(); }).catch(() => { hint.hidden = false; }); }
a.addEventListener("loadedmetadata", () => { a.playbackRate = %(rate)s; seek(S); start(); });
a.addEventListener("play", () => { hint.hidden = true; if (ended) { seek(S); } speedLine(); });
a.addEventListener("timeupdate", () => {
  if (E !== null && a.currentTime >= E) {
    if (loop.checked) { a.currentTime = S; return; }
    if (!ended) { a.pause(); ended = true; show(%(end_label)s); }
  }
});
a.addEventListener("ended", () => { if (loop.checked) { seek(S); a.play(); } else { ended = true; show(%(end_label)s); } });
const actions = {
  toggle: () => a.paused ? start() : a.pause(),
  replay: () => { seek(S); start(); },
  back: () => seek(a.currentTime - %(step)s),
  forward: () => seek(a.currentTime + %(step)s),
  slower: () => { const i = SPEEDS.indexOf(a.playbackRate); a.playbackRate = SPEEDS[Math.max(0, (i < 0 ? 4 : i) - 1)]; speedLine(); },
  faster: () => { const i = SPEEDS.indexOf(a.playbackRate); a.playbackRate = SPEEDS[Math.min(SPEEDS.length - 1, (i < 0 ? 4 : i) + 1)]; speedLine(); },
};
document.querySelectorAll("button[data-action]").forEach(b => b.addEventListener("click", () => actions[b.dataset.action]()));
"""


def _fmt(seconds: float | None) -> str:
    return "" if seconds is None else f"{seconds:g}"


def player_page(path: str | Path, start: float | None = None, end: float | None = None, speed: float = 1.0,
                loop: bool = False, m=None) -> str:
    """The HTML of the browser player for one file and segment. Every value that comes from a
    path or the catalog is escaped: HTML text and attributes with `html.escape`, the audio's
    address as a `file:` URI (spaces, accents and quotes percent-encoded), values in the
    script as JSON."""
    m = _messages(m)
    begin, finish = check_segment(start, end)
    path = Path(path).resolve()
    uri = path.as_uri()
    speed = nearest_speed(speed)
    script = PAGE_SCRIPT % {
        "start": json.dumps(begin), "end": json.dumps(finish), "speeds": json.dumps(SPEEDS),
        "rate": json.dumps(speed), "step": STEP_S,
        "speed_label": json.dumps(m.msg("audio.status", speed="{speed}")),
        "end_label": json.dumps(m.msg("audio.segment_end")),
    }
    script = script.replace("</", "<\\/")   # nothing in the script can close the script element
    title = html.escape(m.msg("audio.page_title", file=path.name))
    segment = html.escape(m.msg("audio.segment", start=_fmt(begin), end=_fmt(finish) or "-"))
    buttons = "\n".join(f'    <button type="button" data-action="{action}">{html.escape(m.msg(key))}</button>'
                        for key, action in PAGE_BUTTONS)
    return f"""<!doctype html>
<html lang="{html.escape(str(getattr(m, 'language', 'en')))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 40rem; padding: 0 1rem;
         background: #fff; color: #111; }}
  audio {{ width: 100%; }}
  button {{ font-size: 1rem; padding: .5rem .8rem; margin: .2rem; }}
  #hint {{ font-size: 1.3rem; font-weight: bold; background: #ffe9a8; padding: .8rem; border-radius: .4rem; }}
  #status {{ margin-top: .8rem; font-weight: bold; }}
  @media (prefers-color-scheme: dark) {{ body {{ background: #111; color: #eee; }}
    #hint {{ background: #5a4a10; }} }}
</style>
</head>
<body>
  <h1>{title}</h1>
  <p>{segment}</p>
  <p id="hint" hidden>{html.escape(m.msg("audio.press_play"))}</p>
  <audio id="player" controls preload="auto" src="{html.escape(uri, quote=True)}"></audio>
  <div>
{buttons}
    <label><input type="checkbox" id="loop"{" checked" if loop else ""}> {html.escape(m.msg("audio.button.loop"))}</label>
  </div>
  <p id="status" role="status"></p>
<script>{script}</script>
</body>
</html>
"""


def open_page(html_text: str, folder: Path, name: str = "player.html") -> Path:
    """Write the page into `folder` (a scratch folder, never the course) and open it."""
    target = Path(folder) / name
    atomic_write(target, html_text)
    if not webbrowser.open(target.resolve().as_uri()):
        raise StudyError("no web browser could be opened", 3)
    return target


# --------------------------------------------------------------------------- 2. the console player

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


# --------------------------------------------------------------------------- 3. the system player

def open_with_os(path: Path) -> str:
    """Last resort: the operating system's default player (no segment control)."""
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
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


def play_in_window(script: str, path: str | Path, start: float | None, end: float | None, speed: float,
                   loop: bool = False, course: str | None = None, folder: Path | None = None, m=None,
                   prefer: str = "browser") -> dict:
    """Open the player apart from the chat session, so the learner controls it while the session
    stays free: the browser page, else the console player in its own window (Windows), else the
    system player. Returns {backend, page?}."""
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    check_segment(start, end)
    if prefer == "browser":
        try:
            page = open_page(player_page(path, start, end, speed, loop, m), folder or Path.cwd())
            return {"backend": "browser", "page": str(page)}
        except StudyError:
            pass
    if miniaudio_available() and os.name == "nt":
        subprocess.Popen(console_command(script, path, start, end, speed, loop, course),
                         creationflags=subprocess.CREATE_NEW_CONSOLE)  # type: ignore[attr-defined]
        return {"backend": "miniaudio-window"}
    return {"backend": open_with_os(path)}
