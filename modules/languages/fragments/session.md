### Languages: audio steps

- Listening steps give the exact file and segment, and launch the player:
  `{{tool}} audio play FILE --start S --end E --window`. Say in one line which keys do what the
  first time (Enter pause, r replay, b back 5 s, s slower, f faster, q quit).
- "Shadowing (repeating aloud over the audio)" and "listening without the text" are done by the
  learner alone; ask the self-rating (0–3) once and log it as a `rating` event with
  `source: listening_check`, `scale_max: 3`.
- The daily note is a production step: the prompt states the topic, the structure to aim for
  (the most advanced one under the ceiling) and what will be corrected. It goes to the grader
  with `source: daily_note`.
