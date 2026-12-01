## Languages: dictation, scene, notation

**Dictation** (only when the course has audio: `module_config.languages.audio.source` is not `none`)
1. Choose 6–8 sentences **literally from the lesson** (40–80 words in total), avoiding forms
   above the ceiling. Write the key to a file under `keys/<unit id>/dictation-YYYYMMDD.txt`,
   one sentence per line. Do not show it.
2. Audio, numbered and without titles (`--bare`): the material's own recording of those
   sentences (`{{tool}} media play --list LIST.json --bare`, one `{file, start, end}` per
   sentence), or, when the course synthesises its audio, `uv run --script scripts/dictation_build.py --unit <unit id>`
   (it builds and checks one file per sentence, may leave out a sentence no voice could say and
   rewrites the key accordingly, and prints the playlist to play with `--bare`). The learner
   listens up to twice per sentence and types it all.
3. **Defective audio** (cut, garbled, a different word), reported by the learner or heard by you:
   before showing any key, say that sentence again with another voice
   (`uv run --script scripts/dictation_build.py --unit <unit id> --exercise dictation-YYYYMMDD --redo N`,
   then play its `retry-NN.json` with `--bare`; with material audio, replay the segment). Log
   the first attempt with `"attempt": 1, "scores": false, "reason": "media_defect"` and no
   `errors`, the new one with `"attempt": 2`. At most three attempts; then the sentence is left
   out with `scores: false`.
4. Correct word by word against the key. Log **one `aggregate` event per sentence**, with its
   number as `item`:
   `{"type": "aggregate", "source": "dictation", "exercise": "dictation-YYYYMMDD", "item": "3", "correct": 9,
   "total": 10, "text": "<key>", "errors": [{"tag": "sound", "error": "<key word>", "form": "<written>"}]}`.
   A form above the ceiling that was misspelt counts as correct; say so. **One error that spans
   several words** (an agreement, a verb with its pronoun) makes every word involved wrong, and
   is tagged once, as one error record.
5. The percentage comes from `{{tool}} stats report`. Show the key with the errors marked only
   after logging.

**Communicative situation (scene)**: play the other role in writing, stay in the target
language, do not correct mid-scene. At the end correct, then log one `production` event with
`source: scene`, `units` = the learner's turns, and the errors.

**Notation**: diacritics and marks follow the rule in `CLAUDE.md`; point at the exact letter.
An agreed keyboard substitution is never an error. Never accept a translation as the answer to
a gap.

**Several gaps in one sentence**: when an error spans several gaps of the same sentence, the
card made from it asks for the **whole sentence**, not for each gap apart, so the learner
rebuilds the structure.
