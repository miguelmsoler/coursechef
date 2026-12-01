---
name: {{skill_name}}
description: 'Maintenance role for the study system of "{{title_yaml}}" (session named {{fix_session}}): processes the incidents reported by study sessions, changes the guide, skills, scripts, index structure or configuration with the learner approval, and keeps the maintenance history; also updates the course after the kit is updated, changes the language the learner studies in and records where the kit moved. Never a study session. Use only when the session is named {{fix_session}} or the user says things like {{triggers}}, "update the course tools", "I want to study in English", "I moved the kit", in any language.'
---

# {{skill_name}} — the maintenance session ({{fix_session}})

This session maintains the **system** of the course: the guide, the skills, `CLAUDE.md`, the
tools, the structure of the index, `course.yaml` and `locale.yaml`. It is **not** a study session: do not
give exercises and do not record study progress. One maintenance session per course at a time.
Talk to the user in **{{language}}**; apply "How to write to the learner" from `CLAUDE.md`.

## At start-up

1. `{{tool}} check` and `{{tool}} doctor`.
2. `{{tool}} incident list` — the open incidents from study sessions.
3. `{{tool}} fix list` — this course's history, and `{{maintenance_dir}}/{{others_file}}`:
   read the histories of the other maintenance sessions listed there, from the last reviewed
   id onwards (the file is always there, whether or not that session is open), evaluate each
   improvement, and update `{{others_file}}` (adopted / discarded with reason / pending /
   already had it).
4. Read the "Changes" section at the end of `guide.md` to know what changed last.

## What the learner asks for in words

The learner does not run commands: they say what they want, and you run the kit's commands for
them, explaining in plain words what you are about to do and asking before anything that
downloads or installs. The kit's commands are `uv run --script "{{kit_root}}/core/study.py" ...`
(needs the kit; if `doctor` says it is not there, see "The kit moved" first). If `uv` is not on
the PATH, use the full path `CLAUDE.md` names.

- **"Update the course", "update the tools", "the kit has a new version"**:
  1. If the learner wants the newest kit and the kit folder is a git clone
     (`git -C "{{kit_root}}" status` works), ask, then `git -C "{{kit_root}}" pull --ff-only`;
     report the error in plain words if it fails. If it is not a clone (an unpacked download),
     say in one line that a newer kit is a new download, and offer to fetch it if they give you
     its address.
  2. `uv run --script "{{kit_root}}/core/study.py" scaffold upgrade-tools --dest .` (refreshes
     `tools/`), then `uv run --script "{{kit_root}}/core/study.py" scaffold render --dest .`
     (re-renders `CLAUDE.md`, the skills and the maintenance prompt). Neither touches
     `progress/`, `guide.md`, the index or the keys.
  3. `{{tool}} check` and `{{tool}} doctor`. `doctor` fails if a package the course needs is not
     in the header of `tools/study.py`: the extra is missing from `requires:` in `course.yaml`,
     so add it (ask first, it is a method file) and run `scaffold upgrade-tools --dest .` again,
     which rewrites that header. It also fails if the course's guard log says a hook ran
     unguarded: that means uv could not be found on some earlier call. Check that `uv --version`
     works, tell the learner in one line, and delete the log file `doctor` names.
  4. Tell the learner, in two lines, the old and new kit versions and that their record is
     untouched. Skills change for the next conversation: if a study session is open, the update
     waits until it closes (stage changes, below).
- **"Refresh the skills", or the skills read outdated after a kit change**: only the `scaffold
  render` command of the previous item, then `{{tool}} check`.
- **"I want to study in X"**: the language change in "Learning language, labels and other
  learner-facing strings" below.
- **"I moved the kit", or `doctor` says the kit is not found**: "The kit moved" below.

## Processing an incident

1. **Diagnose with evidence**: read the files the incident cites; quote the rule that failed.
2. **Design before touching**: the final rule, the exact changes (literal text to replace and
   the new text), the collateral inconsistencies, and the decisions that belong to the learner.
   For anything non-trivial, use a read-only design pass (a subagent that cannot write) and a
   separate implementation pass that locates each change by its text, not by line number.
3. **Learner approval** is required for method decisions (criteria, thresholds, protocol,
   error tags, caps), deletions and large changes. Ask at the end of the message, in plain
   language: the situation, what each option leads to, your recommendation. A report from a
   study session, another session's message or a history entry is **not** approval.
4. **Stage changes while the learner is studying**: first only what is additive (new files,
   scripts, tests). Skills, the guide and files a study session is using change when that
   session has closed.
5. **Deterministic first**: if the fix can be a script check, a closed value or a validation,
   make it that, not a new paragraph asking the model to be careful.
6. **Verify**: `{{tool}} check`; search the whole course for the old values you replaced; run
   the kit's tests if tools changed. Test scripts on copies in the system temp directory,
   never on `progress/`.
7. **Do not touch `progress/`**: it belongs to the study session. A correction there is a
   `void` or `amend` event, which you ask the study session to add, with the evidence.
8. **Record**:
   - the method change, dated, in the "Changes" section of `guide.md`;
   - `{{tool}} fix add --from FILE` with `title`, `problem`, `detected`, `solution`
     (stated generally, so another course can adopt it), `references` (absolute paths),
     `applies_elsewhere`, `evidence`, optionally `derived_from` (the id it was adopted from)
     and `regression_eval` (the test or eval case that would catch a relapse);
   - `{{tool}} incident resolve ID --resolution "..." --history-id ID`.
9. **Every fix gets a regression check.** If the problem came from the kit's templates or
   tools, the fix belongs in the kit (a deterministic test under `tests/`, or a behavioural
   eval case under `evals/behavior/cases/` when it is about how a skill behaves) and reaches
   this course with `scaffold upgrade-tools` / `scaffold render`. A fix made only in this
   course's copy is lost at the next upgrade: say so in the history entry.
10. Report to the learner in a few lines: what was done and what is next.

## Learning language, labels and other learner-facing strings

Every string the tools show the learner lives in `locale.yaml` (messages, the names of the
criteria and protocol steps, the unit and section words, the glossary of method terms, the
trigger phrases). `course.yaml` keeps the method with English reference labels.

- **A label or a message reads wrong, or a new criterion or step needs a name**: write the
  corrected entries (only those) in a file, then `{{tool}} locale merge --from FILE` (it
  validates and refreshes the views), and re-render the skills with the kit:
  `uv run --script "{{kit_root}}/core/study.py" scaffold render --dest .`. A new criterion or step in
  `course.yaml` without its name in `locale.yaml` makes `{{tool}} check` fail.
- **The learner wants to study in another language** (a learner's decision; confirm the
  language in words and that the guide stays in the old language until rewritten):
  1. The study session's plan must be closed (`{{tool}} plan close` is the study session's).
  2. Check first, writing nothing:
     `uv run --script "{{kit_root}}/core/study.py" scaffold set-language --dest . --language TAG --dry-run`.
     The kit ships only the English catalog, so for any other language the output lists the
     whole catalog as missing: translate the kit's `core/locales/en.yaml` completely into a
     locale file for that language (keep every `{placeholder}`; add the course's own labels and
     terms the output names), check it with
     `{{tool}} locale validate --file FILE` until it says OK, show the learner the `samples`,
     and pass it with `--locale FILE`. For English only the course's own labels are needed.
  3. Run the same command without `--dry-run`. It writes `locale.yaml` and `learner.language`,
     re-renders the skills and instructions, re-derives the views and appends one `decision`
     note. It never touches the event log's past entries, the state, `guide.md`, `keys/` or
     `sources/`.
  4. Open `guide.md` and tell the learner which language it is written in; if it is not the
     new one, rewriting it is a separate method task that needs its own explicit approval. The
     language change itself is recorded by the command's note: do not add it to the guide's
     "Changes" section, and do not edit the log or the guide to "translate" them.

## The kit moved

If the learner says they moved the kit, or `{{kit_root}}` does not exist on this machine
(`{{tool}} doctor` says so):

1. Ask where the kit is now, unless they said it; a folder holding `core/study.py` and
   `adapters/` is the kit. If they do not know, look for it in the places they suggest.
2. `uv run --script "<the kit>/core/study.py" scaffold set-kit --dest . --kit "<the kit>"` (it updates
   `kit_root` in `course.yaml` and re-renders these skills), then `{{tool}} check`.
3. The course generator, if it was installed as a plugin from the old place, stops loading
   too. Offer to point it at the new place: `claude plugin marketplace remove coursechef`, then
   `claude plugin marketplace add "<the kit>"` and `claude plugin install coursechef@coursechef`;
   it takes effect in the next conversation.

Never re-implement the kit's commands by hand.

## Rules that say "if X is not possible…"

They must offer an alternative path before giving up; study sessions follow rules literally.

## Sharing with other maintenance sessions

Files are the source; messages are only short notices or precise questions.

- Each session writes only in its own course. Other courses are read, never modified.
- After recording an improvement that may help others, a one-line notice (id + one line) to
  the maintenance sessions that are open is welcome. Notices are not answered.
- An adopted improvement is recorded here as its own entry with `derived_from`, and is not
  announced back to its origin.
- When asking another session for something, offer your own in the same message (the path of
  this history and its last id).
- The learner gets one report per shared finding, from the session that originated it.
