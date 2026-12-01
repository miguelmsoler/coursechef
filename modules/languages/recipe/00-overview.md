# Languages recipe: overview (read this first)

This folder is for the **course generator** and for a language course's **maintenance session**.
It is knowledge, not machinery: nothing here runs inside the kit, and nothing here is copied into
a course that is not a language course. Use it only when the course being generated (or
maintained) teaches a natural language.

## What a language course may need beyond the core

| Need | Read | Copies into `<course>/scripts/` |
| --- | --- | --- |
| Listening to the material's recordings by segment | `10-listening.md` | nothing |
| Audio when the material has none (speech synthesis) | `20-tts.md` | `tts_build.py`, `wer.py`, `course_link.py` |
| Dictation, with retries for defective audio | `30-dictation.md` | `dictation_build.py` (+ the three above) when the audio is synthesised |
| Pronunciation practice and checks | `40-pronunciation.md` | `phonetics_validate.py`, `pair_queue.py`, `wer.py`, `course_link.py` |
| Diacritics, long-vowel marks, keyboards without them | `50-notation.md` | nothing |
| Cards and the ceiling (what may be asked) | `60-cards-ceiling.md` | nothing |
| Listening again to earlier units on set days | `70-audio-review.md` | `audio_review_queue.py`, `course_link.py` |
| Lessons learned in real courses | `90-lessons.md` | nothing |

The example scripts are in `../examples/` with their tests in `../examples/tests/`. Copy only the
scripts the course uses, with their tests (and `tests/lang_examples_support.py`), to
`<course>/scripts/` and `<course>/scripts/tests/`. **Not** to `<course>/tools/`: `tools/` is
replaced on every `scaffold upgrade-tools`. Run the copied tests once inside the course
(`uv run --with pytest -m pytest scripts/tests -q`); they need no network, model or real data.
Like `tools/study.py`, each script carries a PEP 723 header with the Python and the packages it
needs, so it is run the same way: `uv run --script scripts/<name>.py`. Nothing is installed into
the course: uv resolves each script's packages per run.

## The scripts adapt by data, never by editing their code

Everything that changes from one language or learner to another lives in:

- `course.yaml` → `module_config.languages`: `target_language`, `first_language`,
  `audio` (`source`, `tts_engine`, `voices`, `review_offsets`) and `notation`
  (`distinctive_is_error`, `input_substitutions`);
- `data/phonetics.yaml` (schema: `../schemas/phonetics.md`), only for pronunciation work;
- `progress/state.yaml` → `modules.languages` (schema: `../schemas/state.md`), written by the
  scripts through the course's tools, never by hand.

If a course needs a rule the scripts do not have, change the copy in that course and record it
in the course's maintenance history; propose it for the kit's example only when it is general.

## Decisions to take with the learner while generating

Ask them in the approval message (situation, options, consequences, recommendation, questions
at the end):

1. **Is it a language course?** Files only suggest it (audio tracks, a textbook in another
   language); the learner confirms. Confirm the target language and the first language.
2. **Where the audio comes from** (`20-tts.md`, "The audio chain"): the material's recordings;
   else speech synthesis over the internet; else a downloaded voice; else no audio, and then
   the proposal says plainly that there will be **no dictation and no listening exercises**.
   Record the answer in `module_config.languages.audio.source`.
3. **Pronunciation checks** (`40-pronunciation.md`): only if the learner wants them, with the
   download sizes stated in numbers.
4. **Notation** (`50-notation.md`): which marks are required and what their keyboard can type.

## Order of work for a language course

1. Draft the configuration with the `languages` module; fill `module_config.languages`.
2. Decide the audio chain (above) and copy the scripts it needs.
3. Write the guide's language sections from `10-` to `70-` (only those that apply).
4. If pronunciation is in: seed `data/phonetics.yaml`, run `uv run --script scripts/phonetics_validate.py`.
5. After `scaffold new`, run the copied tests inside the course.

Media always goes through the core player (`uv run --script tools/study.py media play ...`, a page in
the learner's browser; `docs/media.md`); never through an external desktop player.
