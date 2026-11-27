"""LF everywhere: every text file the tools write uses LF line endings, on every system.
(A CRLF written on Windows shows up as a whole-file diff on the next machine and breaks
line-based readers; the kit writes through io.atomic_write, which must never translate.)"""
from conftest import item
from studykit import audio, pdf

TEXT = {".md", ".yaml", ".yml", ".json", ".jsonl", ".txt", ".py", ".html"}


def crlf_files(root):
    return [p.relative_to(root).as_posix() for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix in TEXT and b"\r\n" in p.read_bytes()]


def test_a_generated_and_used_course_has_no_crlf(course, run, clock):
    run("plan", "propose", "--write")
    run("events", "add", data=[item(1, 1, True), item(1, 2, False, tags=["empty_set"])])
    run("cards", "add", data=[{"prompt": "the ___ set", "answer": "empty", "origin": "ex 1"}])
    run("note", "info", "line one")
    run("incident", "none")
    run("next", "write")
    run("derive")
    assert crlf_files(course.root) == []


def test_media_pages_are_written_with_lf(tmp_path, monkeypatch):
    monkeypatch.setattr(audio.webbrowser, "open", lambda url: True)
    audio.open_page(audio.player_page(tmp_path / "a.mp3", 0, 3), tmp_path)
    (tmp_path / "pages.html").write_bytes(pdf.pages_page("b.pdf", [tmp_path / "p1.jpg"], 1).encode("utf-8"))
    assert crlf_files(tmp_path) == []
