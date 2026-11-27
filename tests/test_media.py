"""Media without a device: the browser audio page, the console player's state machine, the PDF
pages page. Opening a browser, a sound device or a window is a manual test (docs/manual-tests.md)."""
import array
import html
import json
import re

import pytest

from studykit import audio, pdf
from studykit.io import StudyError
from studykit.locale import KEYS, Messages

RATE = 10   # ten frames per second keeps the arithmetic readable
ODD_NAME = "lesson #1 \u00f1and\u00fa \"quoted\" & <b>it's.mp3"


def script_values(page):
    """The values the page's script starts from, read back as JSON."""
    found = re.search(r"const S = (.+?), E = (.+?), SPEEDS = (\[.+?\]);", page)
    return json.loads(found.group(1)), json.loads(found.group(2)), json.loads(found.group(3))


# --------------------------------------------------------------------------- the browser page

def test_page_plays_exactly_the_segment(tmp_path):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"")
    page = audio.player_page(f, 12.5, 40, speed=0.82)
    assert script_values(page) == (12.5, 40.0, audio.SPEEDS)
    assert "a.playbackRate = 0.8;" in page
    assert "Segment: from 12.5 s to 40 s" in page
    whole = audio.player_page(f)                                    # no segment: start 0, no end
    assert script_values(whole)[:2] == (0.0, None)
    assert '<input type="checkbox" id="loop">' in whole
    assert '<input type="checkbox" id="loop" checked>' in audio.player_page(f, loop=True)


def test_page_rejects_an_empty_or_reversed_segment(tmp_path):
    for start, end in ((10, 10), (10, 5), (-1, 3)):
        with pytest.raises(StudyError):
            audio.player_page(tmp_path / "a.mp3", start, end)


def test_page_escapes_paths_with_spaces_accents_and_quotes(tmp_path):
    f = tmp_path / ODD_NAME          # never written: Windows forbids some of these characters
    page = audio.player_page(f, 1, 2)
    src = re.search(r'<audio id="player" controls preload="auto" src="([^"]*)"', page).group(1)
    uri = html.unescape(src)
    assert uri == f.resolve().as_uri() and " " not in uri and '"' not in uri and "<" not in uri
    assert "<b>it" not in page                                       # the name never becomes markup
    assert html.escape(ODD_NAME) in page                              # but it is shown, escaped
    assert page.count("<script>") == 1 and page.count("</script>") == 1


def test_page_controls_are_visible_and_come_from_the_catalog(tmp_path):
    page = audio.player_page(tmp_path / "a.mp3", 0, 3)
    m = Messages()
    assert "<audio id=\"player\" controls" in page                   # the browser's own controls, visible
    for key, action in audio.PAGE_BUTTONS:
        assert key in KEYS and f'data-action="{action}">{html.escape(m.msg(key))}</button>' in page
        assert f"{action}:" in page                                   # every button has its action
    assert html.escape(m.msg("audio.press_play")) in page and 'id="hint" hidden' in page
    assert json.dumps(m.msg("audio.segment_end")) in page             # the end of the segment is said
    assert "src=\"http" not in page and "<script src" not in page      # nothing external


def test_page_in_another_language(tmp_path):
    es = Messages({"language": "es", "messages": {"audio.button.replay": "De nuevo", "audio.page_title": "Audio: {file}"}})
    page = audio.player_page(tmp_path / "a.mp3", 0, 3, m=es)
    assert '<html lang="es">' in page and ">De nuevo</button>" in page


def test_window_falls_back_when_no_browser_opens(tmp_path, monkeypatch):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"")
    opened = []
    monkeypatch.setattr(audio.webbrowser, "open", lambda url: opened.append(url) or True)
    result = audio.play_in_window("s.py", f, 1, 2, 1.0, folder=tmp_path / "scratch")
    assert result["backend"] == "browser" and opened[0].startswith("file:")
    assert (tmp_path / "scratch" / "player.html").read_text(encoding="utf-8").startswith("<!doctype html>")
    monkeypatch.setattr(audio.webbrowser, "open", lambda url: False)
    monkeypatch.setattr(audio, "miniaudio_available", lambda: False)
    monkeypatch.setattr(audio, "open_with_os", lambda path: "os-default")
    assert audio.play_in_window("s.py", f, 1, 2, 1.0, folder=tmp_path / "scratch")["backend"] == "os-default"
    with pytest.raises(StudyError):
        audio.play_in_window("s.py", tmp_path / "missing.mp3", 1, 2, 1.0, folder=tmp_path)


# --------------------------------------------------------------------------- the console player

def state(seconds=60, start=None, end=None, **kw):
    return audio.PlayerState(array.array("h", range(seconds * RATE)), start, end, rate=RATE, **kw)


def test_console_controls_move_within_the_segment():
    p = state(start=10, end=30)
    assert (p.a, p.b, p.pos) == (100, 300, 100)
    p.command("n")
    assert p.pos == 150                              # forward 5 s
    p.command("b")
    p.command("b")
    assert p.pos == 100                              # back never leaves the segment
    p.pos = 290
    p.command("n")
    assert p.pos == 300                              # forward stops at the end
    p.command("")
    assert p.paused
    p.command("r")
    assert p.pos == 100 and not p.paused
    assert p.command("x") is True and p.command("q") is False


def test_console_loop_and_a_finished_segment_says_so():
    p = state(start=0, end=2)
    chunk, pad = p.take(30)
    assert len(chunk) == 20 and pad == 10
    chunk, _ = p.take(5)
    assert len(chunk) == 0 and p.finished.is_set()
    assert Messages().msg("audio.segment_end") in p.status()      # it never stops silently
    looped = state(start=0, end=2, loop=True)
    looped.take(20)
    chunk, _ = looped.take(5)
    assert list(chunk) == [0, 1, 2, 3, 4] and not looped.finished.is_set()


def test_console_speed_steps_and_status_line():
    p = state(speed=0.82)
    assert p.speed == 0.8
    for _ in range(3):
        p.command("s")
    assert p.speed == 0.6 and p.speed_changed is False      # already the slowest: nothing to reopen
    p.command("f")
    assert p.speed == 0.7 and p.speed_changed is True
    p.command("")
    p.command("l")
    assert p.status() == "speed x0.7 (paused) (loop)"
    for key in "rbnlsf":
        assert f" {key} " in Messages().msg("audio.help")     # the help names every key


def test_console_command_line():
    args = audio.console_command("s.py", "a b.mp3", 1.5, None, 0.8, True, "/c")
    assert args[2:] == ["s.py", "audio", "play", "a b.mp3", "--speed", "0.8", "--start", "1.5", "--loop",
                        "--course", "/c"]


# --------------------------------------------------------------------------- PDF pages in the browser

def test_pdf_pages_page_escapes_and_numbers_pages(tmp_path):
    imgs = [tmp_path / "p 007.jpg", tmp_path / "p008 \u00e9.jpg"]
    page = pdf.pages_page('book "one" <x>.pdf', imgs, 7)
    assert "book &quot;one&quot; &lt;x&gt;.pdf: pages 7-8" in page
    srcs = re.findall(r'<img src="([^"]*)"', page)
    assert [html.unescape(s) for s in srcs] == [i.resolve().as_uri() for i in imgs]
    assert "<figcaption>Page 7</figcaption>" in page and "<figcaption>Page 8</figcaption>" in page


def test_pdf_show_falls_back_to_the_pdf_at_that_page(tmp_path, monkeypatch):
    f = tmp_path / "scan.pdf"
    f.write_bytes(b"%PDF-1.4 not really")
    opened = []
    monkeypatch.setattr(pdf, "render_pages", lambda *a, **k: (_ for _ in ()).throw(StudyError("no renderer")))
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url) or True)
    result = pdf.open_pages(f, 3, 4, tmp_path / "out")
    assert result["backend"] == "browser-pdf" and opened == [f.resolve().as_uri() + "#page=3"]
    with pytest.raises(StudyError):
        pdf.open_pages(f, 0, 1, tmp_path / "out")
