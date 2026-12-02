### Languages: audio steps

- Listening steps give the exact file and segment and open the browser player:
  `{{tool}} media play FILE --start S --end E --paused`. The first time, say in one line that the
  page has its own buttons (pause, back 5 s, replay, slower/faster, loop). `--paused` opens the
  page without starting the sound, and it is not optional: tools run before the reply text, so a
  player that starts by itself is heard before the learner has read what it is for, and the first
  thing they meet is an unknown page already making noise. With it, the warning and the page
  arrive together and pressing play is theirs. Three cases:
  a **verified segment** of the index: play it, starting about 2 seconds early; **only the whole
  track** is known: play it and say where to stop (the first words of the last line); **no
  audio** for that text: the learner reads it aloud.
- "Shadowing (repeating aloud over the audio)" and "listening without the text"
  (`--mode listen`) are done by the learner alone; ask the self-rating (0–3) once and log it as
  a `rating` event with `source: listening_check`, `scale_max: 3`.
- The daily note is a production step: the prompt states the topic, the structure to aim for
  (the most advanced one under the ceiling) and what will be corrected. It goes to the grader
  with `source: daily_note`.
- If the course has `scripts/audio_review_queue.py`: at the start run
  `uv run --script scripts/audio_review_queue.py due`; a unit it returns gets a 5-minute listening (or
  reading-aloud) step, and `uv run --script scripts/audio_review_queue.py done --unit <unit>` when it is
  finished. After a successful `{{tool}} unit close`, run
  `uv run --script scripts/audio_review_queue.py schedule --unit <closed unit>`.
- If the course has `scripts/pair_queue.py` and nothing else is due: when its `next` says
  `practice_due`, offer a 5-minute minimal-pair practice.
