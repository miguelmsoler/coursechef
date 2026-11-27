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

from .deps import setup_command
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


def _need(*mods):
    if not any(mods):
        raise StudyError(f"PDF support is not installed. Run: {setup_command(['pdf'])}", 1)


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
    raise StudyError(f"no way to render PDF pages. Run: {setup_command(['pdf'])}", 1)


# --------------------------------------------------------------------------- pages in the browser

def pages_page(pdf_name: str, images: list[Path], first: int, m=None) -> str:
    """A local HTML page showing rendered page images, one under the other, with their PDF page
    numbers. Names and catalog text are escaped; images are referenced as `file:` URIs."""
    import html
    if m is None:
        from .locale import Messages
        m = Messages()
    last = first + len(images) - 1
    title = html.escape(m.msg("pdf.page_title", file=pdf_name, first=first, last=last))
    figures = "\n".join(
        f'  <figure><img src="{html.escape(Path(img).resolve().as_uri(), quote=True)}" '
        f'alt="{html.escape(m.msg("pdf.page", page=first + i), quote=True)}">'
        f'<figcaption>{html.escape(m.msg("pdf.page", page=first + i))}</figcaption></figure>'
        for i, img in enumerate(images))
    return (f'<!doctype html>\n<html lang="{html.escape(str(getattr(m, "language", "en")))}">\n<head>\n'
            f'<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{title}</title>\n<style>\n  body {{ font-family: system-ui, sans-serif; margin: 1rem auto; '
            f'max-width: 60rem; padding: 0 1rem; background: #fff; color: #111; }}\n'
            f'  img {{ max-width: 100%; border: 1px solid #999; }}\n'
            f'  @media (prefers-color-scheme: dark) {{ body {{ background: #111; color: #eee; }} }}\n'
            f'</style>\n</head>\n<body>\n  <h1>{title}</h1>\n{figures}\n</body>\n</html>\n')


def open_pages(path: str | Path, first: int, last: int, folder: Path, m=None) -> dict:
    """Show PDF pages to the learner without a PDF viewer: rendered to images and opened as a
    local page in the browser; without the pdf extra, the PDF itself at that page in the browser
    (`file:///x.pdf#page=N`); as a last resort, the system's PDF viewer."""
    import webbrowser
    from .io import atomic_write
    path = Path(path)
    if not path.exists():
        raise StudyError(f"{path} does not exist", 2)
    if first < 1 or last < first:
        raise StudyError("pages are 1-based PDF page numbers with first <= last")
    try:
        images = render_pages(path, first, last, folder, dpi=110)
    except StudyError:
        images = []
    if images:
        target = Path(folder) / f"{path.stem[:40]}-p{first}-{last}.html"
        atomic_write(target, pages_page(path.name, images, first, m))
        if webbrowser.open(target.resolve().as_uri()):
            return {"backend": "browser-images", "page": str(target), "images": [str(i) for i in images]}
    if webbrowser.open(path.resolve().as_uri() + f"#page={first}"):
        return {"backend": "browser-pdf", "page": path.resolve().as_uri() + f"#page={first}"}
    from .audio import open_with_os
    open_with_os(path)
    return {"backend": "os-default"}
