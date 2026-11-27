## Languages: dictation, scene, notation

**Dictation**
1. Choose 6–8 sentences **literally from the lesson** (40–80 words in total), avoiding forms
   above the ceiling. Write the key to a file under `keys/<unit id>/dictation-YYYYMMDD.txt`,
   one sentence per line. Do not show it.
2. Audio: the material's own recording of those sentences
   (`{{tool}} audio play FILE --start S --end E --window`), or synthesised speech if the
   `speech` extra is installed. The learner listens up to twice per sentence and types it all.
3. Correct word by word against the key. Log **one `aggregate` event per sentence**:
   `{"type": "aggregate", "source": "dictation", "exercise": "dictation-YYYYMMDD", "correct": 9,
   "total": 10, "text": "<key>", "errors": [{"tag": "sound", "error": "<key word>", "form": "<written>"}]}`.
   A form above the ceiling that was misspelt counts as correct; say so.
4. The percentage comes from `{{tool}} stats report`. Show the key with the errors marked only
   after logging.

**Communicative situation (scene)**: play the other role in writing, stay in the target
language, do not correct mid-scene. At the end correct, then log one `production` event with
`source: scene`, `units` = the learner's turns, and the errors.

**Notation**: diacritics and marks follow the rule in `CLAUDE.md`; point at the exact letter.
Never accept a translation as the answer to a gap.
