# Listening

Every listening step names the exact file and segment and opens the browser player of the core
(`uv run --script tools/study.py media play FILE --start S --end E`). The session waits for its answer
(`state`): `playing` needs nothing; `waiting_for_play` means "press play on the page";
`not_confirmed` means ask whether a page opened (`uv run --script tools/study.py media status` checks
again).

## The three cases (write them into the session fragment of the course)

1. **A verified segment** (the index has `audio: {file, start_s, end_s, verified: true}` for the
   section): play that segment, starting about 2 seconds early so the first word is not cut.
2. **Only the whole track is known**: play the track and say where to stop ("stop after the
   line that starts with ..."). Record the boundaries once they are known
   (`uv run --script tools/study.py units set ID audio "{file: ..., start_s: ..., end_s: ..., verified: true}" --segment S`).
3. **No audio for that text**: the learner reads it aloud instead. Never invent audio for a
   listening step; synthesised audio is for dictations and pronunciation models, not for
   replacing the book's recordings without saying so.

## Modes

- **Practice** (default): the item stops at its end; slower, faster and loop are available.
- **Listening without the text**: `--mode listen`, straight through at normal speed, the next
  item starting by itself; the learner rates their understanding 0–3 once (a `rating` event,
  `source: listening_check`, `scale_max: 3`).
- **Dictation and perception items**: `--bare`, numbers only (no file names or titles that give
  the text away).
- **Shadowing** (repeating aloud over the audio) and reading along are done by the learner alone.

## Indexing the material's audio while generating

- Three or more audio files in the material suggest recordings; the learner confirms.
- Recorded texts, transcripts or subtitles next to the audio go to the unit's `text.md` with the
  track name and, when known, start and end seconds. Unknown boundaries stay `null`: never
  interpolate times.
- A unit without any audio is still studied; its listening steps become reading aloud.
