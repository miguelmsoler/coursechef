"""Inventory of a material folder: what is there, what each file probably is.

Deterministic first pass for the course generator. It never opens media and
never modifies the material. Guesses (role, number, material type) are marked
as guesses; the generator skill confirms them against the real content.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .io import StudyError
from .units import guess_number

KINDS = {
    "pdf": {".pdf"}, "ebook": {".epub", ".djvu", ".mobi"},
    "audio": {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".opus", ".aac", ".wma"},
    "video": {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"},
    "subtitle": {".srt", ".vtt"},
    "text": {".md", ".txt", ".html", ".htm", ".tex", ".rst", ".docx", ".doc", ".rtf"},
    "slides": {".pptx", ".ppt", ".key"},
    "notebook": {".ipynb"},
    "code": {".py", ".c", ".cpp", ".h", ".java", ".js", ".ts", ".m", ".r", ".jl", ".rs", ".go", ".sql", ".hs"},
    "data": {".csv", ".json", ".yaml", ".yml", ".xml", ".xlsx", ".xls"},
    "image": {".png", ".jpg", ".jpeg", ".gif", ".svg", ".tif", ".tiff"},
    "archive": {".zip", ".tar", ".gz", ".7z", ".rar"},
}
SKIP_DIRS = {"__pycache__", "node_modules"}   # plus every hidden (dot) folder: tool and sync metadata
PROPOSAL_DIR = "_proposal"                      # where the generator drafts a course before approval
PROPOSAL_FILES = ("course.yaml", "units.yaml", "guide.md", "locale.yaml")
KEY_RE = re.compile(r"(?<![a-z])(sol(?:ution|ucion|ucao|ucoes|utions|uciones|vta|n|s)?|answers?|answer[-_ ]?key|"
                    r"keys?|claves?|respuestas?|gabarito|corrig[eé]s?|l[oö]sung(?:en)?|teacher|instructor|solved)"
                    r"(?![a-z])", re.I)
EXERCISE_RE = re.compile(r"(?<![a-z])(ps(?:et)?\d*|hw\d*|homework|assignment|problem[-_ ]?set|problems?|exercises?|"
                         r"ejercicios?|exerc[ií]cios?|quiz(?:zes)?|exam|midterm|final|worksheet|lab\d*|pensa|"
                         r"exercitia|practice|tarea)(?![a-z])", re.I)
TEXT_RE = re.compile(r"(?<![a-z])(lec(?:ture)?\d*|notes?|chapter|ch\d+|reading|slides?|textbook|book|"
                     r"apuntes|capitulo|lecture[-_ ]?notes)(?![a-z])", re.I)


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    for kind, exts in KINDS.items():
        if ext in exts:
            return kind
    return "other"


def role_of(rel: str, kind: str) -> str:
    """Probable role. A solutions file is detected first: keys must be kept apart
    from the exercises so they are never shown before the learner answers."""
    name = rel.lower()
    if kind == "audio":
        return "audio"
    if kind == "video":
        return "video"
    if kind == "subtitle":
        return "subtitles"
    if KEY_RE.search(name):
        return "key"
    if EXERCISE_RE.search(name):
        return "exercises"
    if kind in ("pdf", "ebook", "text", "slides") or TEXT_RE.search(name):
        return "text"
    if kind in ("notebook", "code"):
        return "exercises" if EXERCISE_RE.search(name) else "other"
    return "other"


def guess_material_type(files: list[dict]) -> tuple[str, list[str]]:
    kinds = Counter(f["kind"] for f in files)
    reasons = []
    depth2_numbered = sum(1 for f in files if f["path"].count("/") >= 2
                          and all(re.match(r"^\d+[-_ ]", p) for p in f["path"].split("/")[:2]))
    if kinds["video"] and kinds["subtitle"] and depth2_numbered >= max(2, len(files) // 3):
        reasons.append("videos with subtitles inside numbered week/lesson folders")
        return "mooc-download", reasons
    names = " ".join(f["path"].lower() for f in files)
    if re.search(r"(lec|lecture)[-_ ]?\d", names) and re.search(r"(ps|pset|hw|assignment|problem[-_ ]?set)[-_ ]?\d", names):
        reasons.append("numbered lecture notes plus numbered problem sets")
        return "open-courseware", reasons
    if kinds["video"] and kinds["video"] >= kinds["pdf"]:
        reasons.append("mostly videos")
        return "video-course", reasons
    if kinds["pdf"] + kinds["ebook"] and kinds["audio"] >= 3:
        reasons.append("books plus many audio files")
        return "book-with-audio", reasons
    if kinds["pdf"] + kinds["ebook"]:
        reasons.append("documents dominate")
        return "book", reasons
    reasons.append("no dominant shape")
    return "mixed", reasons


def is_course_folder(folder: Path) -> bool:
    """A generated course, or a destination that so far holds only the generator's proposal.

    The learner may choose to keep a course inside its own material folder; such a folder is
    output of the kit, never material, so every scan leaves it out."""
    if (folder / "course.yaml").is_file() and ((folder / "tools" / "study.py").is_file()
                                               or (folder / "progress").is_dir()):
        return True
    proposal = folder / PROPOSAL_DIR
    return proposal.is_dir() and any((proposal / name).is_file() for name in PROPOSAL_FILES)


def course_folders(root: str | Path) -> list[str]:
    """Relative paths (POSIX) of the course folders nested inside a material folder."""
    root = Path(root)
    found: list[str] = []

    def walk(folder: Path) -> None:
        try:
            children = sorted(p for p in folder.iterdir() if p.is_dir())
        except OSError:
            return
        for child in children:
            if child.name in SKIP_DIRS or child.name.startswith("."):
                continue
            if is_course_folder(child):
                found.append(child.relative_to(root).as_posix())
            else:
                walk(child)

    if root.is_dir():
        walk(root)
    return found


def material_files(root: str | Path, exclude: list[str] | None = None):
    """Every file of the material: hidden folders, caches and nested course folders left out
    (plus the relative paths in `exclude`)."""
    root = Path(root)
    skipped = [*course_folders(root), *(Path(e).as_posix().strip("/") for e in exclude or [])]
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        posix = rel.as_posix()
        if any(posix == s or posix.startswith(s + "/") for s in skipped):
            continue
        yield path


def scan(root: str | Path, probe_pdfs: bool = True, max_probe: int = 25, exclude: list[str] | None = None) -> dict:
    root = Path(root)
    if not root.is_dir():
        raise StudyError(f"{root} is not a folder", 2)
    files: list[dict] = []
    for path in material_files(root, exclude):
        rel = path.relative_to(root).as_posix()
        kind = kind_of(path)
        try:
            size = path.stat().st_size
        except OSError:
            size = None
        files.append({"path": rel, "kind": kind, "role": role_of(rel, kind), "size": size,
                      "number": guess_number(path.stem)})
    warnings: list[str] = []
    if probe_pdfs:
        from . import pdf as pdf_mod
        pdfs = [f for f in files if f["kind"] == "pdf"]
        for f in pdfs[:max_probe]:
            try:
                info = pdf_mod.probe(root / f["path"])
                f.update(pages=info["pages"], text_layer=info["text_layer"], quotable=info["quotable"])
                if info["outline"]:
                    f["outline"] = info["outline"]
            except StudyError as e:
                f["text_layer"] = "unknown"
                warnings.append(f"{f['path']}: {e}")
        if len(pdfs) > max_probe:
            warnings.append(f"only the first {max_probe} of {len(pdfs)} PDFs were probed")
    material_type, reasons = guess_material_type(files)
    keys = [f["path"] for f in files if f["role"] == "key"]
    scans = [f["path"] for f in files if f.get("text_layer") in ("none", "ocr-suspected")]
    if scans:
        warnings.append(f"{len(scans)} PDF(s) are scans or OCR: read pages as images; their text layer is for "
                        f"locating only, never for quoting")
    if not keys:
        warnings.append("no answer keys detected by name: check whether solutions are inside the books")
    nested = course_folders(root)
    return {
        "root": str(root), "skipped_course_folders": nested, "material_type": material_type, "material_type_reasons": reasons,
        "counts": dict(Counter(f["kind"] for f in files)), "files": files,
        "keys_detected": keys, "scanned_or_ocr": scans, "warnings": warnings,
        "suggested_modules": suggest_modules(files, material_type),
    }


def suggest_modules(files: list[dict], material_type: str) -> list[str]:
    """Which optional modules the shape of the material hints at (the generator confirms)."""
    kinds = Counter(f["kind"] for f in files)
    out = []
    if kinds["video"] or kinds["subtitle"]:
        out.append("video")
    if kinds["notebook"] or kinds["code"] or material_type == "open-courseware":
        out.append("stem")
    if material_type == "book-with-audio":
        out.append("languages")
    return out
