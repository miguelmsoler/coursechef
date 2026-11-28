"""The unit index (sources/units.yaml): what the course contains, unit by unit.

The index is data, written by scripts. A regeneration never loses verified
facts: page numbers checked against the page image, audio boundaries, the
level-ceiling inventory and anything marked `hand_edited: true` survive a merge.
Schema reference: core/schemas/units.md.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .config import Course
from .io import StudyError, atomic_write, dump_yaml, load_yaml, today

RESOURCE_ROLES = ["text", "exercises", "key", "audio", "video", "subtitles", "transcript", "notes", "other"]
TEXT_LAYERS = ["none", "ocr-suspected", "native", "unknown"]
HEADER = ("# Unit index. Written by `study.py units ...`; do not edit by hand.\n"
          "# To change a value use `study.py units set`; verified data survives regeneration.\n")


def load_index(course: Course) -> dict:
    if not course.units_index.exists():
        return {"meta": {}, "units": []}
    data = load_yaml(course.units_index) or {}
    data.setdefault("meta", {})
    data.setdefault("units", [])
    return data


def save_index(course: Course, index: dict) -> None:
    problems = validate_index(index)
    if problems:
        raise StudyError("unit index not written:\n  - " + "\n  - ".join(problems), 3)
    index["meta"]["updated"] = str(today())
    atomic_write(course.units_index, HEADER + dump_yaml(index))


def unit_ids(index: dict) -> list[str]:
    return [str(u["id"]) for u in sorted(index.get("units", []), key=lambda u: u.get("order", 0))]


def get_unit(index: dict, unit_id: str) -> dict:
    for u in index.get("units", []):
        if str(u.get("id")) == str(unit_id):
            return u
    raise StudyError(f"unit {unit_id!r} is not in the index", 2)


def next_unit(index: dict, unit_id: str) -> str | None:
    ids = unit_ids(index)
    i = ids.index(str(unit_id))
    return ids[i + 1] if i + 1 < len(ids) else None


def validate_index(index: dict) -> list[str]:
    problems = []
    if not isinstance(index, dict) or not isinstance(index.get("units"), list):
        return ["the index needs a top-level 'units' list"]
    seen, orders = set(), set()
    for i, u in enumerate(index["units"]):
        where = f"units[{i}]"
        if not isinstance(u, dict) or u.get("id") in (None, ""):
            problems.append(f"{where}: id is required")
            continue
        uid = str(u["id"])
        where = f"unit {uid}"
        if uid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(uid)
        if not u.get("title"):
            problems.append(f"{where}: title is required (the learner always sees units by number and title)")
        if not isinstance(u.get("order"), int) or u["order"] in orders:
            problems.append(f"{where}: order must be a unique integer")
        orders.add(u.get("order"))
        seg_seen = set()
        for seg in u.get("segments") or []:
            if not isinstance(seg, dict) or seg.get("id") in (None, ""):
                problems.append(f"{where}: every segment needs an id")
            elif str(seg["id"]) in seg_seen:
                problems.append(f"{where}: duplicate segment {seg['id']}")
            else:
                seg_seen.add(str(seg["id"]))
        for r in u.get("resources") or []:
            if not isinstance(r, dict) or r.get("role") not in RESOURCE_ROLES:
                problems.append(f"{where}: resource role must be one of {RESOURCE_ROLES}")
            elif r.get("pages") is not None and not (
                    isinstance(r["pages"], list) and len(r["pages"]) == 2
                    and all(isinstance(p, int) and p > 0 for p in r["pages"]) and r["pages"][0] <= r["pages"][1]):
                problems.append(f"{where}: resource pages must be [first, last] PDF page numbers")
        days = u.get("est_days")
        if days is not None and not (isinstance(days, dict) and isinstance(days.get("min"), int)
                                     and isinstance(days.get("max"), int) and days["min"] <= days["max"]):
            problems.append(f"{where}: est_days must be {{min, max}} integers")
    for key, anchors in (index.get("meta", {}).get("page_maps") or {}).items():
        if not isinstance(anchors, list) or not all(
                isinstance(a, dict) and isinstance(a.get("printed"), int) and isinstance(a.get("pdf"), int)
                for a in anchors):
            problems.append(f"meta.page_maps.{key}: must be a list of {{printed, pdf}} integer anchors")
    return problems


# --------------------------------------------------------------------------- merge

def _empty(v) -> bool:
    return v is None or v == [] or v == {} or v == ""


def _merge_value(old, new):
    """Prefer the proposal, but never replace known data with nothing and never
    replace a verified mapping with an unverified one."""
    if _empty(new):
        return copy.deepcopy(old)
    if isinstance(old, dict) and isinstance(new, dict):
        if old.get("verified") is True and new.get("verified") is not True:
            return copy.deepcopy(old)
        out = {}
        for key in list(new) + [k for k in old if k not in new]:
            out[key] = _merge_value(old.get(key), new.get(key)) if key in old else copy.deepcopy(new[key])
        return out
    if isinstance(old, list) and isinstance(new, list) and old and all(
            isinstance(x, dict) and "id" in x for x in old + new):
        by_id = {str(x["id"]): x for x in old}
        merged = [_merge_value(by_id.pop(str(x["id"]), None), x) if str(x["id"]) in by_id else copy.deepcopy(x)
                  for x in new]
        return merged + [copy.deepcopy(x) for x in by_id.values()]
    return copy.deepcopy(new)


STICKY = ("extracted", "ceiling", "notes")  # facts learned while studying: the existing value wins


def merge_index(existing: dict, proposal: dict, prune: bool = False) -> tuple[dict, list[str]]:
    """Merge a regenerated/proposed index into the existing one. Returns (index, report)."""
    report: list[str] = []
    old_units = {str(u["id"]): u for u in existing.get("units", [])}
    out_units = []
    for new in proposal.get("units", []):
        uid = str(new["id"])
        old = old_units.pop(uid, None)
        if old is None:
            out_units.append(copy.deepcopy(new))
            report.append(f"unit {uid}: added")
        elif old.get("hand_edited") is True:
            out_units.append(copy.deepcopy(old))
            report.append(f"unit {uid}: kept as is (hand_edited)")
        else:
            merged = _merge_value(old, new)
            for key in STICKY:
                if not _empty(old.get(key)):
                    merged[key] = copy.deepcopy(old[key])
            out_units.append(merged)
            if merged != old:
                report.append(f"unit {uid}: updated")
    for uid, old in old_units.items():
        if prune and old.get("hand_edited") is not True:
            report.append(f"unit {uid}: removed (not in the proposal)")
        else:
            out_units.append(copy.deepcopy(old))
            report.append(f"unit {uid}: not in the proposal, kept")
    meta = _merge_value(existing.get("meta") or {}, proposal.get("meta") or {})
    maps_old = (existing.get("meta") or {}).get("page_maps") or {}
    maps_new = (proposal.get("meta") or {}).get("page_maps") or {}
    if maps_old or maps_new:
        meta["page_maps"] = {}
        for key in sorted(set(maps_old) | set(maps_new)):
            anchors = {a["printed"]: a for a in maps_new.get(key, [])}
            for a in maps_old.get(key, []):  # a verified anchor always wins
                if a.get("verified") or a["printed"] not in anchors:
                    anchors[a["printed"]] = a
            meta["page_maps"][key] = [anchors[k] for k in sorted(anchors)]
    out_units.sort(key=lambda u: u.get("order", 0))
    return {"meta": meta, "units": out_units}, report


# --------------------------------------------------------------------------- page maps

def resolve_page(index: dict, material: str, printed: int) -> dict:
    """Printed page -> PDF page through verified anchors.

    The printed/PDF offset is not constant in scanned books, so the result is
    'exact' only on an anchor or between two anchors with the same offset.
    Otherwise it is an 'estimate' that must be checked against the page image
    and then saved as a new anchor. Never silently interpolates.
    """
    anchors = sorted((index.get("meta", {}).get("page_maps") or {}).get(material) or [],
                     key=lambda a: a["printed"])
    if not anchors:
        return {"status": "unknown", "pdf": None, "reason": f"no anchors for {material!r}"}
    before = [a for a in anchors if a["printed"] <= printed]
    after = [a for a in anchors if a["printed"] >= printed]
    if before and before[-1]["printed"] == printed:
        return {"status": "exact", "pdf": before[-1]["pdf"]}
    if before and after:
        off_a, off_b = before[-1]["pdf"] - before[-1]["printed"], after[0]["pdf"] - after[0]["printed"]
        if off_a == off_b:
            return {"status": "exact", "pdf": printed + off_a}
        return {"status": "estimate", "pdf": printed + off_a,
                "reason": f"offset changes between printed {before[-1]['printed']} and {after[0]['printed']}"}
    ref = before[-1] if before else after[0]
    return {"status": "estimate", "pdf": printed + ref["pdf"] - ref["printed"],
            "reason": "outside the verified anchors"}


def add_anchor(index: dict, material: str, printed: int, pdf: int) -> None:
    maps = index.setdefault("meta", {}).setdefault("page_maps", {})
    anchors = {a["printed"]: a for a in maps.get(material, [])}
    anchors[printed] = {"printed": printed, "pdf": pdf, "verified": True}
    maps[material] = [anchors[k] for k in sorted(anchors)]


# --------------------------------------------------------------------------- set by path

def set_value(index: dict, unit_id: str, path: str, value, segment: str | None = None) -> None:
    """Set a field of a unit (dotted path), or of one of its segments when `segment` is given.
    Segment ids may contain dots ("1.1"), so they are never part of the path."""
    node = get_unit(index, unit_id)
    if segment is not None:
        found = [s for s in node.get("segments") or [] if str(s.get("id")) == str(segment)]
        if not found:
            raise StudyError(f"unit {unit_id} has no segment {segment!r}", 2)
        node = found[0]
    parts = path.split(".")
    if parts == ["id"]:
        raise StudyError("an id cannot be changed")
    for key in parts[:-1]:
        node = node.setdefault(key, {})
        if not isinstance(node, dict):
            raise StudyError(f"{path}: {key} is not a mapping", 2)
    node[parts[-1]] = value


# --------------------------------------------------------------------------- draft from inventory

NUM_RE = re.compile(r"(?<![a-z])(?:lec(?:ture)?|ch(?:apter|ap)?|cap(?:itulo)?|unit|unidad|week|semana|"
                    r"lesson|leccion|ps(?:et)?|hw|homework|assignment|problem[-_ ]?set|quiz|recitation|rec|"
                    r"session|ses|module|mod|l|u)[-_ ]?0*(\d{1,3})(?!\d)", re.I)
LEADING_NUM = re.compile(r"^0*(\d{1,3})[-_. ]")


def guess_number(name: str) -> int | None:
    m = NUM_RE.search(name) or LEADING_NUM.match(name)
    return int(m.group(1)) if m else None


def _pretty(name: str) -> str:
    name = re.sub(r"^\d+[-_. ]+", "", name)
    name = re.sub(r"[-_]+", " ", name).strip()
    return name[:1].upper() + name[1:] if name else name


def draft_from_inventory(inv: dict) -> dict:
    """A first, unverified index from the material's shape. The generator skill
    refines it (titles from the table of contents, page ranges, keys)."""
    files = inv.get("files", [])
    units: dict[str, dict] = {}
    notes: list[str] = []

    def unit_for(number: int, title: str | None) -> dict:
        uid = f"{number:02d}"
        u = units.setdefault(uid, {"id": uid, "title": title or f"Unit {number}", "order": number,
                                   "hand_edited": False, "extracted": False, "est_days": None,
                                   "ceiling": [], "segments": [], "resources": []})
        if title and u["title"].startswith("Unit "):
            u["title"] = title
        return u

    def add_resource(u: dict, f: dict, segment: str | None = None):
        r = {"role": f.get("role", "other"), "path": f["path"], "verified": False}
        if segment:
            r["segment"] = segment
        u["resources"].append(r)

    top_dirs = sorted({f["path"].split("/")[0] for f in files if "/" in f["path"]})
    numbered_dirs = [d for d in top_dirs if guess_number(d) is not None]
    outline = [(pdf, pdf["outline"]) for pdf in files if pdf.get("outline")]
    if len(numbered_dirs) >= 2:
        for f in files:
            parts = f["path"].split("/")
            if parts[0] not in numbered_dirs:
                continue
            u = unit_for(guess_number(parts[0]), _pretty(parts[0]))
            segment = None
            if len(parts) > 2:
                segment = f"{guess_number(parts[1]) or len(u['segments']) + 1:02d}"
                if not any(s["id"] == segment for s in u["segments"]):
                    u["segments"].append({"id": segment, "title": _pretty(parts[1])})
            add_resource(u, f, segment)
        notes.append("units drafted from numbered top-level folders")
    elif sum(1 for f in files if f.get("number") is not None) >= 2:
        for f in files:
            if f.get("number") is None:
                continue
            add_resource(unit_for(f["number"], None), f)
        notes.append("units drafted from numbers in file names (titles must be filled in)")
    elif outline:
        pdf, entries = max(outline, key=lambda x: len(x[1]))
        top = [e for e in entries if e.get("level", 0) == 0] or entries
        for n, entry in enumerate(top, 1):
            u = unit_for(n, entry["title"])
            last = top[n]["page"] - 1 if n < len(top) and top[n].get("page") else None
            pages = [entry["page"], max(last, entry["page"])] if entry.get("page") and last else None
            u["resources"].append({"role": "text", "path": pdf["path"], "pages": pages, "verified": False})
        notes.append(f"units drafted from the PDF outline of {pdf['path']}; page ranges are unverified")
    else:
        notes.append("no structure detected: build the index from the table of contents by hand "
                     "(read it as page images if the PDF is a scan)")
    for u in units.values():
        u["segments"].sort(key=lambda s: s["id"])
    return {"meta": {"generator": "study.py units draft", "material_type": inv.get("material_type"),
                     "notes": notes, "page_maps": {}},
            "units": sorted(units.values(), key=lambda u: u["order"])}


def load_proposal(path: str | Path) -> dict:
    data = load_yaml(path)
    problems = validate_index(data if isinstance(data, dict) else {})
    if problems:
        raise StudyError(f"{path} is not a valid index:\n  - " + "\n  - ".join(problems), 3)
    data.setdefault("meta", {})
    return data
