# Open design questions

Each item has a default, so nothing here blocks using the kit. Each describes the situation,
the options with their consequences, and the current recommendation. Contributions that settle
one of them are welcome.

## 1. Names of the maintenance files

**Situation.** Every generated course keeps its maintenance files in its own folder
(`.claude/fix/` with the Claude adapter): an incident inbox, `history.jsonl` (the source),
`history.md` (a generated, readable view) and `others.md` (the other courses' maintenance
sessions this one knows and what it did with each of their improvements). The cross-course
protocol is defined entirely by the kit: the generated `fix` skill and the `others.md`
template. It needs no user-level configuration.

**Options.**
- A (current default): English file names, like the rest of the kit.
- B: let a course choose other names through `maintenance.history_file` and
  `maintenance.others_file` in `course.yaml` (already supported), for example to match an
  existing convention on the user's machine.

**Recommendation.** A; B stays available for people who already keep histories under other
names.

## 2. Where the learner profile lives

**Situation.** The generator asks who the learner is (name, learning language, background,
constraints) and stores it in each course's `course.yaml` under `learner:`. With several courses
for the same person, the same answers are asked each time.

**Options.**
- A (current default): per course only. Nothing outside the course folder; a course can be
  handed to someone else by editing one block.
- B: a user-level profile file (for example `~/.coursechef/learner.yaml`) that the generator
  reads as the default and copies into each course. Fewer questions; one more file outside the
  courses.

**Recommendation.** B is a small addition once people generate several courses.

## 3. Installing the generator: plugin or project folder (decided)

**Situation.** The generator skill needs the rest of the kit (templates, tools). Loading the
repository as a Claude Code plugin makes `course-generator` available. Copying only the skill
folder into a user-level skills folder does **not** work, because the skill would not find the
kit.

**Decision.** Both ways are offered. The README asks the assistant to do it: from a session
opened in the kit folder it runs `claude plugin marketplace add <the kit>` and `claude plugin
install coursechef@coursechef` (the learner can also type the `/plugin` equivalents), and
`claude --plugin-dir <the kit>` remains for one session. The marketplace is declared by the
repository itself (`.claude-plugin/marketplace.json`, with the kit at its root as the only
plugin). A permanent install loads the generator's description in every session (a small
constant context cost); `--plugin-dir` avoids it. `tests/test_packaging.py` checks that the
marketplace manifest is valid and points at the plugin.

## 4. The shared Python environment (voided)

Voided by the uv decision (§13): there is no shared environment any more. Each `study.py` carries
a PEP 723 header with its Python requirement and packages, and `uv run --script` resolves them
per run from uv's cache, so nothing is written into a course folder and `~/.coursechef/venv` and
`COURSECHEF_VENV` no longer exist.

## 5. Speech: text-to-speech, recognition, pronunciation scoring

**Situation.** The languages module includes dictation, listening and an audio player; speech
is only reserved as an optional extra (`speech`). Without it, dictations use the material's own
recordings and pronunciation is practised by shadowing, without scores.

**Options.** A (current default): leave speech out of core; add it later as an optional,
pip-only part of the languages module. B: build it now (heavy models, per-language calibration,
more to maintain).

**Recommendation.** A, until a language course clearly needs it.

## 6. Slower audio changes the pitch

**Situation.** The built-in player slows audio by lowering the playback rate, so a voice at
0.8× also sounds lower. This keeps the player to one small package.

**Options.** A (current default): accept it. B: a pitch-preserving time-stretch (more code or
one more package).

**Recommendation.** A until it gets in the way of real dictation practice.

## 7. Importing courses built by hand

**Situation.** People who already study with a hand-built system may want to move its history
(events, cards, journal) into a generated course. Schemas differ from course to course.

**Options.** A (current default): no importer; the kit is for new courses. B: a documented
mapping and a small converter for the common parts (graded items, cards, notes).

**Recommendation.** A; B if there is demand, starting from the event schema in
`core/schemas/events.md`.

## 8. Fixed intervals versus an adaptive scheduler

**Situation.** Cards use fixed intervals (1, 3, 7, 21 days), configurable per course
(`method.srs`).

**Options.** A (current default): fixed, transparent, replayable. B: an adaptive algorithm that
tunes intervals per card; better retention per review at large deck sizes, opaque, and
unnecessary for decks capped at ten reviews a day.

**Recommendation.** A.

## 9. Behavioural evals: which model and how often

**Situation.** The behavioural evals call a model on the account of whoever runs them (about
$0.10–0.30 per case).

**Options.** Decide (1) the model to pin (the one learners study with, so results reflect real
sessions, or a cheaper one), and (2) the routine: on demand (current default), or also before
every change to a skill template.

**Recommendation.** The model learners use; the `smoke` tag after any change to a skill or to
the instruction template, the `language` tag after a change to a catalog or to the language
rules, and everything with `--runs 3` before a release.

## 10. Learning languages other than English

**Situation.** The kit ships only the English catalog. For every other language (Spanish and
Portuguese included: their seed catalogs were removed so that no language takes a special
path) the generator translates `core/locales/en.yaml` once, at generation time; the result is
validated (keys, placeholders, triggers) and shown to the learner as samples, then frozen in
the course's `locale.yaml`. Its wording is only as good as that one translation.

**Options.** A (current default): per-course translations only. B: ship reviewed catalogs for
some languages again (each must be reviewed by a speaker and kept in sync when keys change;
the loading code still supports it), at the cost of two paths, one of them rarely exercised.

**Recommendation.** A. Reconsider B only with reviewers per language.

## 11. Grammatical agreement in messages

**Situation.** Messages are templates with placeholders (`{unit_term} {unit}: …`). In languages
where adjectives agree in gender or case with the unit word (a feminine "lesson" and a masculine
"topic" in Spanish, for instance), a single template cannot always agree; the translations
avoid the problem by wording (for example "{unit_term}: all steps done" instead of "the unit is
finished").

**Options.** A (current default): wording that does not need agreement. B: per-term grammatical
data (gender, case forms) in the locale and template variants: more natural, more complex to
write and validate.

**Recommendation.** A; revisit only with evidence from learners.

## 12. Changing the language of the guide

**Situation.** `scaffold set-language` changes every tool string and re-renders the skills, but
never rewrites `guide.md`, the learner-approved method: rewriting it is a maintenance task that
needs the learner's approval, and the command says so.

**Options.** A (current default): the maintenance session rewrites the guide on request. B: keep
the guide in its original language and add a translated copy next to it.

**Recommendation.** A: one guide, in the language the learner studies in.

## 13. uv is the only install (decided)

**Situation.** The learner uses only the assistant: they do not open a terminal and may not
know what Python is. The assistant cannot type an administrator password, and a newly installed
program is not on the running session's PATH. Earlier, the generator searched for a Python
(`python`, `python3`, `py -3`, a shared virtual environment), installed one per operating
system when missing and kept the kit's packages in a shared environment.

**Options.** A: uv for everything: it runs each `study.py` from a PEP 723 header and fetches
Python and packages itself. B: keep the interpreter search and per-system installs (winget,
Homebrew, python.org, the Linux package manager) with uv as one path among several. C: ask the
learner to install Python by hand.

**Decision.** A; B and C never. uv is the single thing a user installs. Every command is
`uv run --script core/study.py <command>` in the kit and `uv run --script tools/study.py
<command>` in a course. The header pins `requires-python = "==3.12.*"` (uv installs 3.12 when the
machine has no Python) and declares that script's packages. The pin is exact on purpose: a
floor (`>=3.12`) is not a pin, and uv then fetches the newest CPython there is -- measured on
a clean Debian container, `>=3.12` downloaded 3.15.2 -- which is not the version a course was
checked against. The pin lives in `core/coursechef/deps.py` (`REQUIRES_PYTHON`); the script
headers and the documents are kept in step with it by `tests/test_principles.py`.
Measured on an Apple-silicon Mac:
0.11 s warm, 0.70 s cold, 10 ms to install three packages from cache. uv needs no administrator
rights or password and works the same on the three systems. Single path, no fallback: if uv
cannot be installed (no network access to its site, a policy that blocks it), the generator
stops and tells the learner what failed. The steps are in
`skills/course-generator/python-setup.md`.
