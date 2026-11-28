"""Course configuration (course.yaml): defaults, validation and the course file map.

Everything that differs between courses or learners lives in course.yaml, never
in code or in skill prompts. The schema is documented in core/schemas/course.md.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from .io import StudyError, load_yaml
from .locale import is_valid_tag

SCHEMA_VERSION = 1
ID_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
CRITERION_KINDS = {"ratio", "rubric", "rating"}
SCORE_EXCLUSION_REASONS = [
    "no_key",            # the material gives no key for the item
    "induced",           # the prompt or a hint induced the error: the tutor's fault
    "key_seen",          # the learner had already seen the key
    "ambiguous",         # more than one defensible reading and no warning
    "above_ceiling",     # needs something not taught yet
    "open",              # open question: the key is only a model answer
    "tutor_help",        # a doubt resolved mid-exercise revealed the answer
    "step_up",           # deliberately one step above the ceiling, model in view
    "media_defect",      # the audio or image given was defective (cut, garbled, wrong word): retried
]
FLOOR_REASONS = {"induced", "key_seen", "ambiguous", "tutor_help"}

DEFAULTS = {
    "schema_version": SCHEMA_VERSION,
    "course": {
        "id": None,
        "title": None,
        "material_root": None,
        "material_language": None,   # BCP-47 tag of the material, or null when mixed or unknown
        "unit_term": {"singular": "unit", "plural": "units"},
        "segment_term": {"singular": "section", "plural": "sections"},
    },
    "learner": {
        "name": "the learner",
        "language": "en",
        "background": "",
        "constraints": "",
    },
    "modules": [],
    "module_config": {},
    "adapter": "claude",
    "method": {
        "session_minutes": {"min": 35, "max": 45},
        "unit_day_cap_factor": 2,
        "revisit_after_close_days": [2, 7],
        "protocol": {
            "daily": [],
            "study": [
                {"id": "input", "label": "read or listen to the section before any explanation",
                 "minutes": 20, "mode": "self"},
                {"id": "exercises", "label": "exercises, one at a time, corrected on the spot",
                 "minutes": 15, "mode": "chat"},
            ],
            "close": [
                {"id": "explain", "label": "explanation of what the unit introduced, after having met it in use",
                 "minutes": 15, "mode": "chat"},
                {"id": "produce", "label": "produce something from memory with the unit's content",
                 "minutes": 15, "mode": "chat"},
            ],
        },
        "srs": {
            "intervals_days": [1, 3, 7, 21],
            "review_cap_per_day": 10,
            "new_cap_per_day": 10,
            "retire_after_passes_at_last": 2,
            "leech_lapses": 2,
        },
        "sources": ["exercise", "entry_test", "production", "self_check",
                    "special_pre", "special_core", "special_post"],
        "criteria": [
            {"id": "exercises", "label": "closed exercises", "kind": "ratio",
             "sources": ["exercise"], "threshold": 0.9, "blocking": True},
        ],
        "error_tags": [],
        "strict_tags": True,
        "special_lesson": {
            "tag_threshold": 3,
            "window_units": 4,
            "criterion_fail_streak": 2,
            "periodic_units": 2,
            "min_days_between": 7,
        },
    },
    "maintenance": {
        "dir": "maintenance",
        "history_file": "history.md",
        "others_file": "others.md",
        "session_name": None,
    },
    "triggers": {},
    # media.pdf_viewer: an argument list with {file} and {page} for a PDF viewer the learner
    # prefers (null: the browser); `media pdf` uses it.
    "media": {"pdf_viewer": None},
}


def _merge(base, extra):
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def validate_config(cfg: dict) -> list[str]:
    errors: list[str] = []
    course = cfg.get("course") or {}
    if not course.get("id") or not ID_RE.match(str(course.get("id"))):
        errors.append("course.id must be a lowercase slug such as 'linear-algebra' (letters, digits, hyphens)")
    if not course.get("title"):
        errors.append("course.title is required")
    language = (cfg.get("learner") or {}).get("language")
    if not language:
        errors.append("learner.language is required (for example 'es-AR' or 'en')")
    elif not is_valid_tag(language):
        errors.append(f"learner.language {language!r} must be a BCP-47 tag such as 'es-AR', 'pt-BR', 'ja'")
    material_language = course.get("material_language")
    if material_language is not None and not is_valid_tag(material_language):
        errors.append(f"course.material_language {material_language!r} must be a BCP-47 tag or null")
    module_config = cfg.get("module_config")
    if module_config is not None and not isinstance(module_config, dict):
        errors.append("module_config must be a mapping (module name -> settings)")
    else:
        langs = (module_config or {}).get("languages") or {}
        for key in ("target_language", "first_language"):
            if langs.get(key) is not None and not is_valid_tag(langs[key]):
                errors.append(f"module_config.languages.{key} {langs[key]!r} must be a BCP-47 tag or null")
    if cfg.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    method = cfg.get("method") or {}
    srs = method.get("srs") or {}
    iv = srs.get("intervals_days")
    if not (isinstance(iv, list) and iv and all(isinstance(x, int) and x > 0 for x in iv) and iv == sorted(iv)):
        errors.append("method.srs.intervals_days must be an increasing list of positive integers")
    for key in ("review_cap_per_day", "new_cap_per_day", "retire_after_passes_at_last", "leech_lapses"):
        if not (isinstance(srs.get(key), int) and srs[key] > 0):
            errors.append(f"method.srs.{key} must be a positive integer")
    sources = method.get("sources")
    if not (isinstance(sources, list) and sources and all(isinstance(s, str) for s in sources)):
        errors.append("method.sources must be a non-empty list of strings")
        sources = []
    seen = set()
    for i, crit in enumerate(method.get("criteria") or []):
        where = f"method.criteria[{i}]"
        if not isinstance(crit, dict):
            errors.append(f"{where} must be a mapping")
            continue
        cid = crit.get("id")
        if not cid or cid in seen:
            errors.append(f"{where}.id is missing or duplicated")
        seen.add(cid)
        if not crit.get("label"):
            errors.append(f"{where}.label is required: criteria are always shown to the learner by name")
        if crit.get("kind") not in CRITERION_KINDS:
            errors.append(f"{where}.kind must be one of {sorted(CRITERION_KINDS)}")
        for s in crit.get("sources") or []:
            if s not in sources:
                errors.append(f"{where}.sources: {s!r} is not listed in method.sources")
        if not crit.get("sources"):
            errors.append(f"{where}.sources is required")
        if crit.get("kind") == "ratio" and not (isinstance(crit.get("threshold"), (int, float)) and 0 < crit["threshold"] <= 1):
            errors.append(f"{where}.threshold must be a number in (0, 1]")
        if crit.get("kind") == "rubric" and not any(k in crit for k in ("min_units", "max_severe")):
            errors.append(f"{where} (rubric) needs min_units and/or max_severe")
        if crit.get("kind") == "rating" and not isinstance(crit.get("min"), (int, float)):
            errors.append(f"{where} (rating) needs a numeric min")
    protocol = method.get("protocol") or {}
    for phase in ("daily", "study", "close"):
        ids = set()
        for i, step in enumerate(protocol.get(phase) or []):
            where = f"method.protocol.{phase}[{i}]"
            if not isinstance(step, dict) or not step.get("id") or step.get("id") in ids:
                errors.append(f"{where}.id is missing or duplicated")
                continue
            ids.add(step["id"])
            if not step.get("label"):
                errors.append(f"{where}.label is required (it is what the learner reads in the plan)")
            if not (isinstance(step.get("minutes"), (int, float)) and step["minutes"] > 0):
                errors.append(f"{where}.minutes must be a positive number")
            if step.get("mode", "chat") not in ("self", "chat"):
                errors.append(f"{where}.mode must be 'self' (done away from the chat) or 'chat'")
    if not (protocol.get("study") or protocol.get("close")):
        errors.append("method.protocol needs at least one study or close step")
    sm = method.get("session_minutes") or {}
    if not (isinstance(sm.get("min"), (int, float)) and isinstance(sm.get("max"), (int, float))
            and 0 < sm["min"] <= sm["max"]):
        errors.append("method.session_minutes needs 0 < min <= max")
    tags = method.get("error_tags")
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        errors.append("method.error_tags must be a list of strings")
    viewer = (cfg.get("media") or {}).get("pdf_viewer") if isinstance(cfg.get("media"), dict) else "bad"
    if viewer is not None and not (isinstance(viewer, list) and viewer and all(isinstance(x, str) for x in viewer)):
        errors.append("media.pdf_viewer must be null or a list of arguments with {file} and {page}, "
                      "e.g. [\"viewer\", \"-page\", \"{page}\", \"{file}\"]")
    if not isinstance(cfg.get("modules"), list):
        errors.append("modules must be a list")
    return errors


def normalize_config(raw: dict | None) -> dict:
    cfg = _merge(DEFAULTS, raw or {})
    if not cfg["maintenance"].get("session_name") and cfg["course"].get("id"):
        cfg["maintenance"]["session_name"] = f"{cfg['course']['id']}-fix"
    return cfg


class Course:
    """A course folder: where each file lives and its loaded configuration."""

    def __init__(self, root: Path | str, config: dict | None = None):
        self.root = Path(root).resolve()
        self._config = config

    # -- file map (relative locations are part of the core contract; see core/schemas/README.md)
    @property
    def config_path(self): return self.root / "course.yaml"
    @property
    def guide(self): return self.root / "guide.md"
    @property
    def sources(self): return self.root / "sources"
    @property
    def units_index(self): return self.sources / "units.yaml"
    @property
    def keys(self): return self.root / "keys"
    @property
    def progress(self): return self.root / "progress"
    @property
    def state(self): return self.progress / "state.yaml"
    @property
    def journal(self): return self.progress / "journal.md"
    @property
    def events(self): return self.progress / "events.jsonl"
    @property
    def tools(self): return self.root / "tools"
    @property
    def locale_path(self): return self.root / "locale.yaml"

    @property
    def maintenance(self) -> Path:
        return self.root / self.config["maintenance"]["dir"]

    @property
    def incidents(self) -> Path:
        return self.maintenance / "inbox.jsonl"

    @property
    def config(self) -> dict:
        if self._config is None:
            if not self.config_path.exists():
                raise StudyError(f"{self.config_path} not found: this is not a course folder", 2)
            self._config = normalize_config(load_yaml(self.config_path))
        return self._config

    def checked_config(self) -> dict:
        errors = validate_config(self.config)
        if errors:
            raise StudyError("course.yaml is invalid:\n  - " + "\n  - ".join(errors), 3)
        return self.config

    @property
    def method(self) -> dict:
        return self.config["method"]

    def material_root(self) -> Path | None:
        value = self.config["course"].get("material_root")
        if not value:
            return None
        p = Path(value)
        return p if p.is_absolute() else (self.root / p).resolve()


def find_course(explicit: str | None = None, start: Path | None = None) -> Course:
    """Locate the course: --course, else the nearest ancestor holding course.yaml,
    else the folder that contains this copy of the tools."""
    if explicit:
        return Course(explicit)
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "course.yaml").exists():
            return Course(folder)
    tools_parent = Path(__file__).resolve().parents[2]
    if (tools_parent / "course.yaml").exists():
        return Course(tools_parent)
    raise StudyError("no course.yaml found here or above; pass --course DIR", 2)
