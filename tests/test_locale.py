"""The learner chooses the language they learn in (docs/multilingual.md, §8 tests 1-23).

Strings are data: a closed key registry in code, the English reference catalog (the only one
the kit ships) under core/locales/, one complete locale.yaml per course. These tests keep catalogs and code in sync, prove
that no English leaks into what the learner reads, and that changing the language never touches
the record.
"""
import ast
import copy
import datetime as dt
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pytest

from conftest import EXAMPLE, KIT, as_json, item
from coursechef import cli, scaffold, stats
from coursechef import events as events_mod
from coursechef import locale as L
from coursechef import state as state_mod
from coursechef.config import Course
from coursechef.io import StudyError, dump_yaml, load_yaml, parse_yaml, read_text

FIXTURES = KIT / "tests" / "fixtures" / "locales"
CATALOGS = {p.stem: p for p in sorted((KIT / "core" / "locales").glob("*.yaml"))}
# A complete Spanish locale as the generator writes it for the mini course (example data, not a kit catalog).
ES = load_yaml(EXAMPLE / "proposal" / "locale.yaml")
# English words the kit itself would write to the learner. None of them can come from the mini
# course's material (titles "Sets", "Membership and subsets", ...), which is stripped anyway.
MARKERS = re.compile(
    r"\b(reviews?|cards?|units?|sections?|closing|closed|needs|no data|steps?|journal|tagged|errors|severe|"
    r"prompt|answer|origin|history|retired|keeps failing|revisit|special lesson|minutes?|monday|tuesday|"
    r"wednesday|pass|fail|informative|failing|prepared|daily cap|severity|expected|written|questions?|"
    r"help level|status|date|tags|any|advanced|session time|retrieval|tomorrow|course is finished)\b", re.I)
MATERIAL = ["Sets", "Membership and subsets", "Union and intersection", "Functions", "Injective and surjective"]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*")) if p.is_file()}


def leaks(text: str) -> list[str]:
    for s in MATERIAL:
        text = text.replace(s, "")
    return MARKERS.findall(text)


def generate(tmp_path, language: str, locale=None, name="course", modules=None) -> Course:
    cfg = load_yaml(EXAMPLE / "proposal" / "course.yaml")
    cfg["learner"]["language"] = language
    if modules is not None:
        cfg["modules"] = modules
    cfg_file = tmp_path / f"{name}-course.yaml"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    if isinstance(locale, dict):
        path = tmp_path / f"{name}-locale.yaml"
        path.write_text(dump_yaml(locale), encoding="utf-8")
        locale = path
    dest = tmp_path / name
    scaffold.new_course(str(cfg_file), str(EXAMPLE / "proposal" / "guide.md"), str(EXAMPLE / "proposal" / "units.yaml"),
                        dest, locale_path=str(locale) if locale else None)
    return Course(dest)


def call(course: Course, *args, data=None, tmp=None, capsys=None):
    argv = [str(a) for a in args]
    if data is not None:
        f = (tmp or course.root.parent) / f"input-{hashlib.md5(json.dumps(data).encode()).hexdigest()[:8]}.json"
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        argv += ["--from", str(f)]
    capsys.readouterr()
    code = cli.main(argv + ["--course", str(course.root)])
    return code, capsys.readouterr().out


@pytest.fixture
def spanish_course(tmp_path, clock) -> Course:
    """The same mini course, in Spanish: learner.language es-AR plus the example's complete es-AR
    catalog. Every test below that takes it is a test whose subject IS the language, so what it
    reads has to come from a course that speaks one the kit ships no catalog for; the shared
    `course` fixture is English, the kit's reference language, and would prove nothing here."""
    return generate(tmp_path, "es-AR", EXAMPLE / "proposal" / "locale.yaml", name="spanish")


SENTINEL = {key: f"⟦{n:03d}⟧" for n, key in enumerate(L.KEYS)}   # no words: key names would be words


def sentinel() -> dict:
    """A complete locale where every value is ⟦NNN⟧ plus its placeholders: any English the
    learner reads after generating with it came from code, not from the catalog."""
    en = L.load_catalog(CATALOGS["en"])
    return {
        "language": "qaa",   # BCP-47 private-use range: a language the kit cannot know
        "messages": {k: SENTINEL[k] + "".join(f" {{{p}}}" for p in ph) for k, ph in L.KEYS.items()},
        "labels": {"terms": {r: {"singular": f"⟦T{n}⟧", "plural": f"⟦T{n}+⟧"} for n, r in enumerate(L.TERM_ROLES)},
                   "criteria": {"exercises": "⟦c1⟧", "explain_back": "⟦c2⟧"},
                   "protocol": {"study.input": "⟦p1⟧", "study.exercises": "⟦p2⟧", "close.explain_back": "⟦p3⟧"}},
        "glossary": {k: {"term": f"⟦g{n}⟧", "gloss": f"⟦g{n}.⟧"} for n, k in enumerate(L.GLOSSARY_KEYS)},
        "triggers": {role: [f"⟦t{n}⟧"] for n, role in enumerate(en["triggers"])},
    }


# =========================================================================== catalog integrity

def test_01_key_registry_equals_english_reference():
    en = L.load_catalog(CATALOGS["en"])
    assert set(L.KEYS) == set(en["messages"])
    assert set(en["glossary"]) == set(L.GLOSSARY_KEYS) and set(en["triggers"]) == set(L.TRIGGER_ROLES)


@pytest.mark.parametrize("name", sorted(CATALOGS))
def test_02_every_shipped_catalog_is_complete_and_valid(name):
    data = L.load_catalog(CATALOGS[name])
    assert set(data["messages"]) == set(L.KEYS)
    problems, warnings = L.validate_catalog(data, kind="seed", language=name)
    assert problems == [] and warnings == []


def test_03_placeholders_identical_across_catalogs_and_unknown_ones_rejected():
    for name, path in CATALOGS.items():
        data = L.load_catalog(path)
        for key, value in data["messages"].items():
            assert L.placeholders(value) == set(L.KEYS[key]), (name, key)
    bad = L.load_catalog(CATALOGS["en"])
    bad["messages"]["plan.review_cards"] = "review {n} cards: {ids} {bogus}"
    problems, _ = L.validate_catalog(bad, kind="seed")
    assert any("plan.review_cards" in p and "placeholders" in p for p in problems)


def test_03b_the_kit_ships_only_the_english_reference():
    """Every learning language but English is translated for its course by the generator."""
    assert set(CATALOGS) == {"en"}
    assert "translations" not in L.load_catalog(CATALOGS["en"])   # English labels are used as they are
    for tag in ("es-AR", "es", "pt-BR", "de"):
        assert L.seed_catalog(tag) == (None, None)
    assert L.seed_catalog("en-GB")[1] == "en"


def test_04_validation_flags_every_kind_of_defect():
    good = load_yaml(FIXTURES / "ja.yaml")
    cfg = load_yaml(EXAMPLE / "proposal" / "course.yaml")
    cfg["learner"]["language"] = "ja"
    assert L.validate_catalog(good, kind="course", config=cfg) == ([], [])

    def problems_after(change):
        data = copy.deepcopy(good)
        change(data)
        return " | ".join(L.validate_catalog(data, kind="course", config=cfg)[0])

    assert "messages.plan.fill_rule: missing" in problems_after(lambda d: d["messages"].pop("plan.fill_rule"))
    assert "messages.view.journal.title: empty" in problems_after(
        lambda d: d["messages"].__setitem__("view.journal.title", "  "))
    assert "messages.plan.bogus: unknown key" in problems_after(lambda d: d["messages"].__setitem__("plan.bogus", "x"))
    assert "placeholders" in problems_after(lambda d: d["messages"].__setitem__("plan.review_cards", "{n} {cards}"))
    assert "triggers.tutor: needs at least one phrase" in problems_after(lambda d: d["triggers"].pop("tutor"))
    assert "triggers.grader: needs at least one phrase" in problems_after(lambda d: d["triggers"].__setitem__("grader", []))
    assert "must equal learner.language" in problems_after(lambda d: d.__setitem__("language", "ko"))
    assert "labels.criteria.exercises: missing" in problems_after(lambda d: d["labels"]["criteria"].pop("exercises"))
    assert "labels.terms.segment" in problems_after(lambda d: d["labels"]["terms"].pop("segment"))
    assert "glossary.leech" in problems_after(lambda d: d["glossary"].pop("leech"))


def test_05_trigger_bounds_and_non_latin_ascii_warning():
    good = load_yaml(FIXTURES / "ja.yaml")
    assert L.validate_catalog(good, kind="course")[1] == []
    long = copy.deepcopy(good)
    long["triggers"]["progress"] = ["x", "y" * 61, good["triggers"]["progress"][0]]
    problems = L.validate_catalog(long, kind="course")[0]
    assert sum("triggers.progress" in p for p in problems) == 2
    romaji = copy.deepcopy(good)
    romaji["triggers"] = {role: ["kyou wa nani o suru"] for role in L.TRIGGER_ROLES}
    problems, warnings = L.validate_catalog(romaji, kind="course")
    assert problems == [] and len(warnings) == 1 and "non-Latin" in warnings[0]
    latin = copy.deepcopy(romaji)
    latin["language"] = "sr-Latn"                    # an explicit Latin script subtag: no warning
    assert L.validate_catalog(latin, kind="course")[1] == []


def test_06_missing_key_falls_back_to_english_and_check_reports_it(course, capsys):
    data = load_yaml(course.locale_path)
    data["messages"].pop("plan.fill_rule")
    course.locale_path.write_text(dump_yaml(data), encoding="utf-8")
    m = L.Messages.for_course(course)
    assert m.missing == ["plan.fill_rule"]
    english = L.load_catalog(CATALOGS["en"])["messages"]["plan.fill_rule"]
    assert m.msg("plan.fill_rule", min=25, max=40) == english.format(min=25, max=40)
    code, out = call(course, "plan", "propose", capsys=capsys)   # never crashes mid-session
    assert code == 0 and as_json(out)["fill_rule"].startswith("steps are added")
    code, out = call(course, "check", "--json", capsys=capsys)
    assert code == 3 and "locale.yaml: messages.plan.fill_rule: missing" in as_json(out)["problems"]


# =========================================================================== no English leak

def scripted_session(course: Course, capsys, tmp_path) -> list[str]:
    """Drive every learner-facing producer once and return what the learner could read."""
    seen = []

    def run(*args, data=None, expect=0):
        code, out = call(course, *args, data=data, tmp=tmp_path, capsys=capsys)
        assert code == expect, (args, out)
        return out

    run("events", "add", data=[item(1, n, n != 2, tags=["empty_set"]) for n in range(1, 5)])
    run("events", "add", data={"type": "question", "text": "zz", "level": 2, "status": "open", "tags": ["empty_set"]})
    run("events", "add", data={"type": "production", "source": "production", "units": 2,
                               "errors": [{"tag": "notation", "error": "zz", "form": "zz", "severity": "notation"}]})
    run("cards", "add", data=[{"prompt": "∅ ⊆ ___", "answer": "zz", "origin": "zz", "tags": ["empty_set"]}])
    run("state", "list-add", "review_queue", data={"unit": "01", "date": "2026-03-02", "kind": "retrieval"})
    plan = as_json(run("plan", "propose"))
    seen += [s["what"] for s in plan["steps"]] + plan["notes"] + [plan["fill_rule"]]
    run("plan", "propose", "--write")
    for s in plan["steps"]:
        run("step", "start", s["n"])
        run("step", "done", s["n"])
    run("plan", "close")
    seen += [as_json(run("next", "write"))["assumptions"]]
    close = as_json(run("unit", "close"))
    seen += [close["why"]] + [c["label"] for c in close["criteria"]] + [c["detail"] for c in close["criteria"]]
    seen += [run("stats", "report")]
    report = as_json(run("stats", "report", "--json"))
    seen += [c["detail"] for c in report["criteria"]]
    run("state", "set", "special_lesson.units_since_last", "5")
    seen += [t["detail"] for t in as_json(run("stats", "focus"))["triggers"]]
    brief = as_json(run("brief"))
    seen += [brief["weekday"]] + [c["label"] for c in brief["criteria"]] + [c["detail"] for c in brief["criteria"]]
    seen += [run("unit", "list")]
    close = as_json(run("unit", "close", "--allow-cap"))
    run("derive")
    for name in ("journal.md", "cards.md", "errors.md", "questions.md"):
        seen += read_text(course.progress / name).split("\n")[1:]          # without the model-facing banner
    seen += [s["missing"] for s in state_mod.load(course)["deferred_units"]]
    return seen


def es_terms():
    return ES["labels"]["terms"]


def test_07_sentinel_catalog_no_english_reaches_the_learner(tmp_path, clock, capsys):
    course = generate(tmp_path, "qaa", sentinel())
    seen = scripted_session(course, capsys, tmp_path)
    text = "\n".join(seen)
    assert all(SENTINEL[k] in text for k in ("plan.step_segment_titled", "view.journal.title", "verdict.fail",
                                              "plan.revisit", "review_kind.retrieval", "unit.not_closed"))
    found = leaks(text)
    assert not found, f"English reached the learner from code: {sorted(set(found))}"


def test_08_spanish_course_reads_in_spanish(spanish_course, capsys, tmp_path):
    seen = scripted_session(spanish_course, capsys, tmp_path)
    text = "\n".join(seen)
    es = ES["messages"]
    assert f"# {es['view.journal.title']}" in text and es["result.cap"] in text and es["verdict.fail"] in text
    m = L.Messages.for_course(spanish_course)
    unit, seg = m.term("unit"), m.term("segment")
    assert f"{unit} 01 «Sets», {seg} 1.1" in text and unit == es_terms()["unit"]["singular"]
    found = leaks(text)
    assert not found, f"English in a Spanish course: {sorted(set(found))}"


@pytest.mark.parametrize("fixture,tag", [("ja.yaml", "ja"), ("ar.yaml", "ar-EG")])
def test_09_non_latin_and_rtl_courses(tmp_path, clock, capsys, fixture, tag):
    course = generate(tmp_path, tag, FIXTURES / fixture)
    code, out = call(course, "check", "--json", capsys=capsys)
    assert code == 0 and as_json(out)["ok"], out
    # the locale round-trips byte for byte (RTL text, quotes, colons, full-width punctuation)
    text = read_text(course.locale_path)
    data = parse_yaml(text)
    assert L.LOCALE_HEADER + dump_yaml(data) == text
    source = load_yaml(FIXTURES / fixture)
    assert data["messages"] == source["messages"] and data["glossary"] == source["glossary"]
    # derive is idempotent
    call(course, "events", "add", data=[item(1, 1, False, tags=["empty_set"])], tmp=tmp_path, capsys=capsys)
    call(course, "derive", capsys=capsys)
    first = {p.name: p.read_bytes() for p in course.progress.glob("*.md")}
    call(course, "derive", capsys=capsys)
    assert first == {p.name: p.read_bytes() for p in course.progress.glob("*.md")}
    assert source["messages"]["view.errors.title"] in first["errors.md"].decode("utf-8")
    # skills carry the learner's phrases in a valid frontmatter
    for folder in (course.root / ".claude" / "skills").iterdir():
        head = folder.joinpath("SKILL.md").read_text(encoding="utf-8")[4:].split("\n---\n")[0]
        meta = parse_yaml(head)
        role = folder.name.replace("mini-sets-", "")
        assert source["triggers"][role][0] in meta["description"] and len(meta["description"]) <= 1024
    # free text in the learner's script round-trips through the log
    note = source["glossary"]["card"]["gloss"] + " «" + source["messages"]["meta.language_name"] + "» \"'"
    call(course, "note", "info", note, capsys=capsys)
    code, out = call(course, "events", "query", "--type", "note", "--last", "1", capsys=capsys)
    assert json.loads(out.strip())["text"] == note


def test_10_weekday_comes_from_the_catalog(spanish_course, tmp_path, clock, capsys):
    clock("2026-03-04 09:00")                         # a Wednesday
    es = ES["messages"]
    assert as_json(call(spanish_course, "brief", capsys=capsys)[1])["weekday"] == es["weekday.2"]
    assert as_json(call(spanish_course, "now", "--json", capsys=capsys)[1])["weekday"] == es["weekday.2"]
    ja = generate(tmp_path, "ja", FIXTURES / "ja.yaml", name="ja")
    assert as_json(call(ja, "brief", capsys=capsys)[1])["weekday"] == load_yaml(FIXTURES / "ja.yaml")["messages"]["weekday.2"]


def test_11_the_decimal_mark_comes_from_the_catalog(spanish_course):
    """Checked on a Spanish course on purpose. English writes 87.5 the way Python writes it by
    itself, so an English course cannot tell a number that went through the catalog from one that
    never did; a Spanish course can, because the comma can only come from `num.decimal`."""
    m = L.Messages.for_course(spanish_course)
    assert m.msg("score.value", correct=7, total=8, pct=m.number(87.5)) == "7/8 = 87,5 %"


# =========================================================================== BCP-47

@pytest.mark.parametrize("raw,norm", [("es-AR", "es-AR"), ("pt-BR", "pt-BR"), ("ja", "ja"), ("grc", "grc"),
                                      ("ar-EG", "ar-EG"), ("sr-Cyrl-RS", "sr-Cyrl-RS"), ("ES-ar", "es-AR"),
                                      ("zh-hant-tw", "zh-Hant-TW"), ("es-419", "es-419"),
                                      ("de-CH-1996", "de-CH-1996")])
def test_11_bcp47_accepts_and_normalises(raw, norm):
    assert L.normalize_tag(raw) == norm and L.is_valid_tag(raw)


@pytest.mark.parametrize("raw", ["", "spanish", "es_AR", "x!", "e", "es-", " es", "es AR", "es-AR ", None, 12])
def test_11_bcp47_rejects(raw):
    assert not L.is_valid_tag(raw)
    with pytest.raises(StudyError):
        L.normalize_tag(raw)


def test_12_draft_config_with_an_invalid_tag_exits_1_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "course.yaml"
    with pytest.raises(StudyError) as e:
        cli.main(["scaffold", "draft-config", "--id", "x", "--title", "X", "--language", "spanish",
                  "--material", str(EXAMPLE / "material"), "--out", str(out)])
    assert e.value.code == 1 and "BCP-47" in str(e.value) and not out.exists()
    assert cli.main(["scaffold", "draft-config", "--id", "x", "--title", "X", "--language", "PT-br",
                     "--material-language", "en", "--material", str(EXAMPLE / "material"), "--out", str(out)]) == 0
    cfg = load_yaml(out)
    assert cfg["learner"]["language"] == "pt-BR" and cfg["course"]["material_language"] == "en"
    assert cfg["triggers"] == {}                       # phrases live in locale.yaml now


# =========================================================================== generation and language change

def test_13_english_course_needs_no_locale_file_any_other_language_does(tmp_path, clock, capsys):
    cfg = scaffold.draft_config("demo", "Demo", "en-GB", ["stem"], str(EXAMPLE / "material"))
    cfg_file = tmp_path / "course.yaml"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    result = scaffold.new_course(str(cfg_file), str(EXAMPLE / "proposal/guide.md"),
                                 str(EXAMPLE / "proposal/units.yaml"), tmp_path / "out")
    assert result["language"]["seed_catalog"] == "en" and len(result["language"]["samples"]) == 4
    course = Course(tmp_path / "out")
    data = load_yaml(course.locale_path)
    assert L.validate_catalog(data, kind="course", config=course.config) == ([], [])
    assert data["labels"]["terms"]["segment"]["singular"] == "topic"
    assert cli.main(["check", "--course", str(course.root)]) == 0
    # Spanish, like every other language, needs the complete translation
    cfg["learner"]["language"] = "es-AR"
    cfg_file.write_text(dump_yaml(cfg), encoding="utf-8")
    with pytest.raises(StudyError) as e:
        scaffold.new_course(str(cfg_file), str(EXAMPLE / "proposal/guide.md"), str(EXAMPLE / "proposal/units.yaml"),
                            tmp_path / "es")
    assert "no catalog for es-AR" in str(e.value) and "only English" in str(e.value)
    assert not (tmp_path / "es").exists()


def test_14_uncovered_language_needs_a_locale_file(tmp_path, clock):
    with pytest.raises(StudyError) as e:
        generate(tmp_path, "ja", name="no-locale")
    assert e.value.code == 3 and "no catalog for ja" in str(e.value)
    assert not (tmp_path / "no-locale").exists()
    course = generate(tmp_path, "ja", FIXTURES / "ja.yaml", name="with-locale")
    assert load_yaml(course.locale_path)["language"] == "ja"


def test_15_incomplete_locale_fails_listing_missing_keys(tmp_path, clock):
    partial = load_yaml(FIXTURES / "ja.yaml")
    for key in ("plan.fill_rule", "weekday.3"):
        partial["messages"].pop(key)
    partial["labels"]["protocol"].pop("study.input")
    with pytest.raises(StudyError) as e:
        generate(tmp_path, "ja", partial, name="partial")
    text = str(e.value)
    assert "messages.plan.fill_rule: missing" in text and "messages.weekday.3: missing" in text
    assert "labels.protocol.study.input: missing" in text
    assert not (tmp_path / "partial").exists()


def test_16_set_language_changes_strings_never_the_record(spanish_course, make_run, capsys):
    # The switch has to start from a course that already speaks a language of its own, so that
    # what changes (every string) and what does not (the record) are both visible.
    course, run = spanish_course, make_run(spanish_course)
    run("events", "add", data=[item(1, 1, False, tags=["empty_set"])])
    run("note", "info", "free text the learner wrote")
    run("derive")
    events_before = course.events.read_bytes()
    keep = {p: sha(course.root / p) for p in ("guide.md", "progress/state.yaml", "sources/units.yaml",
                                               "keys/README.md")}
    cfg_before = load_yaml(course.config_path)
    _, out = run("scaffold", "set-language", "--dest", course.root, "--language", "pt-BR",
                 "--locale", FIXTURES / "pt-BR.yaml")
    result = as_json(out)
    assert result["from"] == "es-AR" and result["to"] == "pt-BR" and "guide.md was not changed" in result["guide"]
    after = course.events.read_bytes()
    assert after.startswith(events_before)
    added = [json.loads(x) for x in after[len(events_before):].decode("utf-8").splitlines()]
    assert len(added) == 1 and added[0]["type"] == "note" and added[0]["kind"] == "decision"
    assert {p: sha(course.root / p) for p in keep} == keep
    cfg_after = load_yaml(course.config_path)
    assert cfg_after["learner"].pop("language") == "pt-BR"
    cfg_before["learner"].pop("language")
    assert cfg_after == cfg_before
    pt = load_yaml(FIXTURES / "pt-BR.yaml")
    assert load_yaml(course.locale_path)["language"] == "pt-BR"
    assert f"# {pt['messages']['view.journal.title']}" in read_text(course.progress / "journal.md")
    assert pt["messages"]["severity.severe"] in read_text(course.progress / "errors.md")
    session = read_text(course.root / ".claude/skills/mini-sets-session/SKILL.md")
    assert pt["triggers"]["session"][0] in session and "**pt-BR**" in session
    assert "**pt-BR**" in read_text(course.root / "CLAUDE.md")
    run("check")


def test_17_set_language_refuses_with_an_open_plan(course, run):
    run("plan", "propose", "--write")
    before = snapshot(course.root)
    _, err = run("scaffold", "set-language", "--dest", course.root, "--language", "en", expect=1)
    assert "plan close" in err
    assert snapshot(course.root) == before


def test_18_uncovered_language_needs_a_complete_locale(course, run):
    before = snapshot(course.root)
    _, err = run("scaffold", "set-language", "--dest", course.root, "--language", "ja", expect=3)
    assert "no catalog for ja" in err and snapshot(course.root) == before
    run("scaffold", "set-language", "--dest", course.root, "--language", "ja", "--locale", FIXTURES / "ja.yaml")
    assert load_yaml(course.locale_path)["language"] == "ja"
    assert load_yaml(FIXTURES / "ja.yaml")["messages"]["view.journal.title"] in read_text(course.progress / "journal.md")


def test_19_legacy_course_without_locale_keeps_working(course, run, capsys):
    """A course generated before locales existed: labels and terms in course.yaml, no locale.yaml."""
    course.locale_path.unlink()
    raw = load_yaml(course.config_path)
    raw["course"]["unit_term"] = {"singular": "legacy-term", "plural": "legacy-terms"}
    raw["method"]["criteria"][0]["label"] = "legacy label"
    raw["triggers"] = {"session": ["a phrase from an old course"]}
    course.config_path.write_text(dump_yaml(raw), encoding="utf-8")
    course = Course(course.root)
    _, out = run("check", "--json")
    result = as_json(out)
    assert result["ok"] and any("locale.yaml: missing" in w for w in result["warnings"])
    _, out = run("plan", "propose")
    assert as_json(out)["steps"][0]["what"].startswith("legacy-term 01 «Sets»")  # term from course.yaml
    _, out = run("stats", "report", "--json")
    assert as_json(out)["criteria"][0]["label"] == "legacy label"
    scaffold.render_adapter(course.root)
    session = read_text(course.root / ".claude/skills/mini-sets-session/SKILL.md")
    assert "a phrase from an old course" in session and "I have 20 minutes" in session
    run("locale", "validate", expect=2)
    # the way out of legacy: set-language names the course-specific labels it needs, then succeeds
    lacking = load_yaml(EXAMPLE / "proposal" / "locale.yaml")
    lacking["labels"]["terms"].pop("unit")
    lacking["labels"]["criteria"].pop("exercises")
    path = course.root.parent / "lacking-locale.yaml"
    path.write_text(dump_yaml(lacking), encoding="utf-8")
    _, err = run("scaffold", "set-language", "--dest", course.root, "--language", "es-AR", "--locale", path, expect=3)
    assert "labels.terms.unit" in err and "labels.criteria.exercises" in err
    extra = load_yaml(EXAMPLE / "proposal" / "locale.yaml")
    extra["labels"]["terms"]["unit"] = {"singular": "lecci\u00f3n", "plural": "lecciones"}
    extra["labels"]["criteria"]["exercises"] = "legacy label, translated"
    path = course.root.parent / "legacy-locale.yaml"
    path.write_text(dump_yaml(extra), encoding="utf-8")
    run("scaffold", "set-language", "--dest", course.root, "--language", "es-AR", "--locale", path)
    assert course.locale_path.exists()
    run("check")


# =========================================================================== event-log neutrality

FREE_TEXT = {"text", "prompt", "answer", "response", "key", "origin", "form", "error", "reason", "detail",
             "summary", "evidence"}


def test_20_event_log_stays_language_neutral(course, capsys, tmp_path):
    scripted_session(course, capsys, tmp_path)
    call(course, "note", "session_open", "free text written by the learner", capsys=capsys)
    es = ES
    strings = {v for v in es["messages"].values() if not L.placeholders(v) and len(v) > 3}
    strings |= {g["term"] for g in es["glossary"].values()} | set(es["labels"]["criteria"].values())
    strings |= {v for v in load_yaml(course.locale_path)["labels"]["protocol"].values()}
    closed = {"type": set(events_mod.TYPES), "kind": set(events_mod.NOTE_KINDS) | {None},
              "result": set(events_mod.REVIEW_RESULTS) | {"advance", "cap"},
              "status": set(events_mod.QUESTION_STATUS), "source": set(course.method["sources"])}

    def machine_values(obj, field=None):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k not in FREE_TEXT:
                    yield from machine_values(v, k)
        elif isinstance(obj, list):
            for v in obj:
                yield from machine_values(v, field)
        elif isinstance(obj, str):
            yield field, obj

    events = events_mod.load(course)
    assert len(events) >= 10
    for e in events:
        for field, allowed in closed.items():
            if field in e and not (e["type"] == "card" and field == "kind"):
                assert e[field] in allowed, (field, e)
        for field, value in machine_values(e):
            assert value not in strings and not any(s in value for s in strings if len(s) > 6), (field, value)


def test_21_set_language_changes_views_not_effective_state(course, run, capsys, tmp_path):
    scripted_session(course, capsys, tmp_path)
    eff = events_mod.effective(events_mod.load(course))

    def facts():
        crit = stats.unit_criteria(course, eff, "01")
        return ([(c["id"], c["passed"], c.get("correct"), c.get("total")) for c in crit],
                stats.tag_counts(eff, ["01", "02"]), state_mod.load(course))

    before = facts()
    views = {n: read_text(course.progress / n) for n in ("journal.md", "cards.md", "errors.md")}
    run("scaffold", "set-language", "--dest", course.root, "--language", "ar-EG", "--locale", FIXTURES / "ar.yaml")
    run("derive")
    assert facts() == before
    for name, text in views.items():
        assert read_text(course.progress / name) != text, name


# =========================================================================== CLI: locale

def test_locale_validate_file_and_course(tmp_path, capsys, spanish_course):
    assert cli.main(["locale", "validate", "--file", str(FIXTURES / "ja.yaml")]) == 0
    assert "OK" in capsys.readouterr().out
    cfg = tmp_path / "ja-course.yaml"
    raw = load_yaml(EXAMPLE / "proposal/course.yaml")
    raw["learner"]["language"] = "ja"
    cfg.write_text(dump_yaml(raw), encoding="utf-8")
    assert cli.main(["locale", "validate", "--file", str(FIXTURES / "ja.yaml"), "--config", str(cfg), "--json"]) == 0
    result = as_json(capsys.readouterr().out)
    assert result["ok"] and len(result["samples"]) == 4
    # the example's complete Spanish file validates on its own: no kit catalog is involved. The
    # config it is checked against has to declare es-AR too, since a catalog is validated for the
    # language of its course; the example proposal is in English, so the test writes the es-AR one.
    es_cfg = tmp_path / "es-course.yaml"
    raw = load_yaml(EXAMPLE / "proposal/course.yaml")
    raw["learner"]["language"] = "es-AR"
    es_cfg.write_text(dump_yaml(raw), encoding="utf-8")
    assert cli.main(["locale", "validate", "--file", str(EXAMPLE / "proposal/locale.yaml"),
                     "--config", str(es_cfg), "--json"]) == 0
    assert as_json(capsys.readouterr().out)["seed_catalog"] is None
    # a file with only the language says the whole catalog is missing
    empty = tmp_path / "empty.yaml"
    empty.write_text("language: es-AR\n", encoding="utf-8")
    assert cli.main(["locale", "validate", "--file", str(empty), "--config", str(es_cfg),
                     "--json"]) == 3
    problems = as_json(capsys.readouterr().out)["problems"]
    assert "messages.weekday.0: missing" in problems and any(p.startswith("labels.protocol.study.input: missing") for p in problems)
    # for English, a partial file holds only the course-specific labels; the rest comes from en.yaml
    en_cfg = tmp_path / "en-course.yaml"
    raw = load_yaml(EXAMPLE / "proposal/course.yaml")
    raw["learner"]["language"] = "en"
    en_cfg.write_text(dump_yaml(raw), encoding="utf-8")
    en_file = tmp_path / "en.yaml"
    en_file.write_text("language: en\n", encoding="utf-8")
    assert cli.main(["locale", "validate", "--file", str(en_file), "--config", str(en_cfg), "--json"]) == 0
    assert as_json(capsys.readouterr().out)["seed_catalog"] == "en"
    # against a course, both commands read that course's own catalog: a Spanish course, so what
    # `show` prints is the Spanish string and not the English the kit would fall back to
    assert cli.main(["locale", "validate", "--course", str(spanish_course.root)]) == 0
    capsys.readouterr()
    assert cli.main(["locale", "show", "--key", "view.journal.title", "--course", str(spanish_course.root)]) == 0
    assert capsys.readouterr().out.strip() == ES["messages"]["view.journal.title"]


def test_locale_merge_validates(course, run):
    before = course.locale_path.read_bytes()
    run("locale", "merge", data={"messages": {"plan.fill_rule": "{min} {nope}"}}, expect=3)
    run("locale", "merge", data={"language": "pt"}, expect=1)
    assert course.locale_path.read_bytes() == before


# =========================================================================== repository guards

def test_22_no_english_literals_in_planner_and_stats():
    """Learner-facing prose in planner.py/stats.py must come from the catalog. English that is
    allowed there: docstrings, errors (model-facing) and the generated-view banner."""
    for name in ("planner.py", "stats.py"):
        tree = ast.parse((KIT / "core" / "coursechef" / name).read_text(encoding="utf-8"))
        skip = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.Module)) and ast.get_docstring(node):
                skip.add(id(node.body[0].value))
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "StudyError":
                skip |= {id(n) for n in ast.walk(node)}
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "BANNER" for t in node.targets):
                skip |= {id(n) for n in ast.walk(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip \
                    and " " in node.value.strip():
                assert not MARKERS.search(node.value), f"{name}: English literal {node.value!r}"


ALLOWED_NON_ENGLISH = {   # functional vocabularies that recognise material written in other languages
    "core/coursechef/inventory.py": "file-name patterns for keys and exercises in several languages",
    "core/coursechef/units.py": "unit-number patterns in material file names",
    "tests/conftest.py": "a course path with a non-ASCII character (Windows path handling)",
    "tests/test_material.py": "material file names in other languages, which the inventory must recognise",
    "evals/behavior/harness.py": "stop words that tell the learner's language apart from English",
    "tests/test_locale.py": "this guard's own list of non-English words",
}
NON_ENGLISH_WORDS = re.compile(r"\b(qu[e\u00e9]|tengo|vengo|ejercicios?|unidad|tarjetas?|sesi[o\u00f3]n|"
                               r"arranquemos|corregime|tomame|lecci[o\u00f3]n|voc[e\u00ea]|n[a\u00e3]o|"
                               r"exerc[i\u00ed]cios?)\b", re.I)


def test_23_no_non_english_prose_in_code_and_templates():
    """The repository is in English. Non-English text lives only in core/locales/ (except en.yaml),
    tests/fixtures/locales/ and examples/ (plus the learner turns of eval cases and e2e scenarios)."""
    roots = ["core", "adapters", "modules", "skills", "tests", "evals/behavior", "evals/e2e"]
    offenders = []
    for root in roots:
        for path in sorted((KIT / root).rglob("*")):
            rel = path.relative_to(KIT).as_posix()
            if not path.is_file() or path.suffix not in (".py", ".md", ".yaml", ".txt") or "__pycache__" in rel \
                    or "results" in path.parts or rel in ALLOWED_NON_ENGLISH:
                continue
            if rel.startswith(("core/locales/", "tests/fixtures/locales/", "evals/behavior/cases/",
                               "evals/e2e/scenarios/", "evals/e2e/phrasing/")) \
                    and rel != "core/locales/en.yaml":
                continue
            text = path.read_text(encoding="utf-8")
            letters = {ch for ch in text if ord(ch) > 127 and unicodedata.category(ch).startswith("L")}
            words = NON_ENGLISH_WORDS.findall(text)
            if letters or words:
                offenders.append(f"{rel}: {sorted(letters)[:8]} {words[:5]}")
    assert not offenders, "non-English text outside the allowed folders:\n" + "\n".join(offenders)
