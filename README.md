# coursechef

Turns a folder of course material into a course you can study with an AI assistant, one
session at a time, with the assistant acting as a study companion that knows what comes next,
corrects one exercise at a time, tracks every error and keeps an honest record.

It works for any subject: textbooks in PDF (scanned or not), lecture notes and problem sets
with solutions, downloaded video courses with subtitles, language courses with audio. Today it
targets Claude Code; the core is assistant-neutral so that other assistants can be added.

## How it works

You only need **Claude Code**. You never open a terminal or type a command: you tell Claude what
you want, in your own words and language, and Claude does the rest, asking before it installs
anything.

1. You have a folder with the material of a course.
2. You ask Claude to make a course from it. It looks at the material, works out what kind it
   is, and proposes a study method and an index of units. **You approve the method** before
   anything else happens.
3. It generates the course in the folder you choose: the method guide, the unit index, the
   progress data, the tools, the assistant's instructions and all the study skills. The
   material itself is not copied or modified.
4. Whenever you want to study, you open Claude Code in the course folder and say what you would
   naturally say ("what's on today"). Fixes and updates happen in a separate maintenance
   conversation; study sessions never repair the system.

## You choose the language you learn in

The kit itself is written in English, but **you choose the language you study in**, and it can
be any language. It is independent of the material's language: an English textbook can be
studied in Japanese, a Portuguese course in Spanish.

- **How you choose it.** Just write to Claude in the language you want to learn in: the course is
  taught in the language you write in, even if you never name it. Before generating, Claude
  states it back in words ("you will study in Brazilian Portuguese; tell me if you prefer
  another language") and asks only if your messages mix languages. Saying "I want to study in
  X" always wins.
- **What changes.** Everything you read is in that language: explanations and corrections, the
  plan of the day, the names of the criteria, your progress. Quotes from the material stay in
  the material's own language.
- **Every language goes the same way.** The kit ships only English; for any other language,
  Spanish included, Claude translates the course's wording once, the kit checks the translation,
  and you see a few sample sentences before you approve.
- **Changing it later.** Say so in the maintenance conversation ("I want to study in English").
  Your whole record (log, scores, cards, position) is kept; only the wording changes. The method
  guide is rewritten only if you approve it.

## Getting started

1. **Get the kit.** Download this repository (on its page: Code, then Download ZIP) and unpack
   it anywhere, or ask Claude to download it for you into a folder you name. Leave it where it
   is: your courses remember where it is.
2. **Install the course generator.** Open Claude Code in the kit folder and say:

   > Install the coursechef plugin from this folder (its README says how).

   Then close and reopen Claude Code. The generator is now available in every conversation.
3. **Make a course.** In any conversation, in the language you want to learn in, say for example:

   > Generate a course from the material in the Statistics folder on my desktop, into a new
   > folder called Statistics course next to it.

   Name any folder you like for the course, or let Claude propose one. Claude asks what it
   needs to know about you (what you already know, your goal, how long you study per session).
   If uv, the one small free program the course's tools run on, is missing, Claude asks for
   your permission and installs it itself. Then it proposes the method and **waits for your
   approval**; nothing is generated before you say yes. Finally it prepares the first unit
   (later units are prepared when you reach them).
4. **Study.** Open Claude Code **in the course folder** and say "what's on today" (in your
   language). The course carries its own copy of the tools, so it keeps working even if the kit
   moves.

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

## Maintenance and changes

Study sessions never repair the system: when something goes wrong they report it and carry on.
Repairs and changes happen in a **maintenance conversation**: open Claude Code in the course
folder, say "this is the maintenance session" (in your language), and then ask in your own
words. For example:

- "Process the reported problems." Claude reads what the study sessions reported, proposes
  fixes, and asks you before any change to the method.
- "Update this course's tools." After a new version of the kit, Claude updates the kit (with
  your permission), then brings the course's tools and skills up to date. Your progress, guide
  and index are not touched.
- "I want to study in English." The course switches language and keeps your whole record.
- "I moved the kit to my Tools folder." Claude records the new place, so maintenance and
  updates keep working, and re-installs the generator from there.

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

## Design in one paragraph

Everything that can be done deterministically is done by a script: state, logging, scores,
scheduling, lookups. The assistant spends judgment only on teaching. The learner's record is
an append-only event log from which every number and every readable view is computed. The
method (protocol, criteria, error types, intervals) is data in one configuration file, approved
by the learner. The only thing ever installed is uv, a small program that fetches Python and
the few packages the tools need by itself. Why, in detail: [`docs/design.md`](docs/design.md)
and [`docs/principles.md`](docs/principles.md).

## For developers and contributors

Everything below is what Claude runs on your behalf, written out for people who work on the
kit or prefer the command line.

### Requirements

- uv, the only thing to install (the generator installs it when missing, after asking:
  [`skills/course-generator/python-setup.md`](skills/course-generator/python-setup.md),
  decision in [`docs/pending-decisions.md`](docs/pending-decisions.md) §13). It fetches Python
  3.12 when the machine has none. If uv cannot be installed, generation stops; there is no
  fallback.
- Claude Code, to use the generator and to study.
- Python packages, by what you use. Each `study.py` declares its own in a PEP 723 header and uv
  resolves them per run from its cache; nothing is installed into the course folder or a shared
  environment. `study.py doctor` reports what is missing. To uninstall, delete the kit folder
  (and, if you want the space back, uv's cache, `uv cache dir`, plus `~/.coursechef/models`,
  the only place anything is kept outside the kit: the voice and speech-recognition models a
  `languages` course downloads on demand, up to about 2 GB).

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

### By hand

Install uv once (see [uv's documentation](https://docs.astral.sh/uv/getting-started/installation/)),
then run everything from the kit folder; the first run fetches Python and the packages:

```
uv run --script core/study.py doctor              # is everything ready?
```

The generator as a plugin: `claude --plugin-dir "/path/to/coursechef"` for one session, or
permanently `claude plugin marketplace add "/path/to/coursechef"` and then
`claude plugin install coursechef@coursechef` (inside a session: `/plugin marketplace add ...`,
`/plugin install coursechef@coursechef`). Add it from your clone of the kit: Claude Code reads it
in place and generated courses record that folder as the kit. A marketplace added from the
remote repository installs a cached copy replaced on every update; point courses generated that
way at your clone with `scaffold set-kit`.

Generation without an assistant, on the bundled example:

```
uv run --script core/study.py inventory scan examples/mini-course/material --no-probe
uv run --script core/study.py scaffold new --config examples/mini-course/proposal/course.yaml --guide examples/mini-course/proposal/guide.md --index examples/mini-course/proposal/units.yaml --locale examples/mini-course/proposal/locale.yaml --dest <an empty folder>
```

Maintenance commands, run from the kit (none touches the progress data, the guide or the index):

```
uv run --script core/study.py scaffold upgrade-tools --dest <course>     # refresh the course's tools
uv run --script core/study.py scaffold render --dest <course>            # re-render its skills and instructions
uv run --script core/study.py scaffold set-language --dest <course> --language <tag> --dry-run   # then without --dry-run
uv run --script core/study.py scaffold set-kit --dest <course> --kit <the kit>                   # the kit moved
```

`set-language` needs `--locale FILE` with the translation for any language but English. A
course records where the kit is (`kit_root` in its `course.yaml`); `uv run --script tools/study.py doctor`
inside the course says whether it is still there.

### Repository layout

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

### Tests and evals

```
uv run --extra dev --extra pdf --extra audio -m pytest    # always: free, about a minute
uv run --script evals/behavior/run.py --dry-run                    # cases valid, fixtures build; no model
uv run --script evals/behavior/run.py --tag smoke --model sonnet   # on demand: calls the model (about $0.40)
uv run --script evals/behavior/run.py --max-cost-usd 3             # all behaviour cases
claude plugin eval . --threshold 0.8 --no-publish         # generator skill, with Claude Code's eval runner
uv run --script evals/e2e/run.py --dry-run --stage all            # end-to-end test: inputs valid, fixtures built; no model
uv run --script evals/e2e/run.py --stage all                      # on demand: unattended generation + simulated learners (up to $12)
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
