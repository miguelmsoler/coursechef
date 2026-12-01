# Listening again to earlier units (audio review queue)

Audio fades faster than text: a unit understood when it was studied is often not understood a
week later without the book. On closing a unit, earlier units are scheduled to be listened to
again, without the text, on set days.

- **When**: right after `uv run --script tools/study.py unit close` succeeds, run
  `uv run --script scripts/audio_review_queue.py schedule --unit <closed unit>`.
- **Which and when**: `module_config.languages.audio.review_offsets`, a list of
  `[units back, days later]`; the default `[[1, 1], [3, 3], [7, 6]]` means: closing unit N on day
  D schedules unit N-1 on D+1, N-3 on D+3 and N-7 on D+6. Courses with shorter units may prefer
  `[[1, 1], [2, 3], [4, 6]]`.
- **One per day**: a collision moves the later one to the next free day; a unit already waiting
  is not added twice.
- **No audio for that unit**: it is reviewed by reading it aloud (`kind: read_aloud`).
- **Consolidation**: during a period without new units, `uv run --script scripts/audio_review_queue.py suspend`
  (and `resume` after); the dates stay.
- **In the session**: `uv run --script scripts/audio_review_queue.py due` at the start; if it returns a unit,
  add a 5-minute step (listen with `uv run --script tools/study.py media play ... --mode listen`, then
  the 0–3 self-rating), and `uv run --script scripts/audio_review_queue.py done --unit <unit>` when it is
  done. Write these lines into the session fragment of the course when the queue is used.
