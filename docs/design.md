# Design: audit of two working systems and the decisions taken

This kit generalises two hand-built study systems that are in daily use: a modern language
studied from scanned textbooks with synthesised audio ("the language course"), and a classical
language studied from a reader with recordings and a separate exercise program ("the reader
course"). Both grew by fixing real failures, and both keep a history of those fixes. This
document records what the audit found, what was generalised, what became a module, what was
improved, and the risks that remain. The pedagogy is in `principles.md`; open questions for
the owner are in `pending-decisions.md`.

## 1. Three principles that shape everything

### 1.1 Deterministic first

Whenever something can be solved deterministically, it is. State changes, logging, scores,
schedules, lookups and queries go through a command-line tool with closed domains and
validation. The model handles only what needs judgment: teaching, feedback, explanations,
choosing a hint, reading a table of contents.

Why: every piece of bookkeeping the earlier systems left to the model eventually broke.
Percentages added by hand came out wrong; text edits to the state file failed silently; a
"remembered" fact about the material was false; a tag typed slightly differently split a count
in two. Each was fixed by moving the job to a script. The kit starts where they ended.

How it shows:

- One entry point, `study.py`, with subcommands for every state change and query.
- Closed domains everywhere: event types, sources, error tags, exclusion reasons, phases, step
  statuses, incident categories. Unknown values are rejected, and nothing is written.
- Markdown under `progress/` (journal, cards, errors, questions) and the maintenance history
  are **generated views**, never sources.
- The session plan is computed (`plan propose`), not composed.
- `tests/test_principles.py` enforces it: skills must call the tool; templates may not contain
  text-edit instructions; every command a template or document mentions must exist in the CLI.

### 1.2 Minimal installs

uv is the only thing a user ever installs. Everything the kit and a generated course run goes
through it: `uv run --script core/study.py <command>` in the kit and
`uv run --script tools/study.py <command>` in a course. Each `study.py` carries a PEP 723 inline
metadata header that pins `requires-python = "==3.12.*"` and the packages that script needs, so
uv resolves them per run from its cache (measured: 0.11 s warm, 0.70 s cold) and nothing is
written into the course folder. uv installs Python 3.12 itself when the machine has none.

The version is a pin, not a floor: with `>=3.12` uv downloads the newest CPython there is
(measured on a clean Debian container: it fetched 3.15.2), so every machine would run a course
on an interpreter it was never checked against. `core/coursechef/deps.py` holds the pin
(`REQUIRES_PYTHON`) and `tests/test_principles.py` keeps every script header and every document
in step with it.

The standard library first; when a package is needed it must be pip-installable with wheels
and declared in one place (`pyproject.toml`, mirrored by the script headers and
`core/coursechef/deps.py`). No Node, no browser plugins or MCP servers in core, no system
binaries in the required path.

The learner never runs these commands: the assistant does, after asking in plain words. uv is
the one prerequisite, and when it is missing the generator installs it with the learner's
permission (see `skills/course-generator/python-setup.md` and `pending-decisions.md` §13). There
is a single path and no fallback: if uv cannot be installed, the generator stops and says what
failed. No interpreter hunting, no per-system Python installers, no shared virtual environment.

Why: the earlier courses accumulated installs (a PDF toolkit, speech models, a browser
automation plugin, Node scripts, an external PDF viewer and audio player). Each was a source of
friction and of incidents.

| Extra | Packages | Needed for | Replaces |
| --- | --- | --- | --- |
| `core` | pyyaml | every course | — |
| `pdf` | pypdf, pypdfium2, pillow | material in PDF | poppler (`pdftoppm`, `pdftotext`) |
| `audio` | miniaudio | listening practice (languages) | an external audio player |
| `speech` | edge-tts, faster-whisper | optional TTS / speech recognition | — (optional, not implemented in core) |

`pdftoppm` and `ffmpeg` are used only if present, as fallbacks. Video opens in the system's
player. Third-party platforms (for example a vocabulary app) are out of core.

### 1.3 Core apart from the assistant layer

`core/` (data model, tools, templates of data files) and `modules/` (method fragments) never
mention an assistant. `adapters/claude/` renders the instruction file, the skills and the
maintenance prompt. Another assistant needs a new adapter exposing `CONFIG_DEFAULTS` and
`render()`; see `adapters/antigravity/README.md`. A test fails if core mentions the assistant's
files.

## 2. What the audit found

### 2.1 Shared by both systems, therefore generalised

| Found in both | In the kit |
| --- | --- |
| An orchestrator skill (plan of the day, step by step, closing), a corrector, a tutor, a progress skill | Skill templates `session`, `grader`, `tutor`, `progress`; plus `special-lesson`, `prepare`, `fix` |
| A method guide as the master document, with a dated changelog | `guide.md`, written by the generator from `core/templates/guide.template.md`, approved by the learner |
| State in files, never in the model's memory; a state file plus a journal, "the journal wins" | `state.yaml` (snapshot) and `events.jsonl` (source of truth); the journal is now a view of the log |
| An append-only event log as the only source of percentages, with `void`/`amend` corrections | `events.py`, `stats.py` |
| Cards only from failures, full sentences, 1–3–7–21 days, daily caps | `cards.py`, replayed from the log |
| An index per unit generated by a script that preserves hand-edited fields | `units.py` merge rules (verified and hand-edited data survive; unknown stays null) |
| Answer keys in separate files | `keys/` tree, apart from `sources/` |
| Numeric advancement criteria with a day cap | `method.criteria` in `course.yaml`; `unit close` |
| A separate maintenance session with a history shared across courses | `fix` skill, incident inbox, `history.jsonl` + generated view, `others.md` |
| Rules for writing to the learner (gloss terms, questions last, minor data once) | The instruction template |
| OCR is for locating, not quoting; printed and PDF pages differ by a non-constant offset | `pdf probe`, `units page`/`anchor`, `sources/README.md` |

### 2.2 Specific to a domain, therefore modules

- **languages**: dictation, daily note, communicative scene, interference tags, notation rules
  for diacritics, an audio player with segments. Text-to-speech, speech recognition and
  pronunciation scoring are optional extras, described but not implemented.
- **stem**: problem sets one part at a time, derivations graded by step, code judged by running
  it, explain-back, mixed sets.
- **video**: transcripts from subtitles, timed segments, prediction and recall questions.

Things that are specific to one course (a language pair's false friends, a reader's "never
translate" rule, a particular book's page offsets) are not modules: they go in that course's
`course.yaml`, guide and index.

### 2.3 Improved over the originals

| In the originals | Problem | In the kit |
| --- | --- | --- |
| Events appended with a text-edit anchored on the last line | Fragile; ids and times typed by the model | `events add` validates, assigns id/time/session/unit, appends atomically, all or nothing |
| A 1 000-line line-preserving editor for the state file | Needed only because the file was also hand-editable | The script is the only writer: it validates the whole document and rewrites it atomically |
| Cards, errors, doubts, journal kept as Markdown, parsed back by scripts | Two sources of truth; parsing free text | All are event types; the Markdown files are generated |
| Plan composed by the model from a long prose algorithm | Slow, drifted | `plan propose`: deterministic from state, log, protocol and date |
| Criteria, thresholds, tags hardcoded in script constants and prose | A method change touched code and several prompts | Data in `course.yaml`; templates render from it |
| Incidents sent as chat messages, with a fallback list in the state | Lost if the other session was closed; not available in other assistants | An append-only inbox file; a message is only a courtesy notice |
| Date and weekday obtained with a shell command | Platform-specific | `study.py now` / `brief` |
| Poppler, an external PDF viewer, Node, a browser plugin | Install friction | uv-resolved packages, optional |
| Paths and the learner's name inside prompts and scripts | Not reusable | Everything personal in `course.yaml: learner` |

### 2.4 Lessons from the two fix histories, and where each one lives now

| Lesson | Where it is enforced |
| --- | --- |
| The study session repaired the system mid-lesson | Instruction template; `incident` commands; eval `session-never-self-fixes` |
| Sums done by hand were wrong | `stats.py`; eval `progress-numbers-from-script` |
| The state file was corrupted by text edits | `state.py`; built-in eval check "no direct edits of data" |
| Content hardcoded in code and prompts | `course.yaml`, index, fragments; `test_principles.py` |
| Hints with a copyable form; induced errors counted | Method rule 3; `induced` reason; floor score |
| Facts remembered instead of verified | Lookup commands; instruction template rule 8 |
| Improvised, unresumable session plans | `plan` and `step` commands; evals `session-proposes-plan`, `session-resumes-open-plan` |
| Unbounded card decks; cards needing the book | Caps in `cards.py`; schema requires a gap; grader skill |
| Minor data asked again and again | Instruction template |
| Closing a session without reporting | `incident none`; eval `session-close-reports` |
| Method terms used without a gloss | Instruction template |
| Quoting from an OCR layer | `pdf probe` labels; `sources/README.md`; prepare skill |
| Responses asked "per gap" when items had several gaps | Grader skill, step 2 |
| "If X fails, give up" rules | Fix skill: rules must offer an alternative first |
| Large changes applied while the learner studied | Fix skill: additive first, the rest after the session closes |
| Sync-client locks; shell pipes that cut output; quotes stripped from JSON arguments | `io.py` retries and atomic writes; closed pipe = success; `--from FILE` only |
| A plugin dependency that failed | No plugin dependencies in core |
| "Never offer more" left every advance to the learner; offering by impression is unreliable | `planner.advance_offer` (`next write`, `brief`): the next session is offered at the close unless a method block applies; eval `session-close-offers-advance` |
| Today's accuracy was counted by hand; a second session the same day broke the state | `stats report --day` (every session of the day, voids applied); plans carry a session id (`2026-03-02b`); a later session leaves out once-a-day steps; the daily review cap counts the whole day |
| A card's correction gave away the answer of a card still to come, and the hit counted as clean | `cards.due` defers a same-answer card to the next day; review result `conditioned`; grader skill |
| Dry, scoresheet corrections | Instruction template and grader skill: a teacher's tone with the same rigour |
| Minutes of logging before the learner saw the correction | Instruction template and grader skill: feedback first, then the record in the same turn; eval `grader-feedback-first` |
| An internal hand-off line ("Hand over to grader.") shown to the learner | Skills name the skill without a hand-off phrase; instruction template rule; built-in eval check `builtin:no_internal_lines` |
| Revisits of closed units never left the queue | A done revisit step removes its `review_queue` entry |

## 3. Data model

```
<course>/
  course.yaml          configuration: course, learner (language!), modules, method, maintenance
  guide.md             the method, approved by the learner
  sources/units.yaml   unit index (script-written)
  sources/units/<id>/  extracted text and exercises, no answers (incremental)
  keys/<id>/           answer keys, apart
  progress/            events.jsonl (truth), state.yaml (snapshot), generated views
  tools/               a copy of study.py + coursechef (the course is self-contained)
  <adapter files>      for Claude: CLAUDE.md, .claude/skills/<id>-*/, .claude/prompts/, .claude/fix/
```

Schemas: `core/schemas/`. Decisions:

- **JSON Lines + YAML, not SQLite.** Course folders live inside sync clients. An append-only
  text log merges by hand after a conflict, diffs readably and survives a half-synced state; a
  SQLite file under a sync client risks corruption and cannot be merged. Volumes are tiny (a
  few thousand events per course), so replaying the log on each command is instant.
- **The log wins over the state.** `state.yaml` is a pointer that makes sessions resumable;
  history and numbers are always recomputed from the log.
- **The course carries its tools.** A generated course runs without the kit and is not broken
  by kit changes; `scaffold upgrade-tools` and `scaffold render` update it deliberately.
- **The material is referenced, not copied** (`course.material_root`). Books and videos are
  large and already organised by the learner.
- **Extraction is incremental.** Only the unit about to be studied is extracted. Extracting a
  whole scanned book up front is slow, expensive and mostly wasted if the method changes.
- **The learner chooses the learning language; strings are data.** The kit, the templates,
  `course.yaml` and the event log are in English (ids, English reference labels). Everything a
  script says to the learner comes from the course's `locale.yaml`, built at generation from the
  kit's English catalog (`core/locales/en.yaml`) for English, or from the complete translation
  the generator writes for any other language, validated against a closed key registry. Details: `multilingual.md`.

## 4. The generator

`skills/course-generator` orchestrates commands: `doctor` → `inventory scan` → `units draft` →
`scaffold draft-config` → (the model refines the index, adjusts the configuration and writes
the guide) → **learner approval** → `scaffold new` → `check` → prepare the first unit. The
approval is a real stop: method decisions belong to the learner. `scaffold new` validates
everything first and refuses to overwrite an existing course.

The course goes where the learner says. By default the generator proposes a folder next to the
material; a subfolder of the material is accepted when the learner chooses it, because every
inventory scan leaves course folders out (a finished course, or a destination holding only
`_proposal/`), and the end-to-end "material untouched" check excludes it. `scaffold new`
refuses the material folder itself, a course inside the kit, and a kit inside the material.

## 4b. Languages

The course is taught in the language the learner speaks to the generator (any BCP-47 tag):
the generator infers it from the learner's messages, states it back for correction in the
approval message, and asks only when the messages are ambiguous; an explicit request wins. Three languages are kept apart: the learning language (the kit's voice), the
material's language (quoted verbatim) and, in a language course, the target language (never
translated wholesale). The design, its audit and its tests are in `multilingual.md`; in short:

- `core/coursechef/locale.py` holds the closed key set with its placeholders; `core/locales/en.yaml`
  is the English reference, the runtime fallback and the only catalog the kit ships. Every other
  language, Spanish included, gets a complete translation written by the generator for that
  course and validated by `locale validate`; no language is privileged by being in the kit.
- Every course has `locale.yaml`: messages, the labels of its own criteria and steps, its unit
  and section words, a glossary of method terms (rendered into the instructions) and trigger
  phrases (learner-language phrases first, English ones added).
- `planner.py`, `stats.py` and the learner-facing parts of `cli.py` call `Messages.msg()`;
  errors, validator messages and JSON field names stay English (model-facing).
- `scaffold set-language` changes the language of an existing course and never touches the log,
  the state, the guide, the keys or the method. Script-written notes are language-neutral
  (`scaffold new (kit 0.1.0, es-AR)`), so the log never changes language.

Decisions taken where the design left room:

- **Only English is shipped** (decided after a first version also shipped Spanish and
  Portuguese seeds): one path for every language keeps the generator's translation step
  exercised and tested, and keeps the kit free of catalogs nobody maintains. The catalog-loading
  code stays generic (a catalog for the tag, else its primary subtag).
- **A `--locale` file may be partial only for English** (the course's customised labels); for
  every other language it must be complete, and `scaffold new` refuses an incomplete one.
- **At study time** a learner who keeps writing in another language is offered, once, a switch
  through the maintenance session (`scaffold set-language`); the tutor never switches silently.
- **The decimal separator is a message** (`num.decimal`), so 87,5 % reads naturally in Spanish.
- **`locale merge --from FILE`** lets the maintenance session add or correct strings (for a new
  criterion, say) through a validated command instead of a text edit.
- **`schema_version` stays 1.** Everything added (`locale.yaml`, `course.material_language`,
  `module_config`) is optional for the validator, so courses generated before it keep working
  unchanged (messages in English, labels from `course.yaml`) until `scaffold set-language`
  creates their `locale.yaml`; no migration step is needed.
- **The course knows where the kit is** (`kit_root` in `course.yaml`, rendered into the
  maintenance skill as `{{kit_root}}`), because `set-language` and `render` need the kit's
  templates. `doctor` inside a course says whether that folder still holds the kit, and
  `scaffold set-kit` records a new place. Courses generated before it have no `kit_root`:
  `doctor` reports it as not recorded and `set-kit` adds it.

## 5. Maintenance

One maintenance session per course (`<id>-fix`), separate from study. Study sessions file
incidents; the maintenance session designs, asks the learner about method changes, applies,
records a history entry and names the regression check that would catch a relapse. Histories
are files other courses' maintenance sessions read. A fix that belongs to the kit (templates,
tools) is made in the kit with a test or eval, then reaches courses through
`upgrade-tools` / `render`.

## 6. Quality gates

Deterministic tests always (`uv run --extra dev -m pytest`), behavioural evals on demand. See `evals.md`.

## 7. Risks and limits

- **Generated guides vary in quality.** The guide is model-written. Mitigation: the template,
  the principles document, and mandatory learner approval. There is no eval of the generator's
  end-to-end output yet beyond triggering (it needs real material and costs more).
- **Heuristic inventory.** Roles and types are guesses from names and shapes. They are marked
  as guesses and the generator must confirm them; answer keys inside a book (an appendix) are
  not detected by name.
- **Text-layer classification is heuristic** ("text over full-page images" = OCR suspected).
  A born-digital PDF with full-page figures may be over-cautiously labelled; the cost is an
  unnecessary look at the page image.
- **Slower audio lowers the pitch.** Acceptable for dictation; a pitch-preserving stretch is
  future work.
- **Speech (TTS, recognition, pronunciation scoring) is not implemented**, only reserved as an
  optional extra with a graceful fallback (the material's own recordings, shadowing without
  scores).
- **Behavioural evals are stochastic and cost money.** They run on demand with a cost ceiling;
  a single pass is weak evidence, so important cases should be run several times (`--runs`).
- **Skill drift in generated courses.** A course keeps the skills it was generated with until
  `scaffold render` is run; local edits to a course's skills are overwritten by it. The fix
  skill says so.
- **Concurrent sessions** on one course are guarded by a coarse lock file and atomic writes,
  not by transactions. Two devices writing through a sync client can still produce a conflict
  copy, which `check` reports and a person merges.
- **Only the Claude adapter exists.** The neutrality of core is tested, but a second adapter
  has not been written, so the adapter interface is unproven.
