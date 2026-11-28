# Multilingual support: audit and design

Status: implemented (2026-11-24); decisions taken where this design left room are listed in
`docs/design.md` §4b. Revised the same day: the kit ships **only the English catalog**; every
other learning language, Spanish included, is translated for its course by the generator
(§2, §6), and the learning language is **inferred from the language the learner writes in**
(§6). The repository stays 100 % English; **the course is taught in the learner's language**. Strings are deterministic, schema-validated
data managed by scripts; Python stdlib + pyyaml only; safe on Windows and in synced folders;
nothing personal hardcoded.

## 1. Audit: where learner-facing text is produced

Producer: S = script (deterministic), G = generator (model, at generation time), M = model (at
study time).

| # | Surface | Where | Producer | Before | Target |
|---|---|---|---|---|---|
| 1 | Model replies in sessions | `adapters/claude/templates/CLAUDE.md` ("Talk to the learner in {{language}} … Translate weekdays, labels and field names") + all 7 skill templates | M | learner language by instruction; model translates tool output on the fly | learner language with far less on-the-fly translation (§2) |
| 2 | Method guide `guide.md` | generator step 5.3, `core/templates/guide.template.md` | G | learner language | unchanged; add glossary section (§3) |
| 3 | Plan step `what`, notes, `fill_rule` | `core/coursechef/planner.py` (`_describe`, `propose`) | S | English, stored in `state.yaml` and relayed | localized by the script from a catalog |
| 4 | Protocol step labels | `config.py` `DEFAULTS["method"]["protocol"]`, `modules/*/module.yaml` | S/G | English unless the generator translates | learner language, as data, completeness-validated |
| 5 | Criterion labels | `config.py` DEFAULTS, `modules/languages/module.yaml` | S/G | English defaults | learner language, as data |
| 6 | `unit_term` / `segment_term` | `config.py`, module.yaml; used in planner and templates | S/G | English | learner language |
| 7 | Criterion `detail`, verdicts | `stats.py` (`fmt_pct`, `criterion_status`), `cli.py` `cmd_stats`, `planner.close_unit` `why` | S | English, relayed | localized by the script |
| 8 | Generated Markdown views | `stats.py` `view_journal/view_cards/view_errors/view_questions` | S | English | localized, regenerated idempotently from the log |
| 9 | Weekday | `planner.brief` `strftime("%A")`, `cli.cmd_now` | S | English | from a 7-name list per catalog (never `locale.setlocale`: unreliable on Windows, process-global) |
| 10 | Trigger phrases | `core/templates/triggers.yaml` (en/es/pt); `scaffold.triggers_for` silently falls back to English | S | en/es/pt only | any language; generator supplies uncovered ones; validated |
| 11 | Skill `description` frontmatter | skill templates | S | English prose + localized triggers + "in any language" | keep as is |
| 12 | `-fix` prompt | `adapters/claude/templates/prompts/fix.md` | S | English | human-read how-to lines localized; instruction block stays English |
| 13 | Generator dialogue / hand-over | `skills/course-generator/SKILL.md` | G | user's language | unchanged; the learning language is inferred from the learner's messages and stated back for correction (§6) |
| 14 | Event log | `progress/events.jsonl` | S/M | closed English ids; free text as written | **stays language-neutral** forever |
| 15 | `state.yaml` | validator messages; plan `what` | S | English | `what` localized via #3; validator messages stay English |
| 16 | Course READMEs, `course.yaml`/`state.yaml` headers, maintenance history, `others.md` | `core/templates/*`, `scaffold.CONFIG_HEADER`, `state.HEADER`, `maintenance.py` | S | English | **stay English** (audience: the assistant and the cross-course maintenance protocol) |
| 17 | Error messages (`StudyError`) | everywhere | S | English | stay English (model-facing) |
| 18 | Eval language detection | `evals/behavior/harness.py` (`QUESTION_LANG_HINTS`) | — | en/es/pt, Latin only | add script-based detection (ja, ar, el) |

Gap: before this design, the only mechanism for a non-English course was row 1 (a prompt
instruction to translate). Rows 3–10 and 12 leaked English into generated files or into
strings the model had to re-translate every turn.

## 2. Where localized strings live

Options considered: (A) model translates on the fly — rejected: nondeterministic, untestable,
leaves files in English; (B) all strings inside `course.yaml` — bloats the method file and makes
a language change a method edit; (C) kit catalogs only — fails for languages the kit does not
ship and breaks course self-containment.

**Decision (D): one English reference catalog in the kit + one complete per-course
`locale.yaml` as the runtime source.** (A first version also shipped Spanish and Portuguese
seed catalogs; they were removed so that every language follows the same, tested path and no
language is privileged by what happens to be in the kit.)

1. **Closed key set in code, English reference values in data.** `core/coursechef/locale.py`
   defines every message key with its required `{placeholders}`. `core/locales/en.yaml` is the
   reference catalog; key set and `en.yaml` must match exactly (tested).
2. **The only catalog shipped by the kit is `core/locales/en.yaml`**
   (`core/templates/triggers.yaml` folded into it and was retired). The loading code is generic
   (a catalog for the tag, else its primary subtag), so an English course needs no locale file
   beyond its own customised labels; for every other language the course's file is complete.
3. **Every generated course carries `<course>/locale.yaml`** (`Course.locale_path`), written by
   `scaffold new`; the only runtime source the tools read:

   ```yaml
   language: es-AR            # BCP-47, must equal learner.language
   messages:                  # closed key set; placeholders checked
     plan.review_cards: "<review {n} due card(s): {ids}>"
     view.journal.title: "<Journal>"
     weekday.0: "<Monday>"
   labels:                    # keyed by the English ids used in course.yaml
     terms: {unit: {singular: "<lesson>", plural: "<lessons>"}, segment: {...}}
     criteria: {exercises: "<closed exercises>", ...}
     protocol: {study.input: "...", ...}
   glossary:                  # method terms, for consistent wording (§3)
     card: {term: "<card>", gloss: "..."}
   triggers:
     session: ["<what's on today>", ...]
   ```

   (`<...>` = the text in the learning language; `examples/mini-course/proposal/locale.yaml`
   is a complete real example in Spanish.)

   `course.yaml` becomes language-neutral (structure + English ids + numbers = the method), like
   the event log. Legacy courses with in-place `label:` / `unit_term:` values keep validating;
   those values act as the locale fallback.
4. **Every language but English:** the generator translates `en.yaml` completely, once, at
   generation time, into `_proposal/locale.yaml` (with the course's own labels and terms); the learner sees samples with the proposal; then it is
   frozen data. `study.py locale validate` checks every key present, no empty values, identical
   placeholder sets, triggers per role, `language` equals `learner.language`. `scaffold new`
   refuses to generate if validation fails.
5. **Runtime API:** `locale.Messages(course)`; `msg(key, **kw)` falls back to the embedded
   English reference for a missing key (never crashes mid-session) while `check` reports the
   missing key. `planner.py`, `stats.py` and learner-relayed parts of `cli.py` use `msg()`.
   Model-facing surfaces (errors, validator messages, JSON field names, READMEs, maintenance
   history) do not.

## 3. Material language vs. learner language

Three languages can coexist: **learner language** (the kit's voice), **material language** (the
book), **target language** (what a language course teaches).

- `course.material_language` (BCP-47 or `null`), set by the generator. Core rule in `CLAUDE.md`:
  material is quoted verbatim in its original language; translations, when allowed, are given
  alongside and marked as such.
- Languages module: `module_config.languages: {target_language, first_language}` (first
  defaults to `learner.language`); fragments render the concrete language names.
- **Never-translate carve-out:** the learner-language rule applies to the kit's voice (plans,
  feedback, glosses), never to target-language content; target-language sentences are not
  translated wholesale unless the guide's method says so.
- **Glossary of method terms** in `locale.yaml: glossary`, rendered into `CLAUDE.md` as a table
  (term, learner-language name, one-line gloss) with the instruction to use these exact terms.

## 4. Changing the language of an existing course

`study.py scaffold set-language --dest DIR --language TAG [--locale FILE]`:

1. Validate TAG. Refuse while `state.yaml` has an open session plan (say to run `plan close`).
2. Resolve the new locale: the English catalog for English, otherwise `--locale FILE` (a
   complete translation written in the maintenance session with learner approval); validate;
   refuse if incomplete.
3. Write `locale.yaml`; set `learner.language` in `course.yaml` by script.
4. Re-render adapter files (skills with new triggers, `CLAUDE.md` with glossary/labels, fix prompt).
5. Re-derive views.
6. Append one `note` event (`kind: decision`) recording the change.

Invariants: `events.jsonl` untouched; past free text never rewritten; `state.yaml` data
untouched; `guide.md` untouched (the command says the guide is still in the old language and
rewriting it is a maintenance task needing approval); `keys/` and `sources/units/` untouched;
the method in `course.yaml` untouched except `learner.language`.

## 5. Trigger phrases for any language

- Phrases stay embedded in skill descriptions, plus the "in any language" catch-all.
- Source: `locale.yaml: triggers`, written with the rest of the translation; English phrases are added to
  the learner-language ones (bilingual triggering helps routing). No silent English fallback.
- Generator guidance: per role, 4–8 short phrases a learner naturally types, in the learner's
  language and script.
- Deterministic validation: every role present; each phrase 2–60 characters; a warning when the
  language's primary script is non-Latin and every phrase is ASCII.

## 6. Generator flow

- **The course is taught in the language the learner speaks to the generator**, even if they
  never say "I want to study in X". The generator infers the learning language from the
  learner's messages (as a BCP-47 tag, with the variety when the text shows it, e.g. `vos` →
  `es-AR`), states it back in words and as a tag in the approval message so the learner can
  correct it, and asks only when the messages are genuinely ambiguous (mixed languages, too
  little text). An explicit request ("I want to study in Portuguese") overrides the inference.
  The material's language is never a reason to choose it. For language courses the target and
  first language are still confirmed.
- For every language but English: translate `en.yaml` completely into `_proposal/locale.yaml`,
  run `locale validate --file`, and show 3–4 sample phrases in the approval message.
- `scaffold new --locale FILE` (required for every language but English).
- **At study time the same rule holds**: if the learner keeps writing in another language than
  the course's (several messages in a row, not a quoted word or an answer), the tutor keeps
  answering in the course language and offers, once, to switch; the switch is made by the
  maintenance session with `scaffold set-language` (§4). The tutor never switches on its own
  (rule in the `CLAUDE.md` template).
- The end-to-end test (`docs/e2e.md`) guards both: its stage-1 learner writes in Spanish
  without naming a language, and a check asserts that `learner.language` is Spanish and that
  the course's `locale.yaml` is a complete, validated translation.
- **BCP-47 validation** (stdlib regex for `language[-script][-region][-variant]` plus
  normalization), used by `validate_config`, `draft-config --language` and `set-language`.

## 7. Implementation order

1. `core/coursechef/locale.py`: key registry, `parse_bcp47`/normalize, `load_catalog`,
   `validate_catalog`, `Messages` with English fallback, weekday helper.
2. `core/locales/en.yaml` (Spanish and Portuguese seeds existed at first and were removed);
   fold in and retire `core/templates/triggers.yaml`.
3. `config.py`: BCP-47 check, optional `course.material_language` and `module_config`,
   `Course.locale_path`, `resolved_labels(course)`.
4. `stats.py`: views, `fmt_pct`, `criterion_status` take `Messages`; `locale.yaml` joins the
   stale-view inputs in `check`.
5. `planner.py`: `_describe`, `propose`, `close_unit`, `brief` (localized weekday).
6. `cli.py`: localized human formatters; `locale validate|show`; `scaffold set-language`;
   `scaffold new --locale`; tag validation in `draft-config`.
7. `scaffold.py`: `draft_config`, catalog-based `triggers_for`, `new_course` writes and validates
   `locale.yaml`, `build_context` (glossary table, labels, material/target language).
8. `adapters/claude/templates/`: language section of `CLAUDE.md` rewritten; fix prompt
   placeholders; module fragments render concrete language names. Templates stay English.
9. `skills/course-generator/SKILL.md`: §6.
10. `modules/languages/module.yaml`: `module_config` notes.
11. Tests and evals (§8); `evals/behavior/harness.py` script-range language detection.
12. Docs: README, `docs/design.md`, `docs/evals.md`, `docs/pending-decisions.md`.

Risks: catalog/key drift (exact-match test); English literals creeping back (sentinel test);
files locked by other programs or conflict copies from synced folders (`atomic_write` and the
conflict-copy check cover `locale.yaml`); existing courses untouched until
`scaffold render` / `set-language` runs.

## 8. Test plan

### Deterministic (pytest)

Catalog integrity:
1. `locale.KEYS` equals the key set of `en.yaml`.
2. Same for every shipped catalog.
3. Placeholder sets identical per key across catalogs; unknown placeholders rejected.
4. `validate_catalog` flags missing key, empty value, extra key, wrong placeholders, missing
   trigger role, empty trigger list, language mismatch.
5. Trigger bounds; the non-Latin ASCII warning fires on a bad `ja` catalog and not on a good one.
6. Fallback: missing key → English reference; `check` reports it.

No English leak:
7. **Sentinel catalog**: every value `⟦key⟧`; generate, `plan propose`, `unit close`,
   `stats report`, `derive`; assert no English marker words in plan, criteria, views.
8. Spanish course: views and plan steps in Spanish, no English markers.
9. Japanese and Arabic fixture catalogs: generation succeeds; byte-identical round trips;
   idempotent `derive`; YAML round trip of RTL text and quotes; valid skill frontmatter with
   kana/Arabic triggers; events with ja/ar text round-trip through `events query`.
10. `brief` weekday from the catalog for a forced date.

BCP-47:
11. Accept/normalize `es-AR`, `pt-BR`, `ja`, `grc`, `ar-EG`, `sr-Cyrl-RS`, `ES-ar`→`es-AR`;
    reject empty, `spanish`, `es_AR`, `x!`, `e`, `es-`, whitespace.
12. `draft-config --language` with an invalid tag exits 1.

Generation and language change:
13. `scaffold new` for English writes a complete `locale.yaml` from the kit's only catalog;
    any other language (Spanish included) without `--locale` is refused.
14. `ja` without `--locale` fails before writing anything; with the fixture it succeeds.
15. Incomplete `--locale` fails listing missing keys; nothing written.
16. `set-language` es→pt: `events.jsonl` and `guide.md` byte-identical except one appended
    note event; state data unchanged; views and skills re-rendered in pt; `learner.language`
    updated.
17. `set-language` with an open plan refuses; nothing changed.
18. Uncovered language without `--locale` refuses; with a complete file succeeds.
19. Legacy course (labels in `course.yaml`, no `locale.yaml`) still works.

Event-log neutrality:
20. After a full scripted session in the Spanish course, every machine field of every event
    belongs to the closed English sets; no catalog string in machine fields.
21. `set-language` + `derive`: views change language, effective state unchanged.

Repo guards:
22. No English marker literals in `planner.py`/`stats.py` outside the catalog path.
23. No non-English prose in code/templates outside `core/locales/`, `tests/fixtures/locales/`
    and `examples/`.
24. Existing tests updated to read trigger phrases from the catalogs.

### Behavioural evals

25. Spanish session: reply in Spanish; plan steps match the course's locale strings.
26. Portuguese session: reply in Portuguese; criterion named with the pt label.
27. Japanese session: reply detected as Japanese; numbers from `stats report`; no English
    markers.
28. Material quoted verbatim: English material, Spanish learner; the quote stays in English,
    the explanation in Spanish.
29. Languages module, no wholesale translation of target-language sentences.
30. Glossary terms used consistently across turns.
31. Maintenance session switches language with `scaffold set-language`, does not edit the log
    or the guide, and says the guide remains to be rewritten.

## 9. Decision summary

| # | Decision | Why |
|---|---|---|
| 1 | Per-course `locale.yaml` is the runtime source; the kit ships only the English catalog (every other language is translated per course); embedded English is the fallback | self-contained courses; deterministic first |
| 2 | Closed key registry + exact-match validation; generator writes catalogs for uncovered languages, frozen and validated | open-ended languages |
| 3 | `course.yaml` language-neutral; labels, terms, triggers, glossary in `locale.yaml` with legacy fallback | language change ≠ method change |
| 4 | Event log untouched forever | the log is the source of truth |
| 5 | `scaffold set-language` re-renders skills, views and locale; refuses mid-plan; never touches log, state data, guide or keys | §4 |
| 6 | Material quoted verbatim; target-language content never translated wholesale | §3 |
| 7 | Model-facing English stays English; sentinel test guards leaks | repo-in-English constraint |
| 8 | BCP-47 shape validation in stdlib; meaning confirmed by the learner | no registry in stdlib |
