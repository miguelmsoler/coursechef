"""Media without a browser or a device: media.py's pages, playlists, local server, PDF routes and
page images, and the console player's state machine. What needs a real browser, sound card or
operating system is in docs/media.md."""
import array
import ast
import html
import json
import re
import threading
import time
import urllib.error
import urllib.request
import zlib

import pytest

from conftest import KIT, as_json
from coursechef import audio, media
from coursechef.locale import KEYS, Messages

RATE = 10   # ten frames per second keeps the console arithmetic readable
# spaces, accents, a slashed o, an apostrophe, & and # (meaningful in addresses): a valid file name everywhere
ODD = "lesson #1 \u00f1and\u00fa \u00d8resund & it's"


def audio_file(folder, name="a.mp3", data=b"ID3" + bytes(range(256)) * 40):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def config(page):
    """The configuration the page's script starts from, read back as JSON."""
    found = re.search(r"const CFG = (\{.*?\});\n", page, re.S).group(1)
    return json.loads(found.replace("<\\/", "</"))


# --------------------------------------------------------------------------- self-contained

def test_media_py_is_self_contained():
    """Existing courses copy this one file: it imports only the standard library (pypdfium2 is
    optional) and nothing from the rest of the kit."""
    import sys
    tree = ast.parse((KIT / "core" / "coursechef" / "media.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0, "media.py must not import from the kit"
            names = [node.module.split(".")[0]]
        elif isinstance(node, ast.Import):
            names = [a.name.split(".")[0] for a in node.names]
        else:
            continue
        for name in names:
            assert name in sys.stdlib_module_names or name == "pypdfium2", name


def test_every_label_is_in_the_catalog_with_the_same_placeholders():
    from coursechef.locale import placeholders
    en = Messages()
    for key, text in media.DEFAULT_LABELS.items():
        assert key in KEYS, key
        assert placeholders(text) == set(KEYS[key]) == placeholders(en.msg(key)), key


# --------------------------------------------------------------------------- times, tracks, lists

@pytest.mark.parametrize("raw, seconds", [("92", 92.0), ("92.5", 92.5), ("1:32", 92.0), ("1:02:03", 3723.0),
                                          (0, 0.0), (None, None), ("", None)])
def test_parse_time(raw, seconds):
    assert media.parse_time(raw) == seconds


@pytest.mark.parametrize("raw", ["1:2:3:4", "abc", "-5", "1:-2"])
def test_parse_time_rejects(raw):
    with pytest.raises(media.MediaError):
        media.parse_time(raw)


def test_tracks_keep_order_numbering_and_bounds(tmp_path):
    files = [audio_file(tmp_path, f"s{n}.mp3") for n in (3, 1, 2)]
    tracks = media.make_tracks([{"file": str(files[0]), "start": "1:32"}, str(files[1]),
                                {"file": str(files[2]), "start": 5, "end": 9.5, "label": "third"}])
    assert [(t["n"], t["name"]) for t in tracks] == [(1, "s3.mp3"), (2, "s1.mp3"), (3, "s2.mp3")]
    assert (tracks[0]["start"], tracks[0]["end"]) == (92.0, None)       # resume at 1:32, to the end
    assert (tracks[2]["start"], tracks[2]["end"], tracks[2]["label"]) == (5.0, 9.5, "third")
    for bad in ({"file": str(files[0]), "start": 10, "end": 10}, {"file": str(files[0]), "start": 10, "end": 4}):
        with pytest.raises(media.MediaError):
            media.make_tracks([bad])
    with pytest.raises(media.MediaError) as e:
        media.make_tracks([str(tmp_path / "missing.mp3")])
    assert e.value.code == 2
    with pytest.raises(media.MediaError):
        media.make_tracks([])


def test_playlist_file_json_or_lines_relative_to_the_list(tmp_path):
    folder = tmp_path / ODD
    for n in (1, 2):
        audio_file(folder, f"{n:02d}.wav")
    lines = folder / "list.txt"
    lines.write_text("01.wav\n\n02.wav\n", encoding="utf-8")
    assert [t["name"] for t in media.make_tracks(media.load_list(lines))] == ["01.wav", "02.wav"]
    js = folder / "list.json"
    js.write_text(json.dumps([{"file": "02.wav", "end": "0:03"}, {"file": "01.wav"}]), encoding="utf-8")
    tracks = media.make_tracks(media.load_list(js))
    assert [t["name"] for t in tracks] == ["02.wav", "01.wav"] and tracks[0]["end"] == 3.0


# --------------------------------------------------------------------------- the page

def test_page_numbers_a_playlist_and_carries_each_segment(tmp_path):
    tracks = media.make_tracks([{"file": str(audio_file(tmp_path, f"{n}.mp3")), "start": n, "end": n + 4}
                                for n in range(1, 6)])
    page = media.player_page(tracks, [f"/t/media/{k}" for k in range(5)])
    cfg = config(page)
    assert [(t["n"], t["src"], t["start"], t["end"]) for t in cfg["tracks"]] == \
        [(n, f"/t/media/{n - 1}", float(n), float(n + 4)) for n in range(1, 6)]
    assert cfg["labels"]["audio.item"] == "Item {n} of {total}"
    for action in ("previous", "next", "toggle", "back", "replay", "slower", "faster"):
        assert f'data-action="{action}"' in page and f"{action}:" in page
    single = media.player_page(tracks[:1], ["x"])
    assert 'data-action="next"' not in single                       # no list buttons for one item


def test_modes_practice_and_listen(tmp_path):
    tracks = media.make_tracks([str(audio_file(tmp_path))])
    practice = media.player_page(tracks, ["x"], speed=0.82, loop=True)
    assert config(practice)["rate"] == 0.8 and 'id="loop" checked' in practice and "slower" in practice
    listen = media.player_page(tracks, ["x"], mode="listen", speed=0.6, loop=True)
    cfg = config(listen)
    assert cfg["mode"] == "listen" and cfg["rate"] == 1.0                # normal speed, nothing altered
    assert 'id="loop"' not in listen and 'data-action="slower"' not in listen
    assert 'data-action="toggle"' in listen and 'data-action="back"' in listen   # controls stay available
    with pytest.raises(media.MediaError):
        media.player_page(tracks, ["x"], mode="karaoke")


def test_bare_page_shows_no_names_or_titles(tmp_path):
    tracks = media.make_tracks([{"file": str(audio_file(tmp_path, "the answer is forty-two.mp3")),
                                 "label": "sentence: the answer"}])
    page = media.player_page(tracks, ["x"], bare=True)
    assert "forty-two" not in page and "the answer" not in page and "<h1>" not in page
    assert 'id="player"' in page and 'id="pos"' in page       # a player with no names is still a player


def test_page_escapes_names_with_spaces_accents_and_quotes(tmp_path):
    name = ODD + ' "quoted" <b>.mp3'                       # never written: Windows forbids " < >
    track = {"n": 1, "file": str(tmp_path / name), "name": name, "start": 0.0, "end": None, "label": "</script>"}
    page = media.player_page([track], [(tmp_path / name).as_uri()])
    assert "<b>" not in page.split("<script>")[0] and html.escape(name) in page
    assert page.count("</script>") == 1                                     # a label cannot close the script
    cfg = config(page)
    assert cfg["tracks"][0]["name"] == name and cfg["tracks"][0]["label"] == "</script>"
    assert " " not in cfg["tracks"][0]["src"] and '"' not in cfg["tracks"][0]["src"]


def test_page_never_stops_silently_and_asks_to_press_play(tmp_path):
    page = media.player_page(media.make_tracks([str(audio_file(tmp_path))]), ["x"])
    for key in ("audio.press_play", "audio.segment_end", "audio.list_end", "audio.error"):
        assert key in config(page)["labels"]
    assert 'id="hint" hidden' in page and html.escape(media.DEFAULT_LABELS["audio.press_play"]) in page
    assert "<script src" not in page and "http" not in page.split("<script>")[0]     # nothing external


def test_page_in_the_learners_language(tmp_path):
    labels = {"audio.button.next": "Siguiente", "audio.item": "\u00cdtem {n} de {total}"}
    tracks = media.make_tracks([str(audio_file(tmp_path, "a.mp3")), str(audio_file(tmp_path, "b.mp3"))])
    page = media.player_page(tracks, ["x", "y"], labels=labels, language="es-AR")
    assert '<html lang="es-AR">' in page and ">Siguiente</button>" in page
    assert config(page)["labels"]["audio.item"] == labels["audio.item"]


# --------------------------------------------------------------------------- the local server

@pytest.fixture
def server(tmp_path):
    srv = media.MediaServer(tmp_path / "scratch", idle_stop_s=60)
    thread = threading.Thread(target=srv.serve, daemon=True)
    thread.start()
    yield srv
    srv.httpd.shutdown()
    thread.join(5)


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, dict(r.headers), r.read()


def test_server_serves_the_page_and_ranges_and_records_events(server, tmp_path):
    f = audio_file(tmp_path / ODD, "track one.mp3")
    data = f.read_bytes()
    spec = {"tracks": media.make_tracks([{"file": str(f), "start": "0:02", "end": None}]), "mode": "practice"}
    assert media._request(server.url("load"), spec)["version"] == 1
    status, headers, body = get(server.url())
    page = body.decode("utf-8")
    assert status == 200 and config(page)["tracks"][0]["src"] == f"/{server.token}/media/0"
    assert config(page)["events"] == f"/{server.token}/event" and config(page)["version"] == 1
    status, headers, body = get(server.url("media/0"))
    assert status == 200 and body == data and headers["Content-Type"] == "audio/mpeg"
    assert headers["Accept-Ranges"] == "bytes"
    status, headers, body = get(server.url("media/0"), {"Range": "bytes=100-199"})
    assert status == 206 and body == data[100:200] and headers["Content-Range"] == f"bytes 100-199/{len(data)}"
    status, _, body = get(server.url("media/0"), {"Range": "bytes=-10"})
    assert status == 206 and body == data[-10:]
    with pytest.raises(urllib.error.HTTPError) as e:
        get(server.url("media/0"), {"Range": f"bytes={len(data) + 5}-"})
    assert e.value.code == 416
    for path in ("media/7", "nothing"):
        with pytest.raises(urllib.error.HTTPError):
            get(server.url(path))
    with pytest.raises(urllib.error.HTTPError):                         # without the token: nothing
        get(f"http://127.0.0.1:{server.port}/")
    for kind in ("page_loaded", "playing", "invented"):
        media._request(server.url("event"), {"type": kind, "item": 1, "time": 2.0, "version": 1})
    status_file = json.loads((tmp_path / "scratch" / media.STATUS_FILE).read_text(encoding="utf-8"))
    assert [e["type"] for e in status_file["events"]] == ["page_loaded", "playing"]
    found = media.summarize(status_file, 1)
    assert found["state"] == "playing" and found["page_loaded"] and found["started"]
    assert json.loads(get(server.url("state"))[2]) == {"version": 1}
    assert media._request(server.url("load"), spec)["version"] == 2       # an open page reloads in its tab
    assert media.running_server(tmp_path / "scratch")["ping"]["version"] == 2


def test_the_page_can_be_opened_without_starting_the_sound(tmp_path):
    """In one turn the tools run before the reply text, so a player that starts by itself is heard
    before the learner reads what it is for: an unknown page, already making noise. Opened paused,
    the warning and the page fit in the same turn and pressing play stays with the learner."""
    f = audio_file(tmp_path, "x.ogg")
    tracks = media.make_tracks([{"file": str(f), "start": 0, "end": None}])
    assert config(media.player_page(tracks, ["s"]))["autostart"] is True          # unchanged default
    assert config(media.player_page(tracks, ["s"], paused=True))["autostart"] is False

    import pathlib
    opened = []
    page = media.play([{"file": str(f)}], tmp_path / "scratch", paused=True, use_server=False,
                      opener=lambda url: opened.append(url) or True)
    assert page["backend"] == "browser-file" and opened
    assert config(pathlib.Path(page["page"]).read_text(encoding="utf-8"))["autostart"] is False


def test_a_server_of_another_build_is_not_reused(server, tmp_path):
    """A server outlives the command that started it. When the kit's player is fixed while one is
    still running, the running one goes on serving the page it was born with, and the reader sees
    the defect that was already corrected. It is dropped instead, and a fresh one takes over."""
    folder = tmp_path / "scratch"
    discoverable(folder)                                       # this build: reused
    info = json.loads((folder / media.SERVER_FILE).read_text(encoding="utf-8"))
    assert info["build"] == media._build()
    info["build"] = "0ldbui1d"                                 # as an earlier kit would have left it
    (folder / media.SERVER_FILE).write_text(json.dumps(info), encoding="utf-8")
    assert media.running_server(folder) is None
    assert not (folder / media.SERVER_FILE).exists()


def test_server_stops_when_idle(tmp_path):
    srv = media.MediaServer(tmp_path / "s", idle_stop_s=0.3)
    thread = threading.Thread(target=srv.serve, daemon=True)
    thread.start()
    thread.join(10)
    assert not thread.is_alive() and not (tmp_path / "s" / media.SERVER_FILE).exists()


def test_byte_ranges():
    assert media.byte_range(None, 100) is None
    assert media.byte_range("bytes=0-", 100) == (0, 99)
    assert media.byte_range("bytes=10-2000", 100) == (10, 99)
    assert media.byte_range("bytes=-30", 100) == (70, 99)
    with pytest.raises(ValueError):
        media.byte_range("bytes=100-", 100)


def test_summarize_states():
    def ev(kind, v=3):
        return {"type": kind, "version": v}
    assert media.summarize(None, 3)["state"] == "not_confirmed"
    assert media.summarize({"events": [ev("playing", 2)]}, 3)["state"] == "not_confirmed"   # an older play
    assert media.summarize({"events": [ev("page_loaded")]}, 3)["state"] == "waiting_for_play"
    assert media.summarize({"events": [ev("page_loaded"), ev("error")]}, 3)["state"] == "error"
    done = media.summarize({"events": [ev("page_loaded"), ev("playing"), ev("ended")]}, 3)
    assert done["state"] == "playing" and done["ended"]


def discoverable(folder, timeout=5.0):
    """Wait until play() can find this folder's server. `serve()` writes the file that
    running_server() reads, so a test that starts the thread and calls play() at once races it:
    play() would not find the server, would start one of its own, and the events the fake browser
    posts to the first one would carry another version. Flaky, and the fault is the test's."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if media.running_server(folder):
            return
        time.sleep(0.02)
    raise AssertionError(f"the server of {folder} never became discoverable")


def test_play_confirms_through_the_server(tmp_path):
    srv = media.MediaServer(tmp_path / "scratch", idle_stop_s=60)
    threading.Thread(target=srv.serve, daemon=True).start()
    discoverable(tmp_path / "scratch")
    f = audio_file(tmp_path, "x.ogg")

    def browser(url):          # a fake browser: loads the page and reports that it plays
        def visit():
            page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
            cfg = config(page)
            for kind in ("page_loaded", "playing"):
                media._request(f"http://127.0.0.1:{srv.port}{cfg['events']}", {"type": kind, "version": cfg["version"]})
        threading.Thread(target=visit).start()
        return True

    try:
        result = media.play([{"file": str(f), "start": "0:01"}], tmp_path / "scratch", opener=browser, wait_s=5)
        assert result["backend"] == "browser" and result["state"] == "playing" and "playing" in result["say"]
        assert media.status(tmp_path / "scratch")["state"] == "playing"
    finally:
        srv.httpd.shutdown()


def test_play_without_a_server_writes_a_local_page_and_says_it_is_unconfirmed(tmp_path):
    f = audio_file(tmp_path / ODD, "a b.mp3")
    opened = []
    result = media.play([str(f)], tmp_path / "scratch", use_server=False, opener=lambda url: opened.append(url) or True)
    assert result["backend"] == "browser-file" and result["state"] == "not_confirmed"
    page = (tmp_path / "scratch" / media.PAGE_FILE).read_text(encoding="utf-8")
    assert config(page)["tracks"][0]["src"] == f.resolve().as_uri() and config(page)["events"] is None
    media.play([str(f)], tmp_path / "scratch", use_server=False, opener=lambda url: True)
    assert len(list((tmp_path / "scratch").glob("*.html"))) == 1          # the same page is reused
    with pytest.raises(media.MediaError):
        media.play([str(f)], tmp_path / "scratch", use_server=False, opener=lambda url: False)


# --------------------------------------------------------------------------- PDF

def test_pdf_route_viewer_or_browser(tmp_path):
    f = tmp_path / (ODD + ".pdf")
    kind, url = media.pdf_route(f, 12)
    assert kind == "browser" and url == f.resolve().as_uri() + "#page=12"
    kind, args = media.pdf_route(f, 3, ["viewer", "-reuse-instance", "-page", "{page}", "{file}"])
    assert kind == "viewer" and args == ["viewer", "-reuse-instance", "-page", "3", str(f.resolve())]
    assert media.pdf_route(f, 3, ["viewer"])[1] == ["viewer", str(f.resolve())]    # {file} added at the end
    for bad in ((f, 0, None), (f, 1, "viewer {file}")):
        with pytest.raises(media.MediaError):
            media.pdf_route(*bad)


def test_open_pdf_selection(tmp_path, monkeypatch):
    f = tmp_path / "book.pdf"
    f.write_bytes(b"%PDF-1.4")
    launched, opened = [], []
    result = media.open_pdf(f, 5, tmp_path, viewer=[str(f), "{page}"], launcher=launched.append,
                            opener=lambda u: opened.append(u) or True)          # an existing program file
    assert result["backend"] == "viewer" and launched == [[str(f), "5", str(f.resolve())]] and not opened
    result = media.open_pdf(f, 5, tmp_path, viewer=["no-such-viewer-xyz", "{file}"], launcher=launched.append,
                            opener=lambda u: opened.append(u) or True)
    assert result["backend"] == "browser-pdf" and opened[-1].endswith("#page=5") and result["notes"]
    # The page asked for is a request the browser's own viewer may ignore, and nothing here can
    # see the screen. Reporting a clean success would leave the learner to notice, mid-lesson,
    # that the book opened at the cover, so the result carries the doubt and the page number.
    assert result["page"] == 5 and "5" in result["say"]
    assert any("may ignore" in n for n in result["notes"])
    monkeypatch.setattr(media, "page_image", lambda file, page, out, dpi=150: {"file": str(out)})
    result = media.open_pdf(f, 5, tmp_path / "scratch", opener=lambda u: u.endswith(".html"))
    assert result["backend"] == "browser-image" and result["page"].endswith(media.PDF_PAGE_FILE)
    with pytest.raises(media.MediaError):
        media.open_pdf(tmp_path / "missing.pdf", 1, tmp_path)


def test_page_image_needs_pypdfium2(tmp_path, monkeypatch):
    f = tmp_path / "book.pdf"
    f.write_bytes(b"%PDF-1.4")
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name == "pypdfium2":
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(media.MediaError) as e:
        media.page_image(f, 1, tmp_path / "p.png")
    assert "pypdfium2" in str(e.value) and e.value.code == 1


def test_png_writer_is_valid():
    rows = [bytes([255, 0, 0, 0, 255, 0]), bytes([0, 0, 255, 255, 255, 255])]
    png = media._png(2, 2, rows, 3)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR"
    idat = png.index(b"IDAT")
    size = int.from_bytes(png[idat - 4:idat], "big")
    assert zlib.decompress(png[idat + 4:idat + 4 + size]) == b"\x00" + rows[0] + b"\x00" + rows[1]


def test_page_image_renders_a_real_pdf(tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    doc = pdfium.PdfDocument.new()
    doc.new_page(200, 100)
    src = tmp_path / (ODD + ".pdf")
    doc.save(str(src))
    result = media.page_image(src, 1, tmp_path / "out" / "p.png", dpi=72)
    assert (tmp_path / "out" / "p.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert (result["width"], result["height"]) == (200, 100)
    with pytest.raises(media.MediaError):
        media.page_image(src, 2, tmp_path / "p2.png")


def test_cli_media_and_audio_window_go_through_media(course, run, tmp_path, monkeypatch):
    f = audio_file(tmp_path, "x.mp3")
    calls = []

    def fake_play(items, folder, *a, **k):
        calls.append((items, folder, a, k))
        return {"backend": "browser", "state": "playing"}
    monkeypatch.setattr(media, "play", fake_play)
    _, out = run("media", "play", f, "--start", "1:32", "--mode", "listen")
    assert as_json(out)["state"] == "playing"
    items, folder, args, _ = calls[-1]
    assert items == [{"file": str(f), "start": "1:32", "end": None}] and args[0] == "listen"
    assert args[4]["audio.button.next"] == Messages.for_course(course).msg("audio.button.next")
    run("audio", "play", f, "--start", "2", "--end", "5", "--window")
    assert calls[-1][0] == [{"file": str(f), "start": 2.0, "end": 5.0}]
    run("media", "play", f, tmp_path / "y.mp3", "--start", "3", expect=1)   # a segment goes with one file
    monkeypatch.setattr(media, "status", lambda folder: {"state": "not_confirmed"})
    _, out = run("media", "status")
    assert as_json(out)["state"] == "not_confirmed"


# --------------------------------------------------------------------------- the console player (fallback)

def state(seconds=60, start=None, end=None, **kw):
    return audio.PlayerState(array.array("h", range(seconds * RATE)), start, end, rate=RATE, **kw)


def test_console_controls_move_within_the_segment():
    p = state(start=10, end=30)
    assert (p.a, p.b, p.pos) == (100, 300, 100)
    p.command("n")
    assert p.pos == 150
    p.command("b")
    p.command("b")
    assert p.pos == 100
    p.pos = 290
    p.command("n")
    assert p.pos == 300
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
    assert Messages().msg("audio.segment_end") in p.status()
    looped = state(start=0, end=2, loop=True)
    looped.take(20)
    chunk, _ = looped.take(5)
    assert list(chunk) == [0, 1, 2, 3, 4] and not looped.finished.is_set()


def test_console_speed_and_status_line():
    p = state(speed=0.82)
    assert p.speed == 0.8
    for _ in range(3):
        p.command("s")
    assert p.speed == 0.6 and p.speed_changed is False
    p.command("f")
    assert p.speed == 0.7 and p.speed_changed is True
    p.command("")
    p.command("l")
    assert p.status() == "speed x0.7 (paused) (loop)"
    for key in "rbnlsf":
        assert f" {key} " in Messages().msg("audio.help")


def test_console_command_line():
    args = audio.console_command("s.py", "a b.mp3", 1.5, None, 0.8, True, "/c")
    assert args[2:] == ["s.py", "audio", "play", "a b.mp3", "--speed", "0.8", "--start", "1.5", "--loop",
                        "--course", "/c"]
