"""PDF access without system binaries: probe, render pages to images, extract text.

Backends, all pip-installable (extra `pdf`): pypdf (pure Python: structure,
outline, text) and pypdfium2 (wheels: renders any page, scanned or not).
`pdftoppm` is used only as a last resort if it happens to be installed.

Two rules from experience with scanned books:
- An OCR text layer is good for LOCATING a page, never for QUOTING. Anything
  quoted to the learner is checked against the page image first.
- Printed page numbers and PDF page numbers differ by an offset that is not
  constant. Page numbers here are always PDF page numbers (1-based).
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from . import deps
from .io import StudyError

MAX_WIDTH = 1500


def _pypdf():
    try:
        import pypdf  # type: ignore
        return pypdf
    except ImportError:
        return None


def _pdfium():
    try:
        import pypdfium2  # type: ignore
        return pypdfium2
    except ImportError:
        return None


def _no_pdf(what: str) -> StudyError:
    """The packages are decided by the header of the `study.py` that is running, so there is
    nothing to install: either the command was not run through uv, or this course never declared
    the `pdf` extra and its header does not carry those packages."""
    return StudyError(f"{what}: {deps.extra_fix('pdf')}", 1)


def _need(*mods):
    if not any(mods):
        raise _no_pdf("no PDF support")


def _sample(total: int, n: int) -> list[int]:
    if total <= n:
        return list(range(total))
    return sorted({round(i * (total - 1) / (n - 1)) for i in range(n)})


def _has_page_image(page) -> bool:
    try:
        xobjects = page["/Resources"].get("/XObject")
        if xobjects is None:
            return False
        for obj in xobjects.get_object().values():
            obj = obj.get_object()
            if obj.get("/Subtype") == "/Image" and int(obj.get("/Width", 0)) >= 800:
                return True
    except Exception:
        return False
    return False


def _outline(reader) -> list[dict]:
    out: list[dict] = []

    def walk(items, level):
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            try:
                page = reader.get_destination_page_number(item) + 1
            except Exception:
                page = None
            title = str(getattr(item, "title", "") or "").strip()
            if title:
                out.append({"title": title, "page": page, "level": level})

    try:
        walk(reader.outline, 0)
    except Exception:
        return []
    return out


def probe(path: str | Path, sample: int = 12) -> dict:
    """Page count, outline and what kind of text layer the PDF has.

    text_layer: 'none' (scan without text: read pages as images),
                'ocr-suspected' (text over full-page images: locate only, never quote),
                'native' (real text), 'unknown' (could not tell).
    """
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    pypdf = _pypdf()
    _need(pypdf, _pdfium())
    info = {"path": str(path), "pages": None, "text_layer": "unknown", "outline": [],
            "sampled_pages": [], "text_pages_in_sample": 0, "quotable": False}
    if pypdf is None:
        info["pages"] = len(_pdfium().PdfDocument(str(path)))
        return info
    try:
        reader = pypdf.PdfReader(str(path))
        total = len(reader.pages)
    except Exception as e:
        raise StudyError(f"cannot open {path}: {e}", 3) from e
    info["pages"] = total
    info["outline"] = _outline(reader)
    with_text = with_image = 0
    pages = _sample(total, sample)
    for i in pages:
        page = reader.pages[i]
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        if len(text.strip()) >= 50:
            with_text += 1
        if _has_page_image(page):
            with_image += 1
    info["sampled_pages"] = [i + 1 for i in pages]
    info["text_pages_in_sample"] = with_text
    if pages:
        if with_text / len(pages) < 0.2:
            info["text_layer"] = "none"
        elif with_image / len(pages) >= 0.5:
            info["text_layer"] = "ocr-suspected"
        else:
            info["text_layer"] = "native"
    info["quotable"] = info["text_layer"] == "native"
    return info


def extract_text(path: str | Path, first: int, last: int) -> dict[int, str]:
    """Text layer of pages first..last. For LOCATING content; see module docstring."""
    pypdf, pdfium = _pypdf(), _pdfium()
    _need(pypdf, pdfium)
    out: dict[int, str] = {}
    if pypdf is not None:
        reader = pypdf.PdfReader(str(path))
        for n in range(max(1, first), min(last, len(reader.pages)) + 1):
            try:
                out[n] = reader.pages[n - 1].extract_text() or ""
            except Exception:
                out[n] = ""
        return out
    doc = pdfium.PdfDocument(str(path))
    for n in range(max(1, first), min(last, len(doc)) + 1):
        out[n] = doc[n - 1].get_textpage().get_text_range()
    return out


def render_pages(path: str | Path, first: int, last: int, out_dir: str | Path, dpi: int = 120) -> list[Path]:
    """Render pages first..last as JPEG files named pNNN.jpg. Returns the written paths."""
    path, out_dir = Path(path), Path(out_dir)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    if first < 1 or last < first:
        raise StudyError("pages are 1-based PDF page numbers with first <= last")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    pdfium = _pdfium()
    if pdfium is not None:
        doc = pdfium.PdfDocument(str(path))
        for n in range(first, min(last, len(doc)) + 1):
            image = doc[n - 1].render(scale=dpi / 72).to_pil().convert("RGB")
            if image.width > MAX_WIDTH:
                image.thumbnail((MAX_WIDTH, MAX_WIDTH * 3))
            target = out_dir / f"p{n:03d}.jpg"
            image.save(target, quality=85)
            written.append(target)
        return written
    pypdf = _pypdf()
    if pypdf is not None:  # scans: the page is one embedded image
        reader = pypdf.PdfReader(str(path))
        try:
            for n in range(first, min(last, len(reader.pages)) + 1):
                images = list(reader.pages[n - 1].images)
                if not images:
                    raise ValueError(f"page {n} has no embedded image to extract")
                image = max((im.image for im in images), key=lambda im: im.width * im.height).convert("RGB")
                if image.width > MAX_WIDTH:
                    image.thumbnail((MAX_WIDTH, MAX_WIDTH * 3))
                target = out_dir / f"p{n:03d}.jpg"
                image.save(target, quality=85)
                written.append(target)
            return written
        except Exception:
            written.clear()
    tool = shutil.which("pdftoppm")
    if tool:
        prefix = out_dir / "p"
        subprocess.run([tool, "-jpeg", "-r", str(dpi), "-f", str(first), "-l", str(last), str(path), str(prefix)],
                       check=True, capture_output=True)
        return sorted(out_dir.glob("p-*.jpg")) + sorted(out_dir.glob("p*.jpg"))
    raise _no_pdf("no way to render PDF pages")
