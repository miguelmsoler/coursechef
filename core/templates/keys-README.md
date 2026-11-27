# keys/ — answer keys and solutions, kept apart on purpose

One folder per {{unit}}: `keys/<unit id>/solutions.md` (and any key the material provides).

- A key is **never shown before the learner answers**. Retrieval is what produces learning;
  an answer seen first turns the exercise into reading.
- Keys are read by the grader when correcting, one exercise at a time, with
  `{{tool}} unit key <unit id> --exercise N` (it also says what to do next: correct first).
- A key transcribed from a scan is read twice. Doubtful entries are marked
  `CHECK: key not verified` and corrected with judgment plus a look at the page image.
- If the learner did see a key before answering, the item is logged with `scores: false` and
  `reason: key_seen`. It is not hidden and not counted.
