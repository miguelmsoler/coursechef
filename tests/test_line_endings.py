"""LF everywhere: every text file the tools write uses LF line endings, on every system.
(A CRLF written on Windows shows up as a whole-file diff on the next machine and breaks
line-based readers; the kit writes through io.atomic_write, which must never translate.)"""
from conftest import item
from coursechef import media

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


def test_media_pages_and_status_are_written_with_lf(tmp_path):
    track = tmp_path / "a.mp3"
    track.write_bytes(b"ID3")
    media.play([str(track)], tmp_path, use_server=False, opener=lambda url: True)
    media._write_json(tmp_path / media.STATUS_FILE, {"events": [{"type": "playing"}]})
    (tmp_path / "pdf.html").write_text(media.pdf_page_html("b.pdf", tmp_path / "p1.png", 1), encoding="utf-8",
                                       newline="\n")
    assert crlf_files(tmp_path) == []
