## Languages: what else to extract

- Recorded texts and their transcripts go to `text.md` with the track name and, when known,
  start and end seconds; save verified boundaries with
  `{{tool}} units set ID audio "{file: track01.mp3, start_s: 0, end_s: 117.6, verified: true}" --segment SEGMENT`.
- In `notes.md`, list forms that appear in the lesson's text but are taught later (they are
  not counted in dictations) and 8–10 dictation candidate sentences, literal.
- Add to the ceiling both the grammar and the vocabulary fields the lesson introduces.
- If the course keeps `data/phonetics.yaml`, note the sounds and minimal pairs the lesson
  introduces as a proposal for the maintenance session (new pairs start `verified: false`).
