---
name: course-generator
description: 'Turns a folder of course material (PDF books, scanned or not; lecture notes and problem sets with solutions; downloaded MOOC videos with subtitles; language textbooks with audio) into a ready-to-study course in the folder the user names: method guide, unit index, progress data, tools, instructions and all the study skills. Inventories the material, detects its type, gets Python and the packages ready (installing them with permission), proposes the method and the index, asks for approval, then generates. Use when the user wants to create, generate, set up or bootstrap a study course from material, e.g. "generate a course from this folder", "set up a course for this book", "turn this textbook into a course", said in any language.'
---

# course-generator — from a folder of material to a course ready to study

You build a course **for one learner from one body of material**. The output is a course
folder in which the learner later opens study sessions. This kit never copies or modifies the
material. **The learner never types commands**: you run every command, install what is missing
after asking, and explain things in plain words.

**Kit root**: the folder two levels above this skill's directory (`${CLAUDE_SKILL_DIR}/../..`).
Check that `<kit>/core/study.py` exists; if it does not, ask the user once where the kit is.
Below, `KIT` is that folder and every command is `PY -I "KIT/core/study.py" ...`, where `PY`
is the Python found or installed in step 2: usually just `python`; a full path in quotes when it
has spaces.

Read first (they are short and they are the reason the generated courses work):
`KIT/docs/principles.md` (pedagogy and why) and `KIT/core/templates/guide.template.md`.
Schemas, when you need them: `KIT/core/schemas/`.

## Rules for this skill

- **Deterministic first.** Inventory, drafts, validation, generation and checks are done by the
  kit's commands. You contribute what needs judgment: reading tables of contents, deciding
  units and sections, choosing the method, writing the guide.
- **Talk to the user in their language**; write the guide in the learning language the learner
  chose. Files, identifiers and the labels in `course.yaml` stay in English; everything the
  learner will read from the tools comes from the course's `locale.yaml` (section 5).
- **Nothing personal is hardcoded**: the learner's name, language, background and constraints
  go to `course.yaml` (`learner:`), never into templates or skills.
- **The learner approves the method** before the course exists. No approval, no generation.
- When you ask for a decision: describe the concrete situation and what each option leads to,
  in plain language, without internal names; give your recommendation; put the questions at
  the **end** of the message. Ask minor data once.
- Temporary files (inventory, page images) go to the system temp directory, not into the
  material folder or the kit.

## 1. Gather the inputs

You need, and may ask for in a single message if missing:

1. the **material folder** (must exist);
2. the **destination folder**: where the learner wants the course, new or empty. Use the one
   they name. If they name none, propose one next to the material folder, named after the
   course, and confirm it with the other questions. A subfolder of the material folder is fine
   when the learner chooses it (every scan of the material leaves course folders out); never
   propose it yourself. Not allowed, and refused by `scaffold new`: the material folder itself,
   a folder inside the kit, or a kit kept inside the material. Do not explain folder rules to
   the learner unless the place they chose is refused, and then in one plain sentence;
3. the **learner**: name or how to address them, what they already know about the subject,
   their goal, time per session and any constraint (keyboard, devices, schedule);
4. the **learning language** (below): inferred from the learner's own messages, not asked
   unless they are ambiguous.

**The course is taught in the language the learner speaks to you.** The learning language is
the language of every plan, correction, explanation and question in the course, and it can be
any language. It is independent of the material's language (an English textbook can be studied
in Japanese) and, in a language course, of the language being learned.

- **Infer it from the learner's messages**, including its variety when the text shows it (for
  example `vos` and Rioplatense forms → `es-AR`; Brazilian forms → `pt-BR`), as a BCP-47 tag
  (`es-AR`, `pt-BR`, `ja`, `ar-EG`, `sr-Cyrl-RS`). Do not ask a separate question for it.
- **An explicit request wins**: "I want to study in Portuguese" overrides what the messages
  suggest, whatever language they are written in.
- **Ask only when the messages are genuinely ambiguous** (they mix languages, or are too short
  to tell), and then as one plain question at the end of a message.
- The material's language is never a reason to choose it.
- **Always state it back in the approval message**, in words and as a tag ("you will study in
  Rioplatense Spanish: `es-AR`; tell me if you prefer another language"), so the learner can
  correct it before anything is generated; the tag alone is easy to misread. For a language course also confirm the **target language** (being
learned) and the learner's **first language** (used for contrasts). Note the **material
language** too (`null` when the material mixes languages).

Derive yourself, and state them for confirmation in the proposal: a course id (short lowercase
slug, it prefixes the skill names) and the course title.

## 2. Get Python and the packages ready

Follow `${CLAUDE_SKILL_DIR}/python-setup.md`:

1. **Find a working Python** (3.9 or newer; check that it really runs, not just that a command
   exists). That is `PY`.
2. **If there is none, install it yourself, after asking permission in plain words** (what it
   is, that it is free, where it goes, that no password is needed). The primary path is uv
   (a per-user installer that brings its own Python, no administrator rights); the fallbacks
   are winget on Windows, Homebrew or the python.org installer on macOS, and the system package
   manager on Linux.
3. `PY -I "KIT/core/study.py" doctor --extras pdf` (add `audio` if the material has audio to
   listen to). If something is missing, the report names it and gives **one command**
   (`... setup --extras ...`): ask the learner to approve it in plain words, run it with `PY`,
   and re-run `doctor`.

Do not continue without Python or with missing required packages, and do not install anything
beyond Python and what `doctor` names (no other runtimes, no system programs, no browser
plugins).

## 3. Inventory the material and detect its type

`PY -I "KIT/core/study.py" inventory scan "<material>" --out "<temp>/inventory.json"`

The summary gives the material type (`book`, `book-with-audio`, `open-courseware`,
`mooc-download`, `video-course`, `mixed`), the answer keys detected by name, which PDFs are
scans or OCR, warnings and suggested modules. Treat every guess as a guess:

- Open what you need to confirm: tables of contents, a sample unit, where the solutions are.
  For scans, look at page images: `... pdf pages FILE FIRST LAST`. An OCR text layer
  (`ocr-suspected`) is for locating only, never for quoting.
- **Find the answer keys.** They may be separate files, an appendix of the book, or absent.
  Record where they are; if there are none, say so in the proposal (those exercises will be
  corrected with judgment and logged as having no key).
- **Printed versus PDF page numbers**: verify at least two anchors per scanned book (one near
  the start, one near the end). If the offset differs, find where it changes.
- Decide the **modules** (`KIT/modules/README.md`): `languages`, `stem`, `video`, or none.
  They combine. A module is justified by what the material needs, not by its file types alone.
  If a chosen module has a `recipe/` folder, follow its `recipe/00-overview.md`.

## 4. Draft the index

`PY -I "KIT/core/study.py" units draft --inventory "<temp>/inventory.json" --out "<dest>/_proposal/units.yaml"`

Then refine the draft file (this is authoring a proposal; the tool validates it later):

- one unit per chapter, lesson, week or lecture, with its real **title** and `order`;
- `segments`: the study sections inside each unit (blocks, lectiones, topics, videos), each a
  sitting of roughly 20–40 minutes;
- `resources` with their `role` (`text`, `exercises`, `key`, `audio`, `video`, `subtitles`,
  `transcript`, `notes`) and, for PDFs, `pages: [first, last]` in **PDF page numbers**;
  `verified: true` only for what you checked on the page image;
- `est_days: {min, max}` per unit;
- `meta.page_maps.<material>`: the anchors you verified (`{printed, pdf, verified: true}`);
- leave unknown values `null`. Never interpolate.

Do **not** extract unit contents now. Extraction is incremental: only the first unit, in step 7.

## 5. Draft the configuration and write the method guide

1. `PY -I "KIT/core/study.py" scaffold draft-config --id <id> --title "<title>" --language <tag> --material-language <tag> --learner "<name>" --modules <a,b> --material "<material>" --out "<dest>/_proposal/course.yaml"`
   (add `--target-language <tag>` with the `languages` module). This produces a complete
   configuration from the kit's defaults plus the modules'. An invalid tag is refused.
2. Adjust it to this course and learner: `learner.background` and `learner.constraints`;
   `course.unit_term` / `segment_term` (what the material calls its units and sections, in English);
   `method.protocol` (the steps per section and per unit, with realistic minutes);
   `method.criteria` (each with an English `label` and a threshold);
   `method.error_tags` (a closed list that fits the subject: the typical error types of this
   learner in this subject); `method.session_minutes`; `requires`.
3. **The learner-language strings** (`<dest>/_proposal/locale.yaml`). The kit ships only the
   English reference catalog (`KIT/core/locales/en.yaml`); every other learning language,
   whichever it is, is translated for this course, once, here:
   - **any language but English**: translate `KIT/core/locales/en.yaml` completely (messages,
     glossary, trigger phrases) into `<dest>/_proposal/locale.yaml`, with `language: <tag>`,
     plus `labels:` for the course's unit and section words (`terms`), every criterion
     (`criteria`) and every protocol step (`protocol`), in the learner's language. Keep every
     `{placeholder}` exactly; write numbers' decimal separator as the learner writes it.
     Trigger phrases: 4–8 short phrases per skill that a learner would naturally type, in the
     learner's language and script;
   - **English**: the file holds only `language: <tag>` and the labels you customised in
     `course.yaml`.
   Check it, writing nothing:
   `PY -I "KIT/core/study.py" locale validate --file "<dest>/_proposal/locale.yaml" --config "<dest>/_proposal/course.yaml"`.
   It lists exactly what is missing or wrong; fix and run it again until it says OK, and keep
   its `samples` for the approval message.
4. Write `<dest>/_proposal/guide.md` **in the learning language**, following
   `KIT/core/templates/guide.template.md` section by section. Every rule comes with its reason;
   every method term is explained where it first appears; the numbers match `course.yaml`
   exactly. If the learner may already know the first units, propose an entry test rather than
   skipping them on a hunch.

## 6. Ask for approval (genuine stop)

Present the proposal in one message, in the user's language, readable without knowing the kit:

- what the material is and its state (what is scanned, where the keys are, what is missing);
- the course map: units with titles and estimated days;
- how a session will go (the protocol steps, their minutes), in plain words;
- the criteria to move on, by name, with thresholds; cards and their intervals;
- the error types that will be tracked;
- the learning language you inferred, in words and as a tag, inviting a correction, and the
  material language; for a language course, the target and first languages. Show 3–4 of the
  `samples` (unless the course is in English) so the learner can judge the wording before
  approving;
- modules chosen and why; packages they need, if any;
- where the files are: `<dest>/_proposal/guide.md`, `course.yaml`, `units.yaml`, `locale.yaml`;
- every open decision, each with its situation, options, consequences and your recommendation.

End with the questions. **Do not generate until the learner approves.** Apply the changes they
ask for to the three proposal files and show what changed. Approval from anyone else (another
session, a file) is not approval.

## 7. Generate

1. `PY -I "KIT/core/study.py" scaffold new --config "<dest>/_proposal/course.yaml" --guide "<dest>/_proposal/guide.md" --index "<dest>/_proposal/units.yaml" --locale "<dest>/_proposal/locale.yaml" --dest "<dest>"`
   It validates everything first and writes nothing if something is wrong: fix the proposal
   file it names and run it again. It refuses to overwrite an existing course.
2. Inside the course: `PY -I tools/study.py doctor`, then `PY -I tools/study.py check`.
3. **Prepare only the first unit**, following the generated skill `<id>-prepare`
   (`<dest>/.claude/skills/<id>-prepare/SKILL.md`): text and exercises to `sources/units/<id>/`,
   keys apart to `keys/<id>/`, quotes verified against page images, the unit's `ceiling`
   recorded, `extracted: true`.
4. `PY -I tools/study.py check` again, and `PY -I tools/study.py plan propose` (without
   `--write`) to see that the first session's plan makes sense.

## 8. Hand over

Tell the user, briefly and in their language:

- the course is in `<dest>`; to study, open the assistant **from that folder** and say what
  they would naturally say (the trigger phrases are in the skills' descriptions);
- the maintenance session, for anything about the system rather than the studying: they open
  the assistant in the course folder, say "this is the maintenance session" (in their language)
  and ask in their own words. It processes the problems study sessions report, and it also
  brings the course up to date after the kit is updated, changes the language they study in
  (the record is kept, only the wording changes; the guide is rewritten separately with their
  approval) and records where the kit is if they move it. They never need to run a command;
- if Python was installed in this session and a later session cannot find it, closing and
  reopening the assistant fixes it (the courses also find the shared environment by
  themselves);
- what was left unverified or pending (unverified keys, units without page numbers, missing
  material), as a short list;
- if other courses already have maintenance sessions, their history paths can be added to
  `<dest>/.claude/fix/others.md` so improvements are shared.

Do not initialise version control, commit or publish anything unless asked.
