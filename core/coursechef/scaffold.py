"""Course generation: from an approved config + guide + index to a ready course folder.

The core part (data files, tools, progress) is adapter-neutral. Everything
specific to an assistant (instruction file, skills, prompts) is rendered by
`adapters/<name>/adapter.py`, so a new assistant needs a new adapter, not a
new core. Runs from the kit only: a generated course carries the tools but not
the templates.
"""
from __future__ import annotations

import copy
import importlib.util
import re
import shutil
from pathlib import Path

from . import deps
from . import events as events_mod
from . import inventory as inventory_mod
from . import locale as locale_mod
from . import maintenance, stats
from . import state as state_mod
from . import units as units_mod
from .config import DEFAULTS, Course, normalize_config, validate_config
from .io import StudyError, atomic_write, dump_yaml, load_yaml, read_structured, read_text, today
from .locale import Messages

KIT = Path(__file__).resolve().parents[2]
PLACEHOLDER = re.compile(r"\{\{(>?)\s*([\w.\-]+)\s*\}\}")
CONFIG_HEADER = ("# Course configuration: everything specific to this course and this learner.\n"
                 "# Schema: see progress/README.md and the kit's core/schemas/course.md.\n"
                 "# Method changes (criteria, tags, protocol, caps) are approved by the learner and applied\n"
                 "# by the maintenance session, never by a study session.\n"
                 "# Labels here are the English reference; what the learner reads is in locale.yaml.\n")
LOCALE_HEADER = locale_mod.LOCALE_HEADER


def kit_root() -> Path:
    if not (KIT / "adapters").is_dir() or not (KIT / "core" / "templates").is_dir():
        raise StudyError("this command needs the kit (its templates and adapters); "
                         "run it from the kit's core/study.py, not from a course's tools/", 2)
    return KIT


def kit_version() -> str:
    path = kit_root() / "core" / "VERSION"
    return read_text(path).strip() if path.exists() else "0.0.0"


# --------------------------------------------------------------------------- modules and adapters

def load_module(name: str) -> dict:
    folder = kit_root() / "modules" / name
    meta_path = folder / "module.yaml"
    if not meta_path.exists():
        known = sorted(p.name for p in (kit_root() / "modules").iterdir() if (p / "module.yaml").exists())
        raise StudyError(f"unknown module {name!r}; available: {known}", 2)
    meta = load_yaml(meta_path) or {}
    meta["name"], meta["dir"] = name, folder
    for extra in meta.get("extras") or []:
        if extra not in deps.EXTRAS:
            raise StudyError(f"module {name}: unknown extra {extra!r}")
    return meta


def load_adapter(name: str):
    path = kit_root() / "adapters" / name / "adapter.py"
    if not path.exists():
        raise StudyError(f"adapter {name!r} is not implemented (no {path})", 2)
    spec = importlib.util.spec_from_file_location(f"coursechef_adapter_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def _union(base, extra):
    """Deep merge where lists are united (scalars by value, mappings by their id)."""
    if isinstance(base, dict) and isinstance(extra, dict):
        out = copy.deepcopy(base)
        for key, value in extra.items():
            out[key] = _union(out[key], value) if key in out else copy.deepcopy(value)
        return out
    if isinstance(base, list) and isinstance(extra, list):
        out = copy.deepcopy(base)
        ids = {x.get("id") for x in out if isinstance(x, dict)}
        for item in extra:
            if isinstance(item, dict) and "id" in item:
                if item["id"] not in ids:
                    out.append(copy.deepcopy(item))
            elif item not in out:
                out.append(copy.deepcopy(item))
        return out
    return copy.deepcopy(extra)


def draft_config(course_id: str, title: str, language: str, modules: list[str], material: str,
                 adapter: str = "claude", learner_name: str | None = None,
                 material_language: str | None = None, target_language: str | None = None) -> dict:
    """A complete course.yaml: core defaults + each module's defaults + the adapter's.

    Language tags are validated and normalised here (BCP-47 shape); an invalid tag is an error.
    """
    language = locale_mod.normalize_tag(language)
    material_language = locale_mod.normalize_tag(material_language) if material_language else None
    target_language = locale_mod.normalize_tag(target_language) if target_language else None
    cfg = copy.deepcopy(DEFAULTS)
    requires: list[str] = []
    for name in modules:
        meta = load_module(name)
        module_cfg = copy.deepcopy(meta.get("config") or {})
        protocol = (module_cfg.get("method") or {}).pop("protocol", None)
        cfg = _union(cfg, module_cfg)
        if protocol:  # a module's protocol replaces the default one, it is not appended to it
            cfg["method"]["protocol"] = _union({"daily": [], "study": [], "close": []}, protocol)
        requires += [e for e in meta.get("extras") or [] if e not in requires]
    cfg = _union(cfg, getattr(load_adapter(adapter), "CONFIG_DEFAULTS", {}))
    material_path = Path(material)
    if material_path.is_dir() and "pdf" not in requires and any(
            f.suffix.lower() == ".pdf" for f in inventory_mod.material_files(material_path)):
        requires.insert(0, "pdf")
    cfg["course"].update(id=course_id, title=title, material_root=str(material),
                         material_language=material_language)
    cfg["learner"]["language"] = language
    if "languages" in modules:
        langs = cfg.setdefault("module_config", {}).setdefault("languages", {})
        langs["target_language"] = target_language or langs.get("target_language")
    if learner_name:
        cfg["learner"]["name"] = learner_name
    cfg["modules"], cfg["adapter"], cfg["requires"] = list(modules), adapter, requires
    cfg["maintenance"]["session_name"] = f"{course_id}-fix"
    return cfg


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def location_problems(dest: Path, material: str | None, kit: Path) -> list[str]:
    """Where a course may be generated. The course may live inside its material folder if the
    learner chooses so (every scan leaves a course folder out), but never in the kit, never in
    the material folder itself, and the kit must not sit inside the material."""
    dest, kit = dest.resolve(), kit.resolve()
    problems = []
    if _inside(dest, kit):
        problems.append(f"the course folder {dest} is inside the kit {kit}: choose a folder outside it")
    if material:
        mat = Path(material).expanduser()
        mat = (mat if mat.is_absolute() else dest / mat).resolve()   # relative to the course, as Course reads it
        if dest == mat:
            problems.append(f"the course folder is the material folder itself ({mat}): choose another folder "
                            f"(a subfolder of the material is fine)")
        elif _inside(mat, dest):
            problems.append(f"the material {mat} is inside the course folder {dest}: choose another folder")
        if _inside(kit, mat):
            problems.append(f"the kit {kit} is inside the material folder {mat}: keep the kit somewhere else")
    return problems


def resolve_locale(cfg: dict, locale_path: str | None) -> tuple[dict, list[str], list[str], str | None]:
    """The course's complete locale (the English catalog for an English course, else the --locale file), validated."""
    override = read_structured(locale_path) if locale_path else None
    return locale_mod.build_course_locale(cfg, override)


def write_locale(course: Course, data: dict) -> None:
    atomic_write(course.locale_path, LOCALE_HEADER + dump_yaml(data))


def course_kit(cfg: dict) -> Path:
    """The kit a course records (`kit_root` in course.yaml) when that folder still holds a kit,
    else the kit running this command."""
    stored = cfg.get("kit_root")
    if stored and is_kit(Path(stored)):
        return Path(stored)
    return kit_root()


def is_kit(folder: Path) -> bool:
    return (folder / "core" / "study.py").is_file() and (folder / "adapters").is_dir()


def set_kit(dest: str | Path, kit: str | Path) -> dict:
    """Record where the kit is now (it moved, or another copy is used): `kit_root` in course.yaml,
    then the skills and instructions that name it are re-rendered. Touches nothing else."""
    dest = Path(dest).resolve()
    course = Course(dest)
    if not course.config_path.exists():
        raise StudyError(f"{dest} is not a course", 2)
    course.checked_config()
    folder = Path(kit).expanduser().resolve()
    if not is_kit(folder):
        raise StudyError(f"{folder} is not the kit (no core/study.py and adapters/ there)", 2)
    raw = load_yaml(course.config_path) or {}
    old = raw.get("kit_root")
    raw["kit_root"] = folder.as_posix()
    atomic_write(course.config_path, CONFIG_HEADER + dump_yaml(raw))
    files = render_adapter(dest)["files"]
    return {"dest": str(dest), "from": old, "to": folder.as_posix(), "files": ["course.yaml (kit_root)", *files]}


def kit_report(cfg: dict, course_root: Path) -> dict:
    """For `doctor` inside a course: is the recorded kit there? Only maintenance needs it."""
    stored = cfg.get("kit_root")
    found = bool(stored) and is_kit(Path(stored))
    fix = (f'uv run --script "<the kit>/core/study.py" scaffold set-kit '
           f'--dest "{course_root.as_posix()}" --kit "<the kit>"')
    return {"path": stored, "found": found, "fix": None if found else fix}


# --------------------------------------------------------------------------- templates

def _language_line(tag: str | None) -> str:
    return tag or "not recorded"


def build_context(cfg: dict, modules: list[dict], m: Messages | None = None) -> dict:
    method, course = cfg["method"], cfg["course"]
    srs = method["srs"]
    m = m if m is not None else Messages(None, cfg)

    def crit_rule(c):
        if c["kind"] == "ratio":
            return f"correct / scored items from {', '.join(c['sources'])} at or above {100 * c['threshold']:.0f} %"
        if c["kind"] == "rubric":
            parts = []
            if "min_units" in c:
                parts.append(f"at least {c['min_units']} units (sentences, steps or lines)")
            if "max_severe" in c:
                parts.append(f"at most {c['max_severe']} severe error(s)")
            return f"{' and '.join(parts)} in the latest production from {', '.join(c['sources'])}"
        return f"latest self-rating from {', '.join(c['sources'])} at or above {c['min']}"

    criteria = "\n".join(
        f"- **{m.criterion_label(c)}** (`{c['id']}`{'' if c.get('blocking', True) else ', informative only'}): "
        f"{crit_rule(c)}."
        for c in method["criteria"]) or "- (none defined)"

    def steps(phase):
        return "\n".join(f"  - `{s['id']}` — {m.step_label(phase, s)} (~{s['minutes']} min, "
                         f"{'done by the learner away from the chat' if s.get('mode') == 'self' else 'in the chat'})"
                         for s in method["protocol"].get(phase) or []) or "  - (none)"

    protocol = (f"- Every session:\n{steps('daily')}\n- For each {course['segment_term']['singular']} of a "
                f"{course['unit_term']['singular']} (phase `study`):\n{steps('study')}\n- Once per "
                f"{course['unit_term']['singular']} (phase `close`):\n{steps('close')}")
    triggers = m.triggers(cfg.get("triggers") or {})
    glossary = m.glossary()
    glossary_table = "\n".join(
        ["| Method term | Say it as | Gloss for the learner |", "| --- | --- | --- |"]
        + [f"| `{key}` | {(glossary.get(key) or {}).get('term', key)} | {(glossary.get(key) or {}).get('gloss', '')} |"
           for key in locale_mod.GLOSSARY_KEYS])
    langs = (cfg.get("module_config") or {}).get("languages") or {}
    fix_phrase = (triggers.get("fix") or ["this is the maintenance session"])[0]
    ctx = {
        "id": course["id"], "title": course["title"], "title_yaml": str(course["title"]).replace("'", "''"),
        "language": cfg["learner"]["language"],
        "learner_name": cfg["learner"]["name"], "learner_background": cfg["learner"].get("background") or "not stated",
        "learner_constraints": cfg["learner"].get("constraints") or "not stated",
        "unit": course["unit_term"]["singular"], "units": course["unit_term"]["plural"],
        "segment": course["segment_term"]["singular"], "segments": course["segment_term"]["plural"],
        "material_root": course.get("material_root") or "(not set)",
        "criteria_list": criteria, "protocol_list": protocol,
        "sources_list": ", ".join(f"`{s}`" for s in method["sources"]),
        "tags_list": ", ".join(f"`{t}`" for t in method["error_tags"]) or "(none yet: propose them to the learner)",
        "session_min": method["session_minutes"]["min"], "session_max": method["session_minutes"]["max"],
        "intervals": "–".join(str(d) for d in srs["intervals_days"]),
        "review_cap": srs["review_cap_per_day"], "new_cap": srs["new_cap_per_day"],
        "retire_passes": srs["retire_after_passes_at_last"], "leech_lapses": srs["leech_lapses"],
        "tag_threshold": method["special_lesson"]["tag_threshold"],
        "window_units": method["special_lesson"]["window_units"],
        "min_days_between": method["special_lesson"]["min_days_between"],
        "day_cap_factor": method["unit_day_cap_factor"],
        "fix_session": cfg["maintenance"]["session_name"], "maintenance_dir": cfg["maintenance"]["dir"],
        "history_file": cfg["maintenance"]["history_file"], "others_file": cfg["maintenance"]["others_file"],
        "modules_list": ", ".join(m["name"] for m in modules) or "none",
        "kit_version": kit_version(), "generated": str(today()),
        "tool": "uv run --script tools/study.py",
        # Rendered, never copied by hand: the places uv can be live in deps.UV_PLACES only.
        "uv_places": ", ".join(f"`{place}`" for place in deps.uv_prose_places()),
        "kit_root": course_kit(cfg).as_posix(),
        "language_name": m.msg("meta.language_name"),
        "material_language": _language_line(course.get("material_language")),
        "target_language": _language_line(langs.get("target_language")),
        "first_language": langs.get("first_language") or cfg["learner"]["language"],
        "unit_learner": m.term("unit"), "units_learner": m.term("unit", plural=True),
        "segment_learner": m.term("segment"), "segments_learner": m.term("segment", plural=True),
        "glossary_table": glossary_table,
    }
    fix_args = {"session": cfg["maintenance"]["session_name"], "phrase": fix_phrase,
                "folder": cfg["maintenance"]["dir"]}
    for key in locale_mod.KEYS:
        if key.startswith("fixprompt."):
            ctx[f"msg.{key}"] = m.msg(key, **fix_args)
    for role, phrases in triggers.items():
        ctx[f"triggers.{role}"] = ", ".join(f"\"{p}\"" for p in phrases)
    return ctx


def render_text(text: str, ctx: dict, modules: list[dict], origin: str = "<template>") -> str:
    """Replace {{name}} with context values and {{>slot}} with the enabled modules' fragments."""
    def repl(match):
        is_slot, name = match.group(1), match.group(2)
        if is_slot:
            parts = []
            for m in modules:
                frag = m["dir"] / "fragments" / f"{name}.md"
                if frag.exists():
                    parts.append(render_text(read_text(frag).strip(), ctx, [], str(frag)))
            return "\n\n".join(parts)
        if name not in ctx:
            raise StudyError(f"{origin}: unknown placeholder {{{{{name}}}}}", 3)
        return str(ctx[name])
    return PLACEHOLDER.sub(repl, text)


# --------------------------------------------------------------------------- generation

LEGACY_PACKAGES = ["study" + "kit"]   # earlier names of the tools package (the kit's former name)


def _copy_tools(dest: Path, cfg: dict) -> list[str]:
    kit = kit_root()
    tools = dest / "tools"
    package = tools / "coursechef"
    for old in (package, *(tools / name for name in LEGACY_PACKAGES)):
        if old.exists():   # a course from before the rename carries the package under its old name
            shutil.rmtree(old)
    shutil.copytree(kit / "core" / "coursechef", package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # The copy declares what this course needs, not what the kit needs: `uv run --script
    # tools/study.py ...` then resolves exactly those packages (deps.script_header).
    atomic_write(tools / "study.py", deps.set_header(read_text(kit / "core" / "study.py"),
                                                     list(cfg.get("requires") or [])))
    locales = tools / "locales"   # the English reference travels with the tools (fallback)
    if locales.exists():
        shutil.rmtree(locales)
    shutil.copytree(kit / "core" / "locales", locales)
    atomic_write(tools / "KIT_VERSION", kit_version() + "\n")
    return ["tools/study.py", "tools/coursechef/", "tools/locales/", "tools/KIT_VERSION"]


def render_adapter(dest: str | Path) -> dict:
    """(Re)render the adapter files of an existing course from the kit's templates."""
    course = Course(dest)
    cfg = course.checked_config()
    modules = [load_module(m) for m in cfg["modules"]]
    ctx = build_context(cfg, modules, Messages.for_course(course))
    adapter = load_adapter(cfg["adapter"])
    files = adapter.render(kit_root(), course, ctx, modules,
                           lambda text, origin="<template>": render_text(text, ctx, modules, origin))
    return {"adapter": cfg["adapter"], "files": files}


def new_course(config_path: str, guide_path: str, index_path: str, dest: str | Path,
               dry_run: bool = False, locale_path: str | None = None) -> dict:
    """Create the course folder. Refuses to touch an existing course.

    The learner-language strings come from the kit's catalog for `learner.language` plus the
    optional `locale_path` file (required when the kit ships no catalog for that language, or
    when the course customised a label). Everything is validated before anything is written.
    With ``dry_run`` it only validates the proposal and writes nothing at all (not even the folder).
    """
    dest = Path(dest).resolve()
    if (dest / "course.yaml").exists():
        raise StudyError(f"{dest} already holds a course; a generated course is never overwritten "
                         f"(use `scaffold upgrade-tools` or `scaffold render` to update parts of it)", 1)
    raw = load_yaml(config_path)
    cfg = normalize_config(raw)
    cfg["kit_root"] = kit_root().as_posix()   # where maintenance finds the templates (`scaffold set-kit`)
    problems = validate_config(cfg)
    problems += location_problems(dest, cfg["course"].get("material_root"), kit_root())
    for extra in cfg.get("requires") or []:
        if extra not in deps.EXTRAS:
            problems.append(f"requires: unknown extra {extra!r}")
    modules = [load_module(m) for m in cfg["modules"]]
    index = units_mod.load_proposal(index_path)
    if not index["units"]:
        problems.append("the index has no units")
    guide = read_text(guide_path)
    if len(guide.strip()) < 200:
        problems.append("the guide is empty or a stub: the method guide must be written and approved first")
    locale_data, warnings, seed = {}, [], None
    if locale_mod.is_valid_tag(cfg["learner"].get("language")):
        cfg["learner"]["language"] = locale_mod.normalize_tag(cfg["learner"]["language"])
        locale_data, locale_problems, warnings, seed = resolve_locale(cfg, locale_path)
        problems += [f"locale: {p}" for p in locale_problems]
    if problems:
        raise StudyError("course not generated:\n  - " + "\n  - ".join(problems), 3)
    language = {"tag": cfg["learner"]["language"], "name": locale_data["messages"].get("meta.language_name"),
                "seed_catalog": seed, "locale_file": locale_path, "warnings": warnings,
                "samples": Messages(locale_data, cfg).samples()}
    if dry_run:
        return {"dest": str(dest), "course": cfg["course"]["id"], "units": len(index["units"]),
                "valid": True, "written": False, "language": language,
                "next": ["the proposal is valid; run the same command without --dry-run once the learner approves"]}

    dest.mkdir(parents=True, exist_ok=True)
    course = Course(dest, cfg)
    files: list[str] = []
    atomic_write(course.config_path, CONFIG_HEADER + dump_yaml(cfg))
    write_locale(course, locale_data)
    atomic_write(course.guide, guide if guide.endswith("\n") else guide + "\n")
    units_mod.save_index(course, index)
    templates = kit_root() / "core" / "templates"
    ctx = build_context(cfg, modules, Messages(locale_data, cfg))
    atomic_write(course.progress / "README.md", render_text(read_text(templates / "progress-README.md"), ctx, modules))
    atomic_write(course.sources / "README.md", render_text(read_text(templates / "sources-README.md"), ctx, modules))
    atomic_write(course.keys / "README.md", render_text(read_text(templates / "keys-README.md"), ctx, modules))
    files += ["course.yaml", "locale.yaml", "guide.md", "sources/units.yaml", "sources/README.md", "keys/README.md",
              "progress/README.md"]
    files += _copy_tools(dest, cfg)

    order = units_mod.unit_ids(index)
    segs = units_mod.get_unit(index, order[0]).get("segments") or []
    state_mod.save(course, state_mod.new_state(order[0], str(segs[0]["id"]) if segs else None), order)
    atomic_write(course.events, "")
    # Script-written notes are language-neutral (a command name and values): the log never changes language.
    events_mod.add(course, {"type": "note", "kind": "info",
                            "text": f"scaffold new (kit {kit_version()}, {cfg['learner']['language']})"},
                   unit_ids=set(order))
    stats.derive(course, events_mod.effective(events_mod.load(course)))
    files += ["progress/state.yaml", "progress/events.jsonl", "progress/journal.md", "progress/cards.md",
              "progress/errors.md", "progress/questions.md"]

    files += render_adapter(dest)["files"]
    atomic_write(course.maintenance / "inbox.jsonl", "")
    others = course.maintenance / cfg["maintenance"]["others_file"]
    atomic_write(others, render_text(read_text(templates / "others.md"), ctx, modules))
    maintenance.add_history(course, {
        "title": "Course generated",
        "problem": "No study system existed for this material.",
        "detected": "Initial setup with the course generator.",
        "solution": "Method guide approved by the learner; index, state, event log, tools and skills generated.",
        "references": "course.yaml, guide.md, sources/units.yaml",
        "applies_elsewhere": "no",
        "evidence": f"generated on {today()} with kit {kit_version()}; `study.py check` passed",
        "regression_eval": "kit: tests/test_scaffold.py",
    })
    files += [f"{cfg['maintenance']['dir']}/inbox.jsonl", f"{cfg['maintenance']['dir']}/history.jsonl",
              f"{cfg['maintenance']['dir']}/{cfg['maintenance']['history_file']}",
              f"{cfg['maintenance']['dir']}/{cfg['maintenance']['others_file']}"]
    return {"dest": str(dest), "course": cfg["course"]["id"], "units": len(order), "files": files,
            "language": language,
            "next": ["run `uv run --script tools/study.py doctor` inside the course",
                     "run `uv run --script tools/study.py check`",
                     "prepare (extract) the first unit only; later units are extracted when reached"]}


def upgrade_tools(dest: str | Path) -> dict:
    """Refresh a course's copy of the tools. Never touches progress/, the guide or the index."""
    dest = Path(dest).resolve()
    if not (dest / "course.yaml").exists():
        raise StudyError(f"{dest} is not a course", 2)
    old = read_text(dest / "tools" / "KIT_VERSION").strip() if (dest / "tools" / "KIT_VERSION").exists() else None
    # The configuration only decides which extras the refreshed study.py header declares. It is read
    # normalized, not validated, and when it cannot be read at all (broken YAML: this command is the
    # repair path for exactly that) the header the course already has is kept, so the tools are
    # refreshed anyway and the result says so.
    note = None
    try:
        requires = list(Course(dest).config.get("requires") or [])
    except (StudyError, TypeError, AttributeError, ValueError) as e:
        entry = dest / "tools" / "study.py"
        have = deps.header_packages(read_text(entry)) if entry.exists() else None
        requires = deps.extras_declared_by(have) if have is not None else []
        note = (f"course.yaml could not be read ({str(e).splitlines()[0]}), so the tools were refreshed keeping "
                + (f"the packages tools/study.py already declared ({', '.join(have)})" if have is not None
                   else "only the core packages (there was no tools/study.py to read)")
                + "; fix course.yaml and run this command again if `requires:` should change")
    _copy_tools(dest, {"requires": requires})
    out = {"dest": str(dest), "from": old, "to": kit_version(), "declares": deps.packages(requires)}
    if note:
        out["warning"] = note
    return out


def set_language(dest: str | Path, language: str, locale_path: str | None = None, dry_run: bool = False) -> dict:
    """Change the language a course is studied in. Never touches the event log (except one appended
    `note`), the state, the guide, the index, the keys or the method; see docs/multilingual.md §4.

    Refuses while a session plan is open, and refuses if the new locale is incomplete.
    """
    dest = Path(dest).resolve()
    course = Course(dest)
    if not course.config_path.exists():
        raise StudyError(f"{dest} is not a course", 2)
    cfg = course.checked_config()
    tag = locale_mod.normalize_tag(language)
    plan = state_mod.load(course).get("session_plan") if course.state.exists() else None
    if plan and plan.get("status") != "closed":
        raise StudyError("a session plan is open: close it first (`study.py plan close` in the course), "
                         "then change the language; nothing was changed", 1)
    old = cfg["learner"]["language"]
    new_cfg = copy.deepcopy(cfg)
    new_cfg["learner"]["language"] = tag
    data, problems, warnings, seed = resolve_locale(new_cfg, locale_path)
    if problems:
        raise StudyError("language not changed:\n  - " + "\n  - ".join(problems), 3)
    result = {"dest": str(dest), "from": old, "to": tag, "name": data["messages"].get("meta.language_name"),
              "seed_catalog": seed, "locale_file": locale_path, "warnings": warnings,
              "samples": Messages(data, new_cfg).samples(), "written": not dry_run,
              "untouched": ["progress/events.jsonl (one note appended)", "progress/state.yaml", "guide.md",
                            "sources/", "keys/", "course.yaml method"],
              "guide": (f"guide.md was not changed (it is the learner-approved method): if it is not written in "
                        f"{tag}, rewriting it is a separate maintenance task that needs the learner's approval")}
    if dry_run:
        return result
    raw = load_yaml(course.config_path) or {}
    raw.setdefault("learner", {})["language"] = tag
    atomic_write(course.config_path, CONFIG_HEADER + dump_yaml(raw))
    write_locale(course, data)
    course = Course(dest)
    result["files"] = ["course.yaml (learner.language)", "locale.yaml"] + render_adapter(dest)["files"]
    order = units_mod.unit_ids(units_mod.load_index(course))
    events_mod.add(course, {"type": "note", "kind": "decision", "text": f"scaffold set-language {old} -> {tag}"},
                   unit_ids=set(order))
    stats.derive(course, events_mod.effective(events_mod.load(course)))
    result["files"] += ["progress/*.md (views re-derived)"]
    return result
