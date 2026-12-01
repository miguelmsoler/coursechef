"""Inventory, PDF helpers, subtitles, audio maths and dependency reporting."""
import pytest

from conftest import EXAMPLE, as_json
from coursechef import audio, deps, inventory, subs
from coursechef.io import StudyError


@pytest.mark.parametrize("name, kind, role", [
    ("ps3_sol.pdf", "pdf", "key"), ("Pensa solvta (Teacher's Material).pdf", "pdf", "key"),
    ("answer-key-week2.pdf", "pdf", "key"), ("Soluciones cap 4.pdf", "pdf", "key"),
    ("pset2.pdf", "pdf", "exercises"), ("Livro de exercicios.pdf", "pdf", "exercises"),
    ("lec07.pdf", "pdf", "text"), ("01_welcome.mp4", "video", "video"), ("01_welcome.en.srt", "subtitle", "subtitles"),
    ("Capitulum I.mp3", "audio", "audio"), ("keyboard-layouts.pdf", "pdf", "text"),
    ("resolution-notes.pdf", "pdf", "text"),
])
def test_roles_keys_first(name, kind, role):
    from pathlib import Path
    assert inventory.kind_of(Path(name)) == kind
    assert inventory.role_of(name, kind) == role


def test_scan_example_and_material_types(tmp_path):
    inv = inventory.scan(EXAMPLE / "material", probe_pdfs=False)
    assert inv["keys_detected"] == ["01_sets/03_solutions.md", "02_functions/04_solutions.md"]
    assert inv["counts"]["subtitle"] == 1 and "video" in inv["suggested_modules"]
    mooc = tmp_path / "mooc"
    for week in ("01_week-one", "02_week-two"):
        for lesson in ("01_intro", "02_more"):
            d = mooc / week / lesson
            d.mkdir(parents=True)
            (d / "01_video.mp4").write_bytes(b"")
            (d / "01_video.en.srt").write_text("", encoding="utf-8")
    assert inventory.scan(mooc, probe_pdfs=False)["material_type"] == "mooc-download"
    ocw = tmp_path / "ocw"
    ocw.mkdir()
    for n in ("lec01.pdf", "lec02.pdf", "ps1.pdf", "ps1_sol.pdf"):
        (ocw / n).write_bytes(b"")
    inv = inventory.scan(ocw, probe_pdfs=False)
    assert inv["material_type"] == "open-courseware" and inv["keys_detected"] == ["ps1_sol.pdf"]
    with pytest.raises(StudyError):
        inventory.scan(tmp_path / "missing")


def test_pdf_probe_render_and_text(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    from coursechef import pdf
    writer = pypdf.PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=300, height=400)
    writer.add_outline_item("Chapter 1", 0)
    writer.add_outline_item("Chapter 2", 2)
    target = tmp_path / "blank scan \u00f1.pdf"
    with open(target, "wb") as fh:
        writer.write(fh)
    info = pdf.probe(target)
    assert info["pages"] == 3 and info["text_layer"] == "none" and info["quotable"] is False
    assert [(o["title"], o["page"]) for o in info["outline"]] == [("Chapter 1", 1), ("Chapter 2", 3)]
    assert pdf.extract_text(target, 1, 9) == {1: "", 2: "", 3: ""}
    with pytest.raises(StudyError):
        pdf.probe(tmp_path / "nope.pdf")
    if pdf._pdfium() is not None:
        pages = pdf.render_pages(target, 2, 3, tmp_path / "out")
        assert [p.name for p in pages] == ["p002.jpg", "p003.jpg"] and all(p.stat().st_size > 0 for p in pages)


def test_subtitles_to_transcript():
    text = (EXAMPLE / "material" / "02_functions" / "02_lecture.srt").read_text(encoding="utf-8")
    cues = subs.parse(text)
    assert len(cues) == 3 and cues[0]["start"] == 1.0 and cues[2]["end"] == 16.0
    md = subs.to_markdown(cues, "Lecture")
    assert "**[00:01–00:07]** A function assigns to each input exactly one output." in md
    assert "**[00:12–00:16]**" in md
    vtt = "WEBVTT\n\n00:00.000 --> 00:02.000\n<c>Hello</c> &amp; welcome\n\n00:02.000 --> 00:04.000\nHello &amp; welcome\n"
    cues = subs.parse(vtt)
    assert len(cues) == 1 and cues[0]["text"] == "Hello & welcome" and cues[0]["end"] == 4.0
    assert subs.clock(3725) == "1:02:05"


def test_audio_segment_maths():
    assert audio.segment_bounds(1000, 100, None, None) == (0, 1000)
    assert audio.segment_bounds(1000, 100, 2.5, 4.0) == (250, 400)
    assert audio.segment_bounds(1000, 100, 8.0, 99.0) == (800, 1000)
    with pytest.raises(StudyError):
        audio.segment_bounds(1000, 100, 5.0, 5.0)
    assert audio.nearest_speed(0.82) == 0.8 and audio.nearest_speed(5) == 1.3


def test_doctor_reports_exactly_what_is_missing(monkeypatch):
    """What `doctor` says has to be doable. A package is missing for one of two reasons, and the
    header of the `study.py` that ran says which: it is not declared there (so no run will ever
    have it until the extra is in `requires:`), or it is declared and the command was simply not
    run through uv."""
    import importlib.util
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "miniaudio" else real(name, *a))
    report = deps.doctor(["audio"])
    assert report["ok"] is False and report["extras"]["audio"]["missing"][0]["package"] == "miniaudio"
    # the kit's own study.py declares core + pdf, not audio: adding the extra is the only fix
    assert report["extras"]["audio"]["declared"] is False
    assert "does not declare these packages" in report["fix"] and "miniaudio" in report["fix"]
    assert "core/study.py" in report["fix"] and "requires:" in report["fix"]
    assert "Fix with one command" in deps.format_doctor(report)
    assert "setup" not in report["fix"], "there is no setup command any more: uv resolves per run"

    # a package the header does declare, missing: the command was not run through uv
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "yaml" else real(name, *a))
    report = deps.doctor([])
    assert report["fix"] == "run it through uv: " + deps.run_command("<command>")
    assert report["fix"].startswith("run it through uv: uv run --script ") and "core/study.py" in report["fix"]

    monkeypatch.undo()
    report = deps.doctor([])
    assert report["extras"]["core"]["ok"] is True and report["declares"] == deps.packages(["pdf"])
    assert report["uv"]["found"] is True and report["uv"]["version"], "uv runs everything: doctor reports it"
    assert report["python"]["pinned"] == "3.12" and report["python"]["requires"] == "==3.12.*"
    assert report["ok"] is True and report["fix"] is None
    shown = deps.format_doctor(report)
    assert "uv " + report["uv"]["version"] in shown and "Python 3.12 pinned" in shown
    assert "shared" not in shown and "venv" not in shown
    with pytest.raises(StudyError):
        deps.doctor(["nodejs"])


def test_doctor_without_uv_says_to_install_it(monkeypatch):
    """uv is the one prerequisite: with none, nothing else matters and the report says so."""
    monkeypatch.setattr(deps, "find_uv", lambda: None)
    report = deps.doctor([])
    assert report["ok"] is False and report["uv"] == {"found": False, "path": None, "version": None,
                                                      "install": deps.UV_DOCS}
    assert report["fix"] == f"install uv, the only prerequisite: {deps.UV_DOCS}"
    assert "NOT FOUND" in deps.format_doctor(report)


def test_only_pip_packages_no_other_runtime():
    for extra, items in deps.EXTRAS.items():
        for import_name, pip_name, why in items:
            assert import_name and pip_name and why
    assert set(deps.OPTIONAL_BINARIES) == {"pdftoppm", "ffmpeg"}      # optional fallbacks only


def test_cli_inventory_and_subs(run, tmp_path):
    out_file = tmp_path / "inv.json"
    _, out = run("inventory", "scan", EXAMPLE / "material", "--no-probe", "--out", out_file)
    assert as_json(out)["keys_detected"] and out_file.exists()
    draft = tmp_path / "draft.yaml"
    run("units", "draft", "--inventory", out_file, "--out", draft)
    assert "Sets" in draft.read_text(encoding="utf-8")
    _, out = run("subs", "clean", EXAMPLE / "material" / "02_functions" / "02_lecture.srt")
    assert "exactly one output" in out
