# Dictation

A dictation checks that the learner can write what they hear, word by word, in sentences
already studied. It is a scoring criterion only when the course has audio (`20-tts.md`).

## Choosing the sentences

- 6–8 sentences **literally from the unit** (40–80 words in all), avoiding forms above the
  ceiling (`60-cards-ceiling.md`). A form above the ceiling that the learner misspells counts as
  correct, and the correction says so.
- The key goes to `keys/<unit>/dictation-YYYYMMDD.txt`, one sentence per line, never shown before
  the correction.

## The audio

- **Material recordings**: play the segments of those sentences, numbered, without titles:
  `uv run --script tools/study.py media play --list LIST.json --bare`.
- **Synthesis**: `uv run --script scripts/dictation_build.py --unit <unit>` builds one file per sentence
  (random approved voice, checked by recognition when available), a numbers-only playlist, and
  rewrites the key without any sentence no voice could say. It prints the counts and the
  playlist path, never a sentence. Then `media play --list <playlist> --bare`.
- The learner listens up to twice per sentence and types the whole dictation.

## Defective audio: say it again before showing the key

When a sentence's audio is cut, garbled or says a different word (the learner reports it, or
the tutor hears it), do **not** show the key yet:

1. `uv run --script scripts/dictation_build.py --unit <unit> --exercise dictation-YYYYMMDD --redo N`
   synthesises sentence N with a voice not used for it yet and writes a one-item playlist
   (`retry-NN.json`) to play with `--bare`. (With material audio, play the segment again; if
   the recording itself is defective, leave the sentence out.)
2. Log the first attempt with `"attempt": 1, "scores": false, "reason": "media_defect"` and no
   `errors` (a defective recording says nothing about the learner), and the new one as
   `"attempt": 2`. Only the highest attempt of a sentence counts, and only if it scores. A
   sentence is said at most three times; after that it is left out (`scores: false`).

## Correcting and logging

- Compare word by word against the key (`uv run --script scripts/wer.py --ref ... --hyp ...` gives the
  alignment when it helps; the tutor decides what is an error).
- One `aggregate` event per sentence, with `item` = its number:
  `{"type": "aggregate", "source": "dictation", "exercise": "dictation-YYYYMMDD", "item": "3",
  "correct": 9, "total": 10, "errors": [{"tag": "sound", "error": "<key word>", "form": "<written>"}]}`.
- **One error spanning several words** (an agreement, a verb with its pronoun): every word
  involved counts as wrong, and it is tagged once, as one error record.
- Notation slips follow `50-notation.md`.
- The percentage comes from `uv run --script tools/study.py stats report`; the key, with the errors
  marked, is shown only after logging.
