#!/usr/bin/env python3
# /// script
# requires-python = "==3.12.*"
# dependencies = []
# ///
"""Media for any course, with nothing to install: audio in the browser, PDF pages, page images.

Self-contained on purpose: this file imports nothing from the rest of the kit and only the
standard library, so a course can copy this one file and run it on its own. It carries its own
PEP 723 header for that: it is a script in its own right, and its header says what it is --
an empty dependency list, the same pinned Python as every other script here. The one optional
package (pypdfium2, for page images) is added to a single run with `--with`, so a course that
never reads a PDF resolves nothing. Inside the kit it is also reachable as
`study.py media play|pdf|page-image|status`.

    uv run --script media.py play FILE [FILE...] [--start 1:32] [--end 95] [--mode practice|listen] [--bare]
    uv run --script media.py play --list LIST.json            # [{file, start, end, label}, ...]
    uv run --script media.py pdf FILE --page N [--viewer '["viewer.exe", "-page", "{page}", "{file}"]']
    uv run --with pypdfium2 --script media.py page-image FILE --page N --out PAGE.png
    uv run --script media.py status

Audio. Python writes a page and JavaScript drives an `<audio>` element the page controls itself.
The browser's own controls are deliberately off: they describe the whole file, so on a segment
they show the file's length and a position the learner cannot move inside the segment. The page
puts back what they gave -- a slider over the segment, a volume slider, the space bar -- so that
every number on it is the segment's own. There is: a
segment with start and end (end may be empty: to the end of the track), pause, back 5 s,
replay the item, speed, optional loop, and playlists with numbered items (a dictation of N
sentences, each its own file). Two modes: `practice` (default: each item stops at its end and
says so) and `listen` (straight through: normal speed, the next item starts by itself, nothing
altered). `--bare` shows only the player and the item numbers: no file names, no titles. The
page never stops silently: the end of an item, the end of the list and a file that cannot be
played are written on the page; when the browser refuses to start sound by itself, the page
says to press play.

Confirmation. The page and the files are served by a tiny local web server (127.0.0.1, random
port, a random token in every address, it stops by itself after a while without the page). The
page reports what happens (page_loaded, playing, paused, item_end, ended, error) and the server
writes it to `media-status.json` in the scratch folder, so `play` (it waits a few seconds) and
`status` can say whether the learner's browser really loaded the page and started the sound.
The server is the base for recording later (the browser would send the audio to it); it does
not record. If the server cannot start, the page is written as a local file instead and the
result says the start could not be confirmed.

PDF. A viewer named in the configuration (an argument list with {file} and {page}, so a viewer
that can reuse its window gets its own flag) is used first; otherwise the browser opens the PDF
at the page (`file:///...#page=N`); if that fails, the page is rendered to a PNG inside an HTML
page. `page-image` renders one page to a PNG for whoever must read it as an image.
"""
from __future__ import annotations

import os
import sys

if __name__ == "__main__":
    # Run as a script from the kit, this file's folder holds modules named like standard-library
    # ones (locale, ...): keep that folder off the import path (Python before 3.11 adds it even
    # with -I).
    _HERE = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.curdir) != _HERE]

import argparse
import html
import json
import mimetypes
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import webbrowser
import zlib
from pathlib import Path

STATUS_FILE = "media-status.json"
SERVER_FILE = "media-server.json"
SPEC_FILE = "media-spec.json"
PAGE_FILE = "player.html"          # the file:// fallback page: one per scratch folder, reused
PDF_PAGE_FILE = "pdf-page.html"    # the rendered-page fallback: one per scratch folder, reused
IDLE_STOP_S = 900                  # the server stops after this long without the page
POLL_MS = 2000                     # how often the page asks the server whether to reload
SPEEDS = [0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3]
STEP_S = 5
MODES = ["practice", "listen"]
EVENTS = ["page_loaded", "playing", "paused", "item_end", "ended", "error"]
AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".oga": "audio/ogg",
               ".opus": "audio/ogg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
               ".webm": "audio/webm", ".mp4": "video/mp4"}

# What the page says. The kit passes its course's translations (the same keys live in its
# message catalog); used alone, this file speaks English. {placeholders} are filled by the page.
DEFAULT_LABELS = {
    "audio.page_title": "Audio: {file}",
    "audio.segment": "Segment: from {start} s to {end} s",
    "audio.item": "Item {n} of {total}",
    "audio.press_play": "Press the play button below to start: the browser does not start sound by itself.",
    "audio.time": "{at} / {total}",
    "audio.position": "Position in the segment",
    "audio.volume": "Volume",
    "audio.keys": "Space bar: play or pause.",
    "audio.segment_end": "End of the segment: press Replay to hear it again.",
    "audio.list_end": "End of the list.",
    "audio.error": "This item could not be played: the file is missing or its format is not supported.",
    "audio.status": "speed x{speed}",
    "audio.button.play_pause": "Pause / play",
    "audio.button.replay": "Replay the segment",
    "audio.button.back": "Back 5 s",
    "audio.button.forward": "Forward 5 s",
    "audio.button.previous": "Previous",
    "audio.button.next": "Next",
    "audio.button.slower": "Slower",
    "audio.button.faster": "Faster",
    "audio.button.loop": "Repeat the segment",
    "pdf.page_title": "{file}: pages {first}-{last}",
    "pdf.page": "Page {page}",
}


class MediaError(Exception):
    """A problem the caller reports as it is (with an exit code like the kit's: 1 usage, 2 not
    found, 3 failed)."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- tracks

def parse_time(value) -> float | None:
    """Seconds from `92`, `92.5`, `1:32`, `1:02:03`; None for empty."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
    else:
        parts = str(value).strip().split(":")
        if len(parts) > 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
            raise MediaError(f"{value!r} is not a time (use seconds like 92.5 or minutes like 1:32)")
        seconds = 0.0
        for p in parts:
            seconds = seconds * 60 + float(p)
    if seconds < 0:
        raise MediaError(f"{value!r}: a time cannot be negative")
    return seconds


def make_tracks(items: list) -> list[dict]:
    """Numbered tracks from [{file, start?, end?, label?}] (or plain paths). Every file must
    exist; an end must come after its start; the order given is the order played."""
    tracks = []
    for n, item in enumerate(items, 1):
        if isinstance(item, (str, Path)):
            item = {"file": str(item)}
        if not isinstance(item, dict) or not item.get("file"):
            raise MediaError(f"item {n}: needs a file")
        path = Path(item["file"]).expanduser()
        if not path.is_file():
            raise MediaError(f"item {n}: {path} does not exist", 2)
        start, end = parse_time(item.get("start")) or 0.0, parse_time(item.get("end"))
        if end is not None and end <= start:
            raise MediaError(f"item {n}: the end ({end:g} s) must come after the start ({start:g} s)")
        tracks.append({"n": n, "file": str(path.resolve()), "name": path.name, "start": start, "end": end,
                       "label": str(item.get("label") or "")})
    if not tracks:
        raise MediaError("nothing to play")
    return tracks


def load_list(path) -> list:
    """A playlist file: JSON [{file, start, end, label}], or one file per line (relative paths
    are read from the list's folder)."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if text.lstrip().startswith("["):
        items = json.loads(text)
    else:
        items = [{"file": line.strip()} for line in text.splitlines() if line.strip()]
    for item in items:
        if isinstance(item, dict) and item.get("file") and not Path(item["file"]).is_absolute():
            item["file"] = str(path.parent / item["file"])
    return items


# --------------------------------------------------------------------------- the page

PAGE_SCRIPT = """
const CFG = __CONFIG__;
const L = CFG.labels, T = CFG.tracks, a = document.getElementById("player");
const hint = document.getElementById("hint"), note = document.getElementById("note");
const itemLine = document.getElementById("item"), segLine = document.getElementById("segment");
const speedLine = document.getElementById("speed"), loop = document.getElementById("loop");
const pos = document.getElementById("pos"), vol = document.getElementById("vol");
const timeLine = document.getElementById("time");
let i = 0, stopped = false, scrubbing = false;
function fill(t, v) { return t.replace(/\\{(\\w+)\\}/g, (m, k) => (k in v ? v[k] : m)); }
function post(type, extra) {
  if (!CFG.events) return;
  const body = JSON.stringify(Object.assign({type: type, item: T[i] ? T[i].n : null,
    time: Math.round(a.currentTime * 10) / 10, version: CFG.version}, extra || {}));
  fetch(CFG.events, {method: "POST", body: body, headers: {"Content-Type": "application/json"}}).catch(() => {});
}
function say(text) { note.textContent = text; }
function showSpeed() { speedLine.textContent = fill(L["audio.status"], {speed: a.playbackRate}); }
function bounds() { const t = T[i]; return [t.start, t.end]; }
function segEnd() { const [S, E] = bounds(); return E === null ? (isFinite(a.duration) ? a.duration : S) : E; }
function clock(s) { s = Math.max(0, Math.round(s)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
// Times are the segment's own, not the file's: the learner asked for 10 s to 20 s and reads 0:00 / 0:10.
function showTime() { const S = bounds()[0]; timeLine.textContent = fill(L["audio.time"],
  {at: clock(a.currentTime - S), total: clock(segEnd() - S)}); }
// While the learner drags the slider (or walks it with the arrow keys), playback keeps firing
// timeupdate; writing the value back then fights the drag and the thumb jumps backwards. The
// flag is raised by `input` and lowered by `change`, so it covers the keyboard too, where there
// is no pointer to listen for.
function showPos() { if (!scrubbing) pos.value = a.currentTime; showTime(); }
function setVolume(v) {
  a.volume = Math.min(1, Math.max(0, isFinite(v) ? v : 1)); vol.value = a.volume;
  try { localStorage.setItem("coursechef.volume", String(a.volume)); } catch (e) {}
}
function seek(s) { const [S, E] = bounds(); a.currentTime = Math.max(S, E === null ? s : Math.min(E, s)); stopped = false; }
function start() { a.play().then(() => { hint.hidden = true; }).catch(() => { hint.hidden = false; }); }
function load(k, autoplay) {
  i = k; stopped = false; say("");
  const t = T[i];
  itemLine.textContent = T.length > 1 ? fill(L["audio.item"], {n: t.n, total: T.length}) : "";
  if (segLine) segLine.textContent = (t.start || t.end !== null) ?
    fill(L["audio.segment"], {start: t.start, end: t.end === null ? "-" : t.end}) : "";
  const label = document.getElementById("label");
  if (label) label.textContent = t.label || t.name || "";
  a.src = t.src;
  a.onloadedmetadata = () => {
    a.playbackRate = CFG.rate; seek(t.start);
    // With --end omitted the segment runs to the end of the track, whose length is only known now.
    const E = segEnd();
    pos.min = t.start; pos.max = E > t.start ? E : t.start + 1; pos.value = t.start;
    showSpeed(); showPos(); if (autoplay) start();
  };
}
function itemEnded() {
  if (loop && loop.checked) { seek(T[i].start); a.play(); return; }
  a.pause(); stopped = true; post("item_end");
  if (CFG.mode === "listen" && i < T.length - 1) { load(i + 1, true); return; }
  if (i >= T.length - 1) { say(T.length > 1 ? L["audio.list_end"] : L["audio.segment_end"]); post("ended"); }
  else { say(L["audio.segment_end"]); }
}
a.addEventListener("timeupdate", () => { showPos(); const E = T[i].end; if (!stopped && E !== null && a.currentTime >= E) itemEnded(); });
pos.addEventListener("input", () => { scrubbing = true; seek(parseFloat(pos.value)); showTime(); });
pos.addEventListener("change", () => { scrubbing = false; });
pos.addEventListener("blur", () => { scrubbing = false; });
vol.addEventListener("input", () => setVolume(parseFloat(vol.value)));
a.addEventListener("ended", () => { if (!stopped) itemEnded(); });
a.addEventListener("play", () => { hint.hidden = true; if (stopped) seek(T[i].start); });
a.addEventListener("playing", () => { say(""); post("playing"); });
a.addEventListener("pause", () => { if (!stopped) post("paused"); });
a.addEventListener("ratechange", showSpeed);
a.addEventListener("error", () => { say(L["audio.error"]); post("error", {code: a.error ? a.error.code : null}); });
const actions = {
  toggle: () => a.paused ? start() : a.pause(),
  replay: () => { seek(T[i].start); start(); },
  back: () => seek(a.currentTime - CFG.step),
  forward: () => seek(a.currentTime + CFG.step),
  previous: () => { if (i > 0) load(i - 1, true); },
  next: () => { if (i < T.length - 1) load(i + 1, true); },
  slower: () => { const k = CFG.speeds.indexOf(a.playbackRate); a.playbackRate = CFG.speeds[Math.max(0, (k < 0 ? 4 : k) - 1)]; },
  faster: () => { const k = CFG.speeds.indexOf(a.playbackRate); a.playbackRate = CFG.speeds[Math.min(CFG.speeds.length - 1, (k < 0 ? 4 : k) + 1)]; },
};
document.querySelectorAll("button[data-action]").forEach(b => b.addEventListener("click", () => actions[b.dataset.action]()));
// The browser's own controls carried the space bar; this puts it back, for listening with the
// eyes on the book. A control that uses the key itself keeps it.
document.addEventListener("keydown", (ev) => {
  if (ev.key !== " " && ev.code !== "Space") return;
  const tag = ev.target && ev.target.tagName;
  if (tag === "BUTTON" || tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  ev.preventDefault(); actions.toggle();
});
// The volume outlives the page: `media play` reloads it for every new segment, and starting
// each one at full volume would be worse than the control the browser used to give.
let saved = 1;
try { const s = localStorage.getItem("coursechef.volume"); if (s !== null) saved = parseFloat(s); } catch (e) {}
setVolume(saved);
if (CFG.state) setInterval(() => {
  fetch(CFG.state).then(r => r.json()).then(s => { if (s.version !== CFG.version) location.reload(); }).catch(() => {});
}, CFG.poll);
load(0, CFG.autostart);
post("page_loaded");
"""


def _js_config(cfg: dict) -> str:
    """JSON for the inline script: nothing in it can close the script element."""
    return json.dumps(cfg, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")


def player_page(tracks: list[dict], sources: list[str], mode: str = "practice", bare: bool = False,
                loop: bool = False, speed: float = 1.0, labels: dict | None = None, language: str = "en",
                events_url: str | None = None, state_url: str | None = None, version: int = 0,
                paused: bool = False) -> str:
    """The HTML of the player. `sources[k]` is the address of track k (a server path or a
    file: URI). Names and labels are escaped for HTML; values for the script travel as JSON."""
    if mode not in MODES:
        raise MediaError(f"mode must be one of {MODES}")
    if len(sources) != len(tracks):
        raise MediaError("one source per track")
    lab = {**DEFAULT_LABELS, **(labels or {})}
    rate = 1.0 if mode == "listen" else min(SPEEDS, key=lambda s: abs(s - speed))
    page_tracks = [{"n": t["n"], "src": src, "start": t["start"], "end": t["end"],
                    "name": "" if bare else t["name"], "label": "" if bare else t["label"]}
                   for t, src in zip(tracks, sources)]
    cfg = {"tracks": page_tracks, "labels": lab, "mode": mode, "rate": rate, "speeds": SPEEDS, "step": STEP_S,
           "events": events_url, "state": state_url, "poll": POLL_MS, "version": version,
           "autostart": not paused}
    script = PAGE_SCRIPT.replace("__CONFIG__", _js_config(cfg))
    e = html.escape
    name = tracks[0]["name"] if len(tracks) == 1 else f"{tracks[0]['name']} ... ({len(tracks)})"
    title = "" if bare else lab["audio.page_title"].replace("{file}", name)
    # play/pause is not in this row: it leads the player line, so tabbing goes play, position,
    # volume, and only then the rest.
    buttons = [("audio.button.back", "back"), ("audio.button.forward", "forward"),
               ("audio.button.replay", "replay")]
    if len(tracks) > 1:
        buttons = [("audio.button.previous", "previous"), *buttons, ("audio.button.next", "next")]
    if mode == "practice":
        buttons += [("audio.button.slower", "slower"), ("audio.button.faster", "faster")]
    button_html = "\n".join(f'    <button type="button" data-action="{a}">{e(lab[k])}</button>' for k, a in buttons)
    loop_html = (f'    <label><input type="checkbox" id="loop"{" checked" if loop else ""}> '
                 f'{e(lab["audio.button.loop"])}</label>') if mode == "practice" else ""
    head = "" if bare else f'  <h1>{e(title)}</h1>\n  <p id="label"></p>\n  <p id="segment"></p>\n'
    return f"""<!doctype html>
<html lang="{e(language)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title or lab["audio.button.play_pause"])}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 42rem; padding: 0 1rem;
         background: #fff; color: #111; }}
  button {{ font-size: 1rem; padding: .5rem .8rem; margin: .2rem; }}
  #bar {{ display: flex; align-items: center; gap: .6rem; margin: .6rem 0; }}
  #pos {{ flex: 1; min-width: 6rem; }}
  #vol {{ width: 6rem; flex: none; }}
  #time {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
  #keys {{ font-size: .9rem; opacity: .75; }}
  #item {{ font-size: 1.6rem; font-weight: bold; }}
  #hint {{ font-size: 1.3rem; font-weight: bold; background: #ffe9a8; padding: .8rem; border-radius: .4rem; }}
  #note {{ font-weight: bold; min-height: 1.5rem; }}
  @media (prefers-color-scheme: dark) {{ body {{ background: #111; color: #eee; }} #hint {{ background: #5a4a10; }} }}
</style>
</head>
<body>
{head}  <p id="item" aria-live="polite"></p>
  <p id="hint" hidden>{e(lab["audio.press_play"])}</p>
  <audio id="player" preload="auto"></audio>
  <div id="bar">
    <button type="button" data-action="toggle">{e(lab["audio.button.play_pause"])}</button>
    <input type="range" id="pos" min="0" max="1" step="0.01" value="0" aria-label="{e(lab["audio.position"])}">
    <span id="time"></span>
    <input type="range" id="vol" min="0" max="1" step="0.01" value="1" aria-label="{e(lab["audio.volume"])}">
  </div>
  <div>
{button_html}
{loop_html}
  </div>
  <p id="speed"></p>
  <p id="keys">{e(lab["audio.keys"])}</p>
  <p id="note" role="status" aria-live="polite"></p>
<script>{script}</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- the local server

def _write_json(path: Path, data) -> None:
    """Atomic, UTF-8, LF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".media-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    for attempt in range(10):   # another process may hold the file for a moment (a sync tool, a scanner)
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.1 * (attempt + 1))
    os.replace(tmp, path)


def _read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """(first, last) byte of an HTTP Range header (`bytes=a-b`, `bytes=a-`, `bytes=-n`), None
    for the whole file; raises ValueError when it cannot be satisfied."""
    if not header:
        return None
    m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", header)
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        first, last = max(0, size - int(m.group(2))), size - 1
    else:
        first = int(m.group(1))
        last = min(size - 1, int(m.group(2))) if m.group(2) else size - 1
    if first >= size or first > last:
        raise ValueError("unsatisfiable range")
    return first, last


class MediaServer:
    """Serves the current page and its files, records the page's events, stops when idle.

    Addresses: /<token>/ (the page), /<token>/media/<k> (track k), /<token>/state (the version
    the page polls), /<token>/event (POST from the page), /<token>/load (POST: a new spec, so the
    open page reloads in the same tab), /<token>/ping. Anything else is 404. Bound to 127.0.0.1."""

    def __init__(self, folder: Path, idle_stop_s: float = IDLE_STOP_S, port: int = 0):
        import http.server
        self.folder = Path(folder)
        self.token = secrets.token_urlsafe(12)
        self.lock = threading.Lock()
        self.spec = _read_json(self.folder / SPEC_FILE, {}) or {}
        self.version = int(self.spec.get("version", 0))
        self.last_seen = time.monotonic()
        self.last_poll = 0.0
        self.idle_stop_s = idle_stop_s
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):   # quiet: the status file is the record
                pass

            def _route(self):
                parts = self.path.split("?")[0].strip("/").split("/")
                if not parts or parts[0] != server.token:
                    return None
                return parts[1:]

            def _send(self, code, body: bytes, ctype="application/json; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                server.last_seen = time.monotonic()
                route = self._route()
                try:
                    if route in ([], [""]):
                        self._send(200, server.page().encode("utf-8"), "text/html; charset=utf-8")
                    elif route == ["state"]:
                        server.last_poll = time.monotonic()
                        self._send(200, json.dumps({"version": server.version}).encode())
                    elif route == ["ping"]:
                        self._send(200, json.dumps({"ok": True, "version": server.version,
                                                    "page_seconds_ago": server.page_seconds_ago()}).encode())
                    elif route and len(route) == 2 and route[0] == "media" and route[1].isdigit():
                        self._file(int(route[1]))
                    else:
                        self._send(404, b"{}")
                except (ConnectionError, OSError):
                    pass   # the browser closed the connection (it does when seeking): nothing to do

            def _file(self, k):
                tracks = server.spec.get("tracks") or []
                if not 0 <= k < len(tracks):
                    return self._send(404, b"{}")
                path = Path(tracks[k]["file"])
                if not path.is_file():
                    return self._send(404, b"{}")
                size = path.stat().st_size
                try:
                    rng = byte_range(self.headers.get("Range"), size)
                except ValueError:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                first, last = rng if rng else (0, size - 1)
                self.send_response(206 if rng else 200)
                self.send_header("Content-Type", AUDIO_TYPES.get(path.suffix.lower())
                                 or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(last - first + 1))
                if rng:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with path.open("rb") as f:
                    f.seek(first)
                    left = last - first + 1
                    while left > 0:
                        chunk = f.read(min(65536, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)

            def do_POST(self):
                server.last_seen = time.monotonic()
                route = self._route()
                length = int(self.headers.get("Content-Length") or 0)
                if length > 1_000_000:
                    return self._send(413, b"{}")
                try:
                    data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                except (ValueError, UnicodeDecodeError):
                    return self._send(400, b"{}")
                if route == ["event"] and isinstance(data, dict):
                    server.record(data)
                    self._send(200, b"{}")
                elif route == ["load"] and isinstance(data, dict):
                    server.load(data)
                    self._send(200, json.dumps({"version": server.version}).encode())
                else:
                    self._send(404, b"{}")

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]

    # -- state
    def url(self, path: str = "") -> str:
        return f"http://127.0.0.1:{self.port}/{self.token}/{path}"

    def page_seconds_ago(self) -> float | None:
        return None if not self.last_poll else round(time.monotonic() - self.last_poll, 1)

    def page(self) -> str:
        tracks = self.spec.get("tracks") or []
        return player_page(tracks, [f"/{self.token}/media/{k}" for k in range(len(tracks))],
                           mode=self.spec.get("mode", "practice"), bare=self.spec.get("bare", False),
                           loop=self.spec.get("loop", False), speed=self.spec.get("speed", 1.0),
                           labels=self.spec.get("labels"), language=self.spec.get("language", "en"),
                           events_url=f"/{self.token}/event", state_url=f"/{self.token}/state",
                           version=self.version, paused=self.spec.get("paused", False))

    def load(self, spec: dict) -> None:
        with self.lock:
            self.version += 1
            self.spec = dict(spec, version=self.version)
            _write_json(self.folder / SPEC_FILE, self.spec)

    def record(self, event: dict) -> None:
        if event.get("type") not in EVENTS:
            return
        clean = {"type": event["type"], "version": event.get("version"), "item": event.get("item"),
                 "time": event.get("time"), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        if event.get("code") is not None:
            clean["code"] = event.get("code")
        with self.lock:
            status = _read_json(self.folder / STATUS_FILE, {}) or {}
            events = (status.get("events") or [])[-199:] + [clean]
            _write_json(self.folder / STATUS_FILE, {"events": events})

    # -- life
    def serve(self) -> None:
        _write_json(self.folder / SERVER_FILE, {"port": self.port, "token": self.token, "pid": os.getpid(),
                                                "url": self.url(), "build": _build()})

        def watchdog():
            while True:
                time.sleep(min(5.0, max(0.05, self.idle_stop_s / 4)))
                if time.monotonic() - self.last_seen > self.idle_stop_s:
                    self.httpd.shutdown()
                    return

        threading.Thread(target=watchdog, daemon=True).start()
        try:
            self.httpd.serve_forever(poll_interval=0.2)
        finally:
            self.httpd.server_close()
            info = _read_json(self.folder / SERVER_FILE, {}) or {}
            if info.get("pid") == os.getpid():
                try:
                    (self.folder / SERVER_FILE).unlink()
                except OSError:
                    pass


def _request(url: str, data: dict | None = None, timeout: float = 2.0):
    import urllib.request
    body = None if data is None else json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # 127.0.0.1 only: no proxy, no network
        return json.loads(r.read().decode("utf-8") or "{}")


_BUILD: str | None = None


def _build() -> str:
    """A fingerprint of this file. A server lives on between commands, and it holds its own copy
    of the page, so one started by an earlier kit keeps serving that kit's player for hours after
    the kit was fixed: the reader sees yesterday's player and reports the old defect again. The
    fingerprint is what tells one build from another."""
    global _BUILD
    if _BUILD is None:
        try:
            _BUILD = format(zlib.crc32(Path(__file__).resolve().read_bytes()), "08x")
        except OSError:
            _BUILD = "unknown"
    return _BUILD


def _stop_server(folder: Path, info: dict) -> None:
    """Stop that server and forget it. Its page is left open on a dead address; the caller opens
    the new one in a new tab, which is the visible sign that the player was replaced."""
    pid = info.get("pid")
    if isinstance(pid, int) and pid != os.getpid():
        try:
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError, TypeError):
            pass
    try:
        (Path(folder) / SERVER_FILE).unlink()
    except OSError:
        pass


def running_server(folder: Path) -> dict | None:
    """The server of this scratch folder, if it answers and it is this build of the kit."""
    info = _read_json(Path(folder) / SERVER_FILE)
    if not info or not info.get("url"):
        return None
    try:
        info["ping"] = _request(info["url"] + "ping", timeout=1.0)
    except Exception:
        return None
    if info.get("build") != _build():
        _stop_server(folder, info)      # another build: it would go on serving that build's page
        return None
    return info


def start_server(folder: Path, wait_s: float = 5.0) -> dict | None:
    """Start this file as a detached server process for the folder; None if it does not answer."""
    args = [sys.executable, "-I", str(Path(__file__).resolve()), "serve", "--dir", str(folder)]
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    try:
        (Path(folder) / SERVER_FILE).unlink()
    except OSError:
        pass
    try:
        subprocess.Popen(args, **kwargs)
    except OSError:
        return None
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        info = running_server(folder)
        if info:
            return info
        time.sleep(0.1)
    return None


def summarize(status: dict | None, version) -> dict:
    """What the page reported for one version of the spec: loaded, started, blocked, ended..."""
    events = [e for e in (status or {}).get("events") or [] if e.get("version") == version]
    kinds = [e["type"] for e in events]
    loaded, playing = "page_loaded" in kinds, "playing" in kinds
    if playing:
        state = "playing"
    elif "error" in kinds:
        state = "error"
    elif loaded:
        state = "waiting_for_play"   # the page is open; the browser did not start the sound by itself
    else:
        state = "not_confirmed"
    return {"state": state, "page_loaded": loaded, "started": playing, "ended": "ended" in kinds,
            "errors": [e for e in events if e["type"] == "error"], "last": events[-1] if events else None}


# --------------------------------------------------------------------------- play

def play(items: list, folder: Path, mode: str = "practice", bare: bool = False, loop: bool = False,
         speed: float = 1.0, labels: dict | None = None, language: str = "en", wait_s: float = 8.0,
         use_server: bool = True, opener=webbrowser.open, paused: bool = False) -> dict:
    """Open the player for these items and report whether the browser confirmed it started.

    `paused` opens the page without starting the sound. In one turn the tools run before the
    reply text, so a player that starts by itself is heard before the learner reads what it is
    for: they meet an unknown page already making noise. Opened paused, the warning and the page
    fit in the same turn and pressing play stays with the learner. What is waited for changes
    with it: a paused page can only confirm that it loaded.

    It is also the only state an instruction can count on. Whether a browser starts the sound by
    itself is not decided the same way every time: the same command, same arguments, same
    machine, five minutes apart, came back `playing` once and `waiting_for_play` the next. So
    neither "say it is about to play" nor "say nothing, it is already playing" is a rule that
    holds, and the only way to write one is to take the decision away from the browser."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    tracks = make_tracks(items)
    spec = {"tracks": tracks, "mode": mode, "bare": bare, "loop": loop, "speed": speed,
            "labels": labels or {}, "language": language, "paused": paused}
    player_page(tracks, ["x"] * len(tracks), mode=mode, labels=labels)   # validate before anything opens
    done = ("waiting_for_play", "playing", "error") if paused else ("playing", "error")
    info = (running_server(folder) or start_server(folder)) if use_server else None
    if info:
        try:
            version = _request(info["url"] + "load", spec)["version"]
            seconds = (info.get("ping") or {}).get("page_seconds_ago")
            reused = seconds is not None and seconds < 6     # an open page reloads itself in its tab
            if not reused and not opener(info["url"]):
                raise MediaError("no web browser could be opened", 3)
            result = {"backend": "browser", "url": info["url"], "reused_tab": reused, "items": len(tracks)}
            deadline = time.monotonic() + wait_s
            while True:
                found = summarize(_read_json(folder / STATUS_FILE), version)
                if found["state"] in done or time.monotonic() >= deadline:
                    break
                time.sleep(0.25)
            result.update(found)
            result["say"] = {"playing": "the learner's browser is playing it",
                             "error": "the browser could not play a file: see errors",
                             "waiting_for_play": ("the page is open and waiting: tell the learner to press play"
                                                  if paused else
                                                  "the page is open but the browser did not start the sound by "
                                                  "itself: tell the learner to press play on the page"),
                             "not_confirmed": "no sign from the browser yet: ask the learner whether a page "
                                              "opened; `media status` checks again"}[found["state"]]
            return result
        except MediaError:
            raise
        except Exception:
            pass   # the server stopped answering: the local page below still works
    page = player_page(tracks, [Path(t["file"]).as_uri() for t in tracks], mode=mode, bare=bare, loop=loop,
                       speed=speed, labels=labels, language=language, paused=paused)
    target = folder / PAGE_FILE
    target.write_text(page, encoding="utf-8", newline="\n")
    if not opener(target.resolve().as_uri()):
        raise MediaError("no web browser could be opened", 3)
    return {"backend": "browser-file", "page": str(target), "items": len(tracks), "state": "not_confirmed",
            "say": "opened as a local page; its start cannot be confirmed: ask the learner whether it plays"}


def status(folder: Path) -> dict:
    info = running_server(folder)
    spec = _read_json(Path(folder) / SPEC_FILE, {}) or {}
    found = summarize(_read_json(Path(folder) / STATUS_FILE), spec.get("version"))
    found.update(server=bool(info), page_open=bool(info and (info["ping"].get("page_seconds_ago") or 99) < 6),
                 items=len(spec.get("tracks") or []))
    return found


# --------------------------------------------------------------------------- PDF

def pdf_route(file, page: int, viewer: list | None = None) -> tuple[str, object]:
    """How a PDF page is shown: ("viewer", argument list) when the configuration names a viewer
    (its arguments may hold {file} and {page}; a viewer that can reuse its window gets its own
    flag there), else ("browser", "file:///...#page=N")."""
    if page < 1:
        raise MediaError("pages are 1-based PDF page numbers")
    path = Path(file).resolve()
    if viewer:
        if not (isinstance(viewer, list) and all(isinstance(a, str) for a in viewer)):
            raise MediaError("the PDF viewer must be a list of arguments, e.g. [\"viewer\", \"{file}\"]")
        args = [a.replace("{file}", str(path)).replace("{page}", str(page)) for a in viewer]
        if not any("{file}" in a for a in viewer):
            args.append(str(path))
        return "viewer", args
    return "browser", f"{path.as_uri()}#page={page}"


def _png(width: int, height: int, rows: list[bytes], channels: int) -> bytes:
    """A PNG from raw 8-bit RGB or RGBA rows, with the standard library."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return len(data).to_bytes(4, "big") + body + (zlib.crc32(body) & 0xFFFFFFFF).to_bytes(4, "big")
    color = {3: 2, 4: 6}[channels]
    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, color, 0, 0, 0])
    raw = b"".join(b"\x00" + r for r in rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def page_image(file, page: int, out, dpi: int = 150) -> dict:
    """Render one PDF page to a PNG (pypdfium2, optional). For reading a page as an image."""
    path = Path(file)
    if not path.is_file():
        raise MediaError(f"{path} does not exist", 2)
    try:
        import pypdfium2 as pdfium  # type: ignore
    except ImportError as e:
        raise MediaError("page images need the optional package pypdfium2: run this command as "
                         "`uv run --with pypdfium2 --script media.py page-image ...`, or, inside a course "
                         "whose course.yaml declares the `pdf` extra, as `uv run --script tools/study.py "
                         "media page-image ...`", 1) from e
    doc = pdfium.PdfDocument(path.read_bytes())   # from memory: paths with any character work
    if not 1 <= page <= len(doc):
        raise MediaError(f"the PDF has {len(doc)} pages; page {page} does not exist", 2)
    bitmap = doc[page - 1].render(scale=dpi / 72, rev_byteorder=True)
    width, height, stride = bitmap.width, bitmap.height, bitmap.stride
    channels = getattr(bitmap, "n_channels", 3)
    buf = bytes(bitmap.buffer)
    rows = [buf[y * stride:y * stride + width * channels] for y in range(height)]
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(_png(width, height, rows, channels if channels in (3, 4) else 3))
    return {"file": str(out), "page": page, "width": width, "height": height}


def pdf_page_html(pdf_name: str, image: Path, page: int, labels: dict | None = None, language: str = "en") -> str:
    lab = {**DEFAULT_LABELS, **(labels or {})}
    e = html.escape
    title = lab["pdf.page_title"].replace("{file}", pdf_name).replace("{first}", str(page)).replace("{last}", str(page))
    caption = lab["pdf.page"].replace("{page}", str(page))
    return (f'<!doctype html>\n<html lang="{e(language)}">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{e(title)}</title>\n'
            f'<style>body {{ font-family: system-ui, sans-serif; margin: 1rem auto; max-width: 60rem; padding: 0 1rem; '
            f'background: #fff; color: #111; }} img {{ max-width: 100%; border: 1px solid #999; }} '
            f'@media (prefers-color-scheme: dark) {{ body {{ background: #111; color: #eee; }} }}</style>\n'
            f'</head>\n<body>\n  <h1>{e(title)}</h1>\n  <figure><img src="{e(Path(image).resolve().as_uri(), quote=True)}" '
            f'alt="{e(caption, quote=True)}"><figcaption>{e(caption)}</figcaption></figure>\n</body>\n</html>\n')


def open_pdf(file, page: int, folder: Path, viewer: list | None = None, labels: dict | None = None,
             language: str = "en", opener=webbrowser.open, launcher=subprocess.Popen) -> dict:
    """Show a PDF page: the configured viewer, else the browser at the page, else the page
    rendered to an image in a local page (the same file each time, so tabs do not multiply)."""
    path = Path(file)
    if not path.is_file():
        raise MediaError(f"{path} does not exist", 2)
    kind, target = pdf_route(path, page, viewer)
    notes = []
    if kind == "viewer":
        program = target[0]
        if shutil.which(program) or Path(program).is_file():
            launcher(target)
            return {"backend": "viewer", "args": target}
        notes.append(f"the configured viewer {program!r} was not found; the browser was used")
        kind, target = pdf_route(path, page)
    if opener(target):
        # `#page=N` is a request, not a guarantee: a browser's own viewer may ignore it and show
        # the cover. Nothing here can see which page ended up on screen, and reporting a clean
        # success for something that was not verified moves the detection to the learner, in the
        # middle of a lesson. So the uncertainty travels with the result. `media page-image`
        # renders the page itself when being sure matters more than reading on from there.
        notes.append("the browser's own viewer may ignore the page that was asked for and open the "
                     "first page instead; nothing here can tell which one is on screen")
        return {"backend": "browser-pdf", "url": target, "page": page, "notes": notes,
                "say": f"tell the learner which page to go to ({page}): the browser may have opened "
                       f"the book at the beginning"}
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    image = page_image(path, page, folder / "pdf-page.png")
    html_file = folder / PDF_PAGE_FILE
    html_file.write_text(pdf_page_html(path.name, Path(image["file"]), page, labels, language), encoding="utf-8",
                         newline="\n")
    if not opener(html_file.resolve().as_uri()):
        raise MediaError("no web browser could be opened", 3)
    return {"backend": "browser-image", "page": str(html_file), "notes": notes}


# --------------------------------------------------------------------------- command line

def default_folder() -> Path:
    return Path(os.environ.get("COURSECHEF_TMP") or Path(tempfile.gettempdir()) / "coursechef") / "media"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="media.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    x = sub.add_parser("play", help="play audio in the browser: one file, a segment or a numbered list")
    x.add_argument("files", nargs="*")
    x.add_argument("--list", help="a playlist: JSON [{file, start, end, label}] or one file per line")
    x.add_argument("--start", help="seconds or m:ss (only with one file)")
    x.add_argument("--end", help="seconds or m:ss; empty: to the end of the track")
    x.add_argument("--mode", choices=MODES, default="practice")
    x.add_argument("--bare", action="store_true", help="only the player and item numbers: no names or titles")
    x.add_argument("--loop", action="store_true")
    x.add_argument("--speed", type=float, default=1.0)
    x.add_argument("--labels", help="a JSON file with the page's strings in the learner's language")
    x.add_argument("--language", default="en")
    x.add_argument("--paused", action="store_true",
                   help="open the page without starting the sound: in one turn the tools run before the reply, so tell the learner what it is and let them press play")
    x.add_argument("--wait", type=float, default=8.0, help="seconds to wait for the browser's confirmation")
    x.add_argument("--no-server", action="store_true", help="write a local page; its start cannot be confirmed")
    x.add_argument("--dir", help="scratch folder for pages and status (default: the system temp folder)")
    x = sub.add_parser("pdf", help="show a PDF page: configured viewer, else browser, else a page image")
    x.add_argument("file")
    x.add_argument("--page", type=int, required=True)
    x.add_argument("--viewer", help='JSON argument list with {file} and {page}, e.g. ["viewer", "-page", "{page}", "{file}"]')
    x.add_argument("--dir")
    x = sub.add_parser("page-image", help="render one PDF page to a PNG (needs pypdfium2)")
    x.add_argument("file")
    x.add_argument("--page", type=int, required=True)
    x.add_argument("--out", required=True)
    x.add_argument("--dpi", type=int, default=150)
    x = sub.add_parser("status", help="whether the learner's browser loaded and started the last play")
    x.add_argument("--dir")
    x = sub.add_parser("serve", help=argparse.SUPPRESS)
    x.add_argument("--dir", required=True)
    a = p.parse_args(argv)
    folder = Path(a.dir) if getattr(a, "dir", None) else default_folder()
    try:
        if a.command == "play":
            items = load_list(a.list) if a.list else [{"file": f} for f in a.files]
            if len(items) == 1 and (a.start or a.end):
                items[0].update(start=a.start, end=a.end)
            elif a.start or a.end:
                raise MediaError("--start and --end go with one file; give a list's segments in the --list file")
            labels = _read_json(Path(a.labels)) if a.labels else None
            result = play(items, folder, a.mode, a.bare, a.loop, a.speed, labels, a.language, a.wait,
                          paused=a.paused,
                          use_server=not a.no_server)
        elif a.command == "pdf":
            result = open_pdf(a.file, a.page, folder, json.loads(a.viewer) if a.viewer else None)
        elif a.command == "page-image":
            result = page_image(a.file, a.page, a.out, a.dpi)
        elif a.command == "status":
            result = status(folder)
        else:
            MediaServer(folder).serve()
            return 0
    except MediaError as e:
        print(f"error: {e}", file=sys.stderr)
        return e.code
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
