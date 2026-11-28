# coursechef

Turns a folder of course material into a course you can study with an AI assistant, one
session at a time, with the assistant acting as a study companion that knows what comes next,
corrects one exercise at a time, tracks every error and keeps an honest record.

It works for any subject: textbooks in PDF (scanned or not), lecture notes and problem sets
with solutions, downloaded video courses with subtitles, language courses with audio. Today it
targets Claude Code; the core is assistant-neutral so that other assistants can be added.

## How it works

1. You have a folder with the material of a course.
2. You run the **generator** skill. It inventories the material, detects what kind it is,
   checks what is installed, and proposes a study method and an index of units. **You approve
   the method** before anything else happens.
3. It generates the course in **another folder**: the method guide, the unit index, the
   progress data, the tools, the assistant's instructions and all the study skills. The
   material itself is not copied or modified.
4. You open the assistant in that folder whenever you want to study and say what you would
   naturally say ("what's on today"). A separate maintenance session fixes the system when
   something is wrong; study sessions never do.

## You choose the language you learn in

The kit itself is written in English, but **the learner chooses the language they study in**,
and it can be any language. It is independent of the material's language: an English textbook
can be studied in Japanese, a Portuguese course in Spanish.

- **How you choose it.** Just talk to the generator in the language you want to learn in: the
  course is taught in the language you write in, even if you never name it. The generator
  states it back in words before generating ("you will study in Brazilian Portuguese, `pt-BR`;
  tell me if you prefer another language") and asks only if your messages mix languages. Saying
  "I want to study in X" always wins. It is stored as a BCP-47 tag in `course.yaml`
  (`learner.language`: `es-AR`, `pt-BR`, `ja`, `ar-EG`, `sr-Cyrl-RS`…).
- **What changes.** Everything you read is in that language: the assistant's explanations and
  corrections, and also the plan of the day, criterion names, progress details, weekdays and
  the readable files under `progress/`, which come from the course's `locale.yaml` (scripts
  write them, the assistant does not improvise them). Quotes from the material stay in the
  material's own language.
- **Every language goes the same way.** The kit ships only the English catalog
  (`core/locales/en.yaml`). For any other language, Spanish included, the generator translates
  it once for your course, the kit validates the translation (nothing missing, placeholders
  intact) and you see a few sample sentences before you approve.
- **Changing it later.** Ask the course's maintenance session (see "Maintenance"). It runs
  `study.py scaffold set-language --dest <course> --language <tag>` from the kit, which rewrites
  the course's strings and skills and keeps your whole record (log, scores, cards, position)
  untouched. The method guide stays in the old language until you approve rewriting it.

## Design in one paragraph

Everything that can be done deterministically is done by a script: state, logging, scores,
scheduling, lookups. The assistant spends judgment only on teaching. The learner's record is
an append-only event log from which every number and every readable view is computed. The
method (protocol, criteria, error types, intervals) is data in one configuration file, approved
by the learner. Python is the only runtime and nothing beyond a handful of pip packages is ever
installed. Why, in detail: [`docs/design.md`](docs/design.md) and
[`docs/principles.md`](docs/principles.md).

## Requirements

- Python 3.9 or newer.
- Claude Code, to use the generator and to study.
- Python packages, by what you use. `study.py doctor` tells you exactly what is missing and
  `study.py setup` installs it into one shared environment (`~/.coursechef/venv`):

| What you use | Extra | Packages | System software |
| --- | --- | --- | --- |
| Any course | `core` | pyyaml | none |
| Material in PDF | `pdf` | pypdf, pypdfium2, pillow | none (no poppler needed) |
| `languages` module: listening practice | `audio` | miniaudio | none (falls back to the system player) |
| `languages` module: synthesised speech, speech recognition | `speech` (optional, not built in yet) | edge-tts, faster-whisper | none |
| `stem` module | — | — | none |
| `video` module | — | — | the system's video player |
| Developing the kit | `dev` | pytest | none |

No Node, no browser plugins, no MCP servers, no media player to install: audio plays in the web
browser with its own controls (segments, numbered lists, a confirmation that it started) and
PDF pages open there too (`study.py media play|pdf`, [`docs/media.md`](docs/media.md)).

## Getting started

You work with **three folders**, and nothing is copied between them:

1. **the kit**: this repository, cloned or unpacked once anywhere and left where it is;
2. **your material**: the folder with the course material, which is only read, never changed;
3. **a new, empty course folder**: where the course is generated. It must not be inside the
   other two.

Below, `/path/to/coursechef`, `/path/to/my-material` and `/path/to/my-new-course` stand for those
three folders (on Windows, `D:\coursechef` and so on).

**1. Install once.** From the kit folder:

```
python core/study.py doctor --extras pdf          # what is missing?
python core/study.py setup --extras pdf           # installs it
```

Add `,audio` for courses with recordings (for example `--extras pdf,audio`). `doctor` names
exactly what is missing and prints the one `setup` command that fixes it. `setup` creates a
single Python environment shared by every course, in `~/.coursechef/venv` (`COURSECHEF_VENV`
chooses another place), and every `study.py` command uses it by itself: nothing to activate. It
installs only pip packages: no system programs, no Node, no browser plugins. To uninstall,
delete that folder (and the kit folder).

**2. Make the generator available in Claude Code**, in one of two ways:

- For one session: start Claude Code from any folder with
  `claude --plugin-dir "/path/to/coursechef"`.
- Permanently: the kit is also a plugin marketplace of its own. In a Claude Code session, run
  `/plugin marketplace add /path/to/coursechef`, then `/plugin install coursechef@coursechef`.
  The generator's short description is then loaded in every session. Add it from your clone
  of the kit, as shown: Claude Code then reads it in place, and the courses you generate record
  that folder as the kit. Adding the marketplace from the remote repository instead
  (`/plugin install coursechef --marketplace <owner>/<repo>`) installs a cached copy that is
  replaced on every plugin update; courses generated that way should be pointed at your clone
  afterwards with `scaffold set-kit` (step 5).

**3. Generate the course.** In that session, write in the language you want to learn in, for
example:

> Generate a course from `/path/to/my-material` into `/path/to/my-new-course`.

The generator (`skills/course-generator`) will:

1. ask for what it does not know: who the learner is (what they already know, goal, time per
   session); the language they learn in is the one they write in (stated back for
   correction, asked only if unclear);
2. check dependencies and offer the one command that installs what is missing;
3. inventory the material: file kinds, probable answer keys, which PDFs are scans or OCR, the
   material type and the modules that fit (`languages`, `stem`, `video`);
4. draft the unit index, a full configuration and the learner-language strings, and write the
   method guide in the language you chose, with a few sample sentences;
5. **stop and ask for your approval**, explaining the method in plain language. Nothing is
   written into the course folder before you approve (the proposal waits in its `_proposal/`
   subfolder), and the material is never modified;
6. generate the course, validate it, and extract only the first unit (later units are
   extracted when you reach them);
7. tell you how to start studying and how to open the maintenance session.

**4. Study.** Open Claude Code **in the course folder**, with no plugin needed:

```
cd /path/to/my-new-course
claude
```

and say "what's on today" (in your language). The course carries its own copy of the tools
under `tools/`, so it keeps working even if the kit moves.

**5. Maintenance and updates.** Problems are fixed in a second session opened in the course
folder, following `.claude/prompts/<course-id>-fix.md` (see "Maintenance"). After updating the
kit (`git pull` in the kit folder), bring a course up to date from the kit folder with:

```
python core/study.py scaffold upgrade-tools --dest /path/to/my-new-course   # refresh its tools
python core/study.py scaffold render --dest /path/to/my-new-course          # re-render its skills
```

Neither touches the progress data, the guide or the index. The course records where the kit is
(`kit_root` in its `course.yaml`), because maintenance needs the kit's templates;
`python tools/study.py doctor` inside the course says whether it is still there. If you moved
the kit, record the new place with
`python core/study.py scaffold set-kit --dest /path/to/my-new-course --kit /path/to/coursechef`.

The same generation by hand, without an assistant, on the bundled example:

```
python core/study.py inventory scan examples/mini-course/material --no-probe
python core/study.py scaffold new --config examples/mini-course/proposal/course.yaml --guide examples/mini-course/proposal/guide.md --index examples/mini-course/proposal/units.yaml --locale examples/mini-course/proposal/locale.yaml --dest <an empty folder>
```

## What a generated course contains

```
<course>/
  CLAUDE.md                     instructions for the assistant (rules, criteria, file map)
  course.yaml                   the course and the learner: language, method, criteria, error types
  locale.yaml                   everything the tools say to the learner, in the learning language
  guide.md                      the method guide you approved
  sources/units.yaml            index of units, sections, pages, resources
  sources/units/<id>/           extracted text and exercises (no answers), one unit at a time
  keys/<id>/                    answer keys, kept apart so they are never shown early
  progress/events.jsonl         the record: one line per item, card, review, note
  progress/state.yaml           where you are and today's plan
  progress/*.md                 readable views (journal, cards, errors, questions), generated
  tools/                        the study tools; the course works without this repository
  .claude/skills/<id>-*/        session, grader, tutor, progress, special-lesson, prepare, fix
  .claude/prompts/<id>-fix.md   how to start the maintenance session
  .claude/fix/                  incident inbox and maintenance history
```

## What a study session looks like

Open Claude Code **in the course folder** and say what you want, in your language ("what's on
today"). Then:

1. The session skill reads your position and proposes **the plan of the day**: the cards that
   are due, then the next steps of the unit, sized to your session length. The plan is computed
   by the tool and stored, so you can stop at any point and resume later exactly there.
2. It walks you through each step with a self-contained prompt: what to do, with which file and
   page or time range, for how long, and what to bring back. Some steps you do alone (reading,
   listening); others happen in the chat.
3. The grader gives exercises **one at a time**, shows no answer before yours, corrects each
   item with the reason and an error type, logs every item, and turns failures into review
   cards spaced over 1, 3, 7 and 21 days.
   The correction comes first, item by item and in a teacher's voice (what you got right,
   the error and why, what to look at next); the record is written right after it.
4. If you are stuck, the tutor helps from least to most: a question, a hint, a simpler
   version, the explanation, and only then the answer.
5. When the same kind of error keeps coming back, a session becomes a **special lesson** built
   from your own errors, with a mini-test before and after.
6. A unit closes when its criteria are met (for example "closed exercises at least 90 %"),
   checked by the tool, never by impression.
7. Closing the session stores the next one and reports any problem to the maintenance session.
   When today's plan was completed and nothing stands in the way (nothing due, no retry pending,
   today's results at or above the first criterion), the closing message ends with one line
   offering to do the next session today. The tool decides that, not the assistant; a second
   session the same day gets its own plan.

Other things you can say: "how am I doing" (progress against the criteria),
"cards", "I have 15 minutes", "let's close the session".

## Maintenance

Study sessions never repair the system. They file incidents. To process them, open a second
session in the course folder, rename it `<course-id>-fix` and follow
`.claude/prompts/<course-id>-fix.md`. Method changes always need your approval. Fixes that
belong to the kit are made here, with a test, and reach a course with:

```
python core/study.py scaffold upgrade-tools --dest <course>     # refresh the course's tools
python core/study.py scaffold render --dest <course>            # re-render its skills and instructions
```

Neither command touches the progress data, the guide or the index. To change the learning
language: `python core/study.py scaffold set-language --dest <course> --language <tag>` (add
`--dry-run` first to see what it needs; `--locale FILE` with the translation for any language but English).

## Repository layout

```
core/                 assistant-neutral core
  study.py            (entry point of the tools; copied into each course under tools/)
  coursechef/           state, events, stats, cards, planner, units, inventory, pdf, subs, audio, deps, scaffold, locale
  locales/            en.yaml: the English reference catalog (other languages are translated per course)
  schemas/            the data model, documented
  templates/          guide skeleton, data-folder READMEs
modules/              optional domain modules: languages, stem, video
adapters/claude/      Claude Code layer: instruction and skill templates, renderer
adapters/antigravity/ placeholder with the adapter contract
skills/               the generator skill (this folder is also a Claude Code plugin)
examples/mini-course/ tiny generic example; also the test and eval fixture
tests/                deterministic tests (pytest)
evals/                behavioural evals: scripted sessions (behavior/) and plugin evals (plugin/)
docs/                 design.md, principles.md, multilingual.md, evals.md, pending-decisions.md,
                      media.md
```

## Tests and evals

```
python -m pytest                                          # always: free, about a minute
python evals/behavior/run.py --dry-run                    # cases valid, fixtures build; no model
python evals/behavior/run.py --tag smoke --model sonnet   # on demand: calls the model (about $0.40)
python evals/behavior/run.py --max-cost-usd 3             # all behaviour cases
claude plugin eval . --threshold 0.8 --no-publish         # generator skill, with Claude Code's eval runner
python evals/e2e/run.py --dry-run --stage all            # end-to-end test: inputs valid, fixtures built; no model
python evals/e2e/run.py --stage all                      # on demand: unattended generation + simulated learners (up to $12)
```

The deterministic tests cover the scripts, the generated course tree and the design principles
(for example: every command a skill mentions must exist). The behavioural evals run scripted
learner turns against the real skills and assert on tool calls and on the course's data: the
key is not shown before the answer, exercises come one at a time, one event per item, hints
before explanations, a study session never repairs the system, the learner's language is used
(also Japanese and other scripts), material is quoted verbatim, the language can be changed
without touching the record.

**When you add a feature or fix a bug, add its check**: a pytest test if a script can catch it,
a behaviour case if only the model's conduct shows it. Every maintenance-history entry names
its regression check. The how-to, with a case template, is in
[`docs/evals.md`](docs/evals.md).

## Status

Version 0.1.0. One adapter (Claude Code). Open questions and their current defaults:
[`docs/pending-decisions.md`](docs/pending-decisions.md).

## License

The kit is licensed under the [Mozilla Public License 2.0](LICENSE). The example in
`examples/statistics-openstax/` keeps its own licence, CC BY 4.0, as stated in its
[`ATTRIBUTION.md`](examples/statistics-openstax/ATTRIBUTION.md). A course you generate from
your own material is yours: the licence of the kit does not extend to your material or to the
course made from it.
