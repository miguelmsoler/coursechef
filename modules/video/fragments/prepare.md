## Video: what else to extract

- Convert each subtitle file with `{{tool}} subs clean FILE --out sources/units/ID/text.md
  --title "<video title>"`; keep the time marks.
- Split the unit into sections of roughly 5–12 minutes at topic changes and record each range:
  `{{tool}} units set ID video "{file: lecture03.mp4, start_s: 760, end_s: 1145}" --segment SEGMENT`.
- In-video quizzes and their answers are separated like any exercise and key.
- If a video has no subtitles, record it in `notes.md` and file an incident; do not guess its
  content from the title.
