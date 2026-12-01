"""Learner-facing strings: the closed key registry, catalogs, validation and the runtime lookup.

The learner chooses the language they learn in (any language, as a BCP-47 tag). Everything a
script says to the learner comes from data, never from code and never improvised by the model:

- `KEYS` (below) is the closed set of message keys with their required `{placeholders}`.
- `<locales>/en.yaml` is the English reference catalog, the only one the kit ships. Every other
  learning language gets a complete translation of it, written by the generator for that course
  and validated here. `<locales>` is the folder next to this package (`core/locales` in the
  kit, `tools/locales` in a generated course). The seed mechanism below is generic: any
  catalog placed in `<locales>` would be used, but the kit keeps only English.
- Every course carries one `locale.yaml`, the only runtime source: messages, the labels of its
  own criteria and protocol steps, its unit/segment terms, a glossary of method terms and the
  phrases that start each skill. A course without one (generated before this existed) keeps
  working: messages fall back to English and labels to `course.yaml`.

Model-facing text (errors, validator messages, JSON field names) stays English on purpose.
Schema: docs/multilingual.md and core/schemas/locale.md.
"""
from __future__ import annotations

import copy
import datetime as dt
import re
import string
from pathlib import Path

from .io import StudyError, load_yaml

LOCALES = Path(__file__).resolve().parents[1] / "locales"
LOCALE_HEADER = ("# Learner-language strings of this course: messages, labels, glossary, trigger phrases.\n"
                 "# Written by `study.py scaffold new|set-language` and `study.py locale merge`;\n"
                 "# validated by `study.py locale validate` and `study.py check`. See docs/multilingual.md.\n")

# --------------------------------------------------------------------------- closed key registry

KEYS: dict[str, tuple[str, ...]] = {
    "meta.language_name": (),
    "num.decimal": (),
    **{f"weekday.{i}": () for i in range(7)},
    # plan of the day (planner.propose)
    "plan.review_cards": ("n", "ids"),
    "plan.cards_overflow": ("n", "cap"),
    "plan.cards_deferred": ("n", "ids"),
    "plan.revisit": ("unit_term", "unit", "kind"),
    "review_kind.retrieval": (),
    "plan.special_lesson": (),
    "plan.step": ("unit_term", "unit", "unit_title", "label"),
    "plan.step_segment": ("unit_term", "unit", "unit_title", "segment_term", "segment", "label"),
    "plan.step_segment_titled": ("unit_term", "unit", "unit_title", "segment_term", "segment",
                                 "segment_title", "label"),
    "plan.step_close": ("unit_term", "unit", "unit_title", "label"),
    "plan.all_done": ("unit_term",),
    "plan.not_extracted": ("unit_term", "unit"),
    "plan.course_done": (),
    "plan.fill_rule": ("min", "max"),
    "plan.criterion_retry": ("unit_term", "unit", "label"),
    "plan.special_scheduled": ("date", "reasons"),
    "next.assumption": (),
    # the closing line offering the next session today (planner.advance_offer)
    "advance.offer": ("steps", "minutes"),
    # unit close (planner.close_unit)
    "unit.not_closed": ("reasons",),
    "unit.steps_left": ("n",),
    "unit.failing": ("criteria",),
    "unit.no_data": ("criteria",),
    "unit.steps_unfinished": (),
    "unit.list_not_extracted": (),
    "unit.retry_on": ("criteria", "date"),
    # criteria and scores (stats)
    "criterion.no_data": (),
    "criterion.ratio": ("score", "threshold"),
    "criterion.rubric": ("units", "min_units", "severe", "max_severe"),
    "criterion.any": (),
    "criterion.rating": ("value", "scale_max", "min"),
    "score.value": ("correct", "total", "pct"),
    "score.no_data": ("correct", "total"),
    "focus.tag": ("tag", "n", "window", "units_term"),
    "focus.criterion": ("label", "n", "units_term"),
    "focus.leech": ("card", "n"),
    "focus.periodic": ("n", "units_term"),
    "report.title": ("unit_term", "unit"),
    "report.informative": (),
    "report.tags": ("tags",),
    "report.day_title": ("date",),
    "report.day_total": ("score",),
    "verdict.pass": (),
    "verdict.fail": (),
    "verdict.no_data": (),
    "result.advance": (),
    "result.cap": (),
    # generated views (stats.view_*)
    "view.journal.title": (),
    "view.journal.note": ("kind", "text"),
    "view.journal.unit_close": ("unit_term", "unit", "result", "criteria"),
    "view.journal.criterion": ("label", "verdict"),
    "view.journal.special": ("foci",),
    "view.journal.session": ("minutes", "n"),
    "note_kind.session_open": (),
    "note_kind.session_close": (),
    "note_kind.step": (),
    "note_kind.info": (),
    "note_kind.decision": (),
    "note_kind.replan": (),
    "note_kind.interruption": (),
    "view.cards.title": (),
    "view.cards.new": (),
    "view.cards.retired": (),
    "view.cards.leech": (),
    "view.errors.title": (),
    "view.errors.not_counted": (),
    "severity.severe": (),
    "severity.minor": (),
    "severity.notation": (),
    "view.questions.title": (),
    "question_status.open": (),
    "question_status.resolved": (),
    **{f"col.{c}": () for c in ("id", "prompt", "answer", "origin", "tags", "history", "next", "date",
                                "unit", "tag", "expected", "written", "severity", "question",
                                "hint_level", "status")},
    # how-to lines of the maintenance-session prompt (read by the learner)
    "fixprompt.title": ("session",),
    "fixprompt.intro": (),
    "fixprompt.how": (),
    "fixprompt.step_open": (),
    "fixprompt.step_rename": ("session",),
    "fixprompt.step_paste": ("phrase",),
    "fixprompt.files": ("folder",),
    "fixprompt.col_file": (),
    "fixprompt.col_what": (),
    "fixprompt.inbox": (),
    "fixprompt.history_source": (),
    "fixprompt.history_view": (),
    "fixprompt.others": (),
    # media for the learner (audio.py, pdf.py): the console player's line, the browser pages
    "audio.help": (),
    "audio.status": ("speed",),
    "audio.paused": (),
    "audio.looping": (),
    "audio.page_title": ("file",),
    "audio.segment": ("start", "end"),
    "audio.press_play": (),
    "audio.segment_end": (),
    "audio.time": ("at", "total"),
    "audio.position": (),
    "audio.volume": (),
    "audio.keys": (),
    "audio.button.play_pause": (),
    "audio.button.replay": (),
    "audio.button.back": (),
    "audio.button.forward": (),
    "audio.button.slower": (),
    "audio.button.faster": (),
    "audio.button.loop": (),
    "pdf.page_title": ("file", "first", "last"),
    "pdf.page": ("page",),
    "audio.item": ("n", "total"),
    "audio.list_end": (),
    "audio.error": (),
    "audio.button.previous": (),
    "audio.button.next": (),
}

GLOSSARY_KEYS = ["card", "review", "criterion", "error_tag", "special_lesson", "session_plan", "step",
                 "level_ceiling", "floor_score", "leech", "incident", "maintenance_session"]
TRIGGER_ROLES = ["session", "grader", "tutor", "progress", "special-lesson", "prepare", "fix"]
TERM_ROLES = ["unit", "segment"]
TRIGGER_MIN, TRIGGER_MAX = 2, 60

# Languages whose usual script is not Latin, for the "every trigger phrase is ASCII" warning.
# A script subtag in the tag (sr-Latn, sr-Cyrl, ...) always wins over this table.
NON_LATIN = {
    "am": "Ethi", "ar": "Arab", "be": "Cyrl", "bg": "Cyrl", "bn": "Beng", "bo": "Tibt", "el": "Grek",
    "fa": "Arab", "grc": "Grek", "gu": "Gujr", "he": "Hebr", "hi": "Deva", "hy": "Armn", "ja": "Jpan",
    "ka": "Geor", "kk": "Cyrl", "km": "Khmr", "kn": "Knda", "ko": "Kore", "ky": "Cyrl", "lo": "Laoo",
    "mk": "Cyrl", "ml": "Mlym", "mn": "Cyrl", "mr": "Deva", "my": "Mymr", "ne": "Deva", "pa": "Guru",
    "ps": "Arab", "ru": "Cyrl", "sa": "Deva", "si": "Sinh", "sr": "Cyrl", "ta": "Taml", "te": "Telu",
    "tg": "Cyrl", "th": "Thai", "ti": "Ethi", "uk": "Cyrl", "ur": "Arab", "yi": "Hebr", "zh": "Hans",
}

# --------------------------------------------------------------------------- BCP-47

_TAG_RE = re.compile(
    r"^(?P<language>[A-Za-z]{2,3})"
    r"(?:-(?P<script>[A-Za-z]{4}))?"
    r"(?:-(?P<region>[A-Za-z]{2}|[0-9]{3}))?"
    r"(?P<variants>(?:-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3}))*)$")


def parse_bcp47(tag) -> dict:
    """Shape check of a BCP-47 tag: language[-script][-region][-variant...].

    Only the shape is checked (the standard library has no registry); what the tag means is
    confirmed with the learner in words. The primary subtag is restricted to 2-3 letters so that
    a language *name* ("spanish") is rejected instead of being read as a registered subtag.
    """
    text = tag if isinstance(tag, str) else ""
    m = _TAG_RE.match(text)
    if not m:
        raise StudyError(f"{tag!r} is not a BCP-47 language tag (expected for example 'es-AR', 'pt-BR', "
                         f"'ja', 'sr-Cyrl-RS'; separator '-', no spaces)", 1)
    variants = [v.lower() for v in m.group("variants").split("-") if v]
    return {"language": m.group("language").lower(),
            "script": m.group("script").title() if m.group("script") else None,
            "region": m.group("region").upper() if m.group("region") else None,
            "variants": variants}


def normalize_tag(tag) -> str:
    p = parse_bcp47(tag)
    return "-".join(x for x in (p["language"], p["script"], p["region"], *p["variants"]) if x)


def is_valid_tag(tag) -> bool:
    try:
        parse_bcp47(tag)
        return True
    except StudyError:
        return False


def primary(tag: str) -> str:
    return parse_bcp47(tag)["language"]


def is_non_latin(tag: str) -> bool:
    p = parse_bcp47(tag)
    if p["script"]:
        return p["script"] != "Latn"
    return p["language"] in NON_LATIN


# --------------------------------------------------------------------------- catalogs

_CACHE: dict[str, dict] = {}


def load_catalog(path: Path | str) -> dict:
    path = Path(path)
    key = str(path.resolve())
    if key not in _CACHE:
        data = load_yaml(path)
        if not isinstance(data, dict):
            raise StudyError(f"{path} must be a mapping", 3)
        _CACHE[key] = data
    return copy.deepcopy(_CACHE[key])


def english_reference() -> dict:
    """The English reference catalog, or an empty one if the locales folder is missing."""
    path = LOCALES / "en.yaml"
    return load_catalog(path) if path.exists() else {"language": "en", "messages": {}}


def shipped_catalogs() -> dict[str, Path]:
    return {p.stem: p for p in sorted(LOCALES.glob("*.yaml"))} if LOCALES.is_dir() else {}


def seed_catalog(tag: str) -> tuple[dict | None, str | None]:
    """The shipped catalog for a tag: exact tag first, then its primary language subtag."""
    available = shipped_catalogs()
    norm = normalize_tag(tag)
    for name in (norm, primary(norm)):
        if name in available:
            return load_catalog(available[name]), name
    return None, None


def placeholders(text: str) -> set[str]:
    try:
        return {name.split(".")[0].split("[")[0] for _, name, _, _ in string.Formatter().parse(text)
                if name is not None}
    except ValueError:
        return {"<unbalanced braces>"}


# --------------------------------------------------------------------------- validation

def course_label_ids(cfg: dict) -> tuple[list[str], list[str]]:
    """The criterion ids and the protocol `phase.id` keys a course's locale must label."""
    method = cfg.get("method") or {}
    criteria = [str(c.get("id")) for c in method.get("criteria") or [] if isinstance(c, dict)]
    protocol = [f"{phase}.{s.get('id')}" for phase in ("daily", "study", "close")
                for s in (method.get("protocol") or {}).get(phase) or [] if isinstance(s, dict)]
    return criteria, protocol


def _nonempty(v) -> bool:
    return isinstance(v, str) and bool(v.strip())


def validate_catalog(data, *, kind: str = "course", language: str | None = None,
                     config: dict | None = None) -> tuple[list[str], list[str]]:
    """Problems and warnings of a catalog (`kind="seed"`, shipped with the kit) or of a course
    locale (`kind="course"`). With `config`, a course locale must also label every criterion,
    every protocol step and both terms of that course, and its language must equal
    `learner.language`."""
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return ["the locale must be a mapping"], []
    tag = data.get("language")
    if not is_valid_tag(tag):
        problems.append(f"language: {tag!r} is not a BCP-47 tag")
        tag = None
    else:
        tag = normalize_tag(tag)
    if language and tag and normalize_tag(language) != tag:
        problems.append(f"language: {tag} does not match the expected {normalize_tag(language)}")
    if config is not None and tag:
        learner = (config.get("learner") or {}).get("language")
        if is_valid_tag(learner) and normalize_tag(learner) != tag:
            problems.append(f"language: {tag} must equal learner.language ({learner})")

    messages = data.get("messages")
    if not isinstance(messages, dict):
        problems.append("messages: missing (a mapping of every message key)")
        messages = {}
    for key in KEYS:
        if key not in messages:
            problems.append(f"messages.{key}: missing")
        elif not _nonempty(messages[key]):
            problems.append(f"messages.{key}: empty")
        else:
            got, want = placeholders(messages[key]), set(KEYS[key])
            if got != want:
                problems.append(f"messages.{key}: placeholders {sorted(got)} must be exactly {sorted(want)}")
    for key in messages:
        if key not in KEYS:
            problems.append(f"messages.{key}: unknown key")

    glossary = data.get("glossary")
    if not isinstance(glossary, dict):
        problems.append("glossary: missing (term and gloss of every method term)")
        glossary = {}
    for key in GLOSSARY_KEYS:
        entry = glossary.get(key)
        if not isinstance(entry, dict) or not _nonempty(entry.get("term")) or not _nonempty(entry.get("gloss")):
            problems.append(f"glossary.{key}: needs a non-empty term and gloss")
    for key in glossary:
        if key not in GLOSSARY_KEYS:
            problems.append(f"glossary.{key}: unknown method term")

    triggers = data.get("triggers")
    if not isinstance(triggers, dict):
        problems.append("triggers: missing (phrases per skill role)")
        triggers = {}
    every_phrase: list[str] = []
    for role in TRIGGER_ROLES:
        phrases = triggers.get(role)
        if not isinstance(phrases, list) or not phrases:
            problems.append(f"triggers.{role}: needs at least one phrase")
            continue
        for p in phrases:
            if not isinstance(p, str) or not (TRIGGER_MIN <= len(p.strip()) <= TRIGGER_MAX):
                problems.append(f"triggers.{role}: {p!r} must be text of {TRIGGER_MIN}-{TRIGGER_MAX} characters")
            else:
                every_phrase.append(p)
    if tag and every_phrase and is_non_latin(tag) and all(p.isascii() for p in every_phrase):
        warnings.append(f"triggers: every phrase is ASCII, but {tag} is usually written in a non-Latin "
                        f"script; write the phrases as a learner would type them")

    if kind == "seed":
        tr = data.get("translations")
        if tr is not None:
            if not isinstance(tr, dict):
                problems.append("translations: must be a mapping")
                tr = {}
            for word, forms in (tr.get("terms") or {}).items():
                if not isinstance(forms, dict) or not all(_nonempty(forms.get(k)) for k in ("singular", "plural")):
                    problems.append(f"translations.terms.{word}: needs singular and plural")
            for english, text in (tr.get("labels") or {}).items():
                if not _nonempty(text):
                    problems.append(f"translations.labels[{english!r}]: empty")
        return problems, warnings

    labels = data.get("labels")
    if not isinstance(labels, dict):
        problems.append("labels: missing (terms, criteria, protocol)")
        labels = {}
    terms = labels.get("terms") or {}
    for role in TERM_ROLES:
        forms = terms.get(role)
        if not isinstance(forms, dict) or not all(_nonempty(forms.get(k)) for k in ("singular", "plural")):
            problems.append(f"labels.terms.{role}: needs singular and plural")
    for section in ("criteria", "protocol"):
        for key, text in (labels.get(section) or {}).items():
            if not _nonempty(text):
                problems.append(f"labels.{section}.{key}: empty")
    if config is not None:
        criteria, protocol = course_label_ids(config)
        for cid in criteria:
            if cid not in (labels.get("criteria") or {}):
                problems.append(f"labels.criteria.{cid}: missing (the learner reads every criterion by name)")
        for pid in protocol:
            if pid not in (labels.get("protocol") or {}):
                problems.append(f"labels.protocol.{pid}: missing (the learner reads every step of the plan)")
    return problems, warnings


# --------------------------------------------------------------------------- building a course locale

def _deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def build_course_locale(cfg: dict, override: dict | None = None) -> tuple[dict, list[str], list[str], str | None]:
    """The complete `locale.yaml` of a course: the catalog for `learner.language` if there is one
    (the kit ships only English) + `override` (a `--locale` file: the complete translation for any
    other language; for English it may be partial, e.g. only customised labels).

    Labels: a course's criterion, step and term are translated from the seed only when its English
    text in course.yaml is the kit's own reference text; a label the course customised is
    course-specific and must come from `override` (for an English course it is used as is).
    Returns (locale, problems, warnings, seed name).
    """
    learner = (cfg.get("learner") or {}).get("language")
    if override is not None and not isinstance(override, dict):
        return {}, ["the --locale file must be a mapping"], [], None
    if not is_valid_tag(learner):
        return {}, [f"learner.language {learner!r} is not a BCP-47 tag"], [], None
    tag = normalize_tag(learner)
    seed, seed_name = seed_catalog(tag)
    english = primary(tag) == "en"
    out: dict = {"language": tag, "messages": {}, "labels": {"terms": {}, "criteria": {}, "protocol": {}},
                 "glossary": {}, "triggers": {}}
    if seed:
        for section in ("messages", "glossary", "triggers"):
            out[section] = copy.deepcopy(seed.get(section) or {})
        tr = seed.get("translations") or {}
        words, texts = tr.get("terms") or {}, tr.get("labels") or {}
        course = cfg.get("course") or {}
        for role in TERM_ROLES:
            forms = course.get(f"{role}_term") or {}
            if english:
                out["labels"]["terms"][role] = dict(forms)
            elif forms.get("singular") in words:
                out["labels"]["terms"][role] = dict(words[forms["singular"]])
        method = cfg.get("method") or {}
        for c in method.get("criteria") or []:
            if english:
                out["labels"]["criteria"][str(c["id"])] = c.get("label")
            elif c.get("label") in texts:
                out["labels"]["criteria"][str(c["id"])] = texts[c["label"]]
        for phase in ("daily", "study", "close"):
            for s in (method.get("protocol") or {}).get(phase) or []:
                if english:
                    out["labels"]["protocol"][f"{phase}.{s['id']}"] = s.get("label")
                elif s.get("label") in texts:
                    out["labels"]["protocol"][f"{phase}.{s['id']}"] = texts[s["label"]]
    problems: list[str] = []
    if override:
        given = override.get("language")
        if given is not None and (not is_valid_tag(given) or normalize_tag(given) != tag):
            problems.append(f"--locale file: language {given!r} must equal learner.language ({tag})")
        out = _deep_merge(out, {k: v for k, v in override.items() if k != "language"})
        out["language"] = tag
    if not seed and not override:
        problems.append(f"no catalog for {tag}: translate core/locales/en.yaml completely into a locale file "
                        f"and pass it with --locale (the kit ships only English; see docs/multilingual.md)")
        return out, problems, [], None
    found, warnings = validate_catalog(out, kind="course", config=cfg)
    for p in found:
        if p.startswith(("labels.criteria.", "labels.protocol.", "labels.terms.")) and p.endswith(
                ("missing (the learner reads every criterion by name)",
                 "missing (the learner reads every step of the plan)", "needs singular and plural")) and seed:
            p += "; its English text is course-specific, so give its translation in the --locale file"
        problems.append(p)
    return out, problems, warnings, seed_name


# --------------------------------------------------------------------------- runtime

class _Safe(dict):
    def __missing__(self, key):
        return "{" + key + "}"


class Messages:
    """Learner-facing strings of one course. Never crashes mid-session: a missing key falls back
    to the English reference (and `check` reports it); a missing label falls back to course.yaml."""

    def __init__(self, data: dict | None = None, config: dict | None = None):
        self.data = data or {}
        self.config = config or {}
        self.reference = english_reference()
        self.messages = self.data.get("messages") or {}
        self.labels = self.data.get("labels") or {}
        self.language = self.data.get("language") or (self.config.get("learner") or {}).get("language") or "en"
        self.legacy = not self.data

    @classmethod
    def for_course(cls, course) -> "Messages":
        path = course.locale_path
        data = load_yaml(path) if path.exists() else None
        return cls(data if isinstance(data, dict) else None, course.config)

    @property
    def missing(self) -> list[str]:
        return [k for k in KEYS if not _nonempty(self.messages.get(k))] if not self.legacy else []

    def msg(self, key: str, **kw) -> str:
        template = self.messages.get(key)
        if not _nonempty(template):
            template = (self.reference.get("messages") or {}).get(key) or key
        try:
            return template.format_map(_Safe(kw))
        except (ValueError, IndexError):
            return template

    def number(self, value: float, digits: int = 1) -> str:
        return f"{value:.{digits}f}".replace(".", self.msg("num.decimal"))

    def term(self, role: str, plural: bool = False) -> str:
        form = "plural" if plural else "singular"
        found = ((self.labels.get("terms") or {}).get(role) or {}).get(form)
        if _nonempty(found):
            return found
        return ((self.config.get("course") or {}).get(f"{role}_term") or {}).get(form) or role

    def criterion_label(self, crit: dict) -> str:
        found = (self.labels.get("criteria") or {}).get(str(crit.get("id")))
        return found if _nonempty(found) else (crit.get("label") or str(crit.get("id")))

    def criterion_label_by_id(self, cid: str) -> str:
        for c in (self.config.get("method") or {}).get("criteria") or []:
            if str(c.get("id")) == str(cid):
                return self.criterion_label(c)
        found = (self.labels.get("criteria") or {}).get(str(cid))
        return found if _nonempty(found) else str(cid)

    def step_label(self, phase: str, step: dict) -> str:
        found = (self.labels.get("protocol") or {}).get(f"{phase}.{step.get('id')}")
        return found if _nonempty(found) else (step.get("label") or str(step.get("id")))

    def weekday(self, date: dt.date) -> str:
        return self.msg(f"weekday.{date.weekday()}")

    def glossary(self) -> dict:
        found = self.data.get("glossary") if not self.legacy else None
        return found or self.reference.get("glossary") or {}

    def triggers(self, extra: dict | None = None) -> dict[str, list[str]]:
        """Learner-language phrases, then the course's own (legacy `course.yaml: triggers`), then
        the English ones: bilingual triggering helps the assistant route either way."""
        own = (self.data.get("triggers") or {}) if not self.legacy else {}
        english = self.reference.get("triggers") or {}
        roles = list(dict.fromkeys([*TRIGGER_ROLES, *own, *(extra or {}), *english]))
        return {role: list(dict.fromkeys([*own.get(role, []), *(extra or {}).get(role, []),
                                          *english.get(role, [])]))
                for role in roles}

    def samples(self) -> list[str]:
        """A few rendered strings to show the learner before approving a new locale."""
        unit, seg = self.term("unit"), self.term("segment")
        return [
            self.msg("plan.step_segment", unit_term=unit, unit="1", unit_title="…", segment_term=seg,
                     segment="1.1", label=self.step_label("study", {"id": "input"})),
            self.msg("plan.review_cards", n=3, ids="C001, C002, C003"),
            self.msg("criterion.ratio", score=self.msg("score.value", correct=7, total=8, pct=self.number(87.5)),
                     threshold=90),
            f"{self.weekday(dt.date(2026, 3, 2))} · {self.msg('view.journal.title')}",
        ]
