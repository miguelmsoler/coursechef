# state.modules.languages (the course's own language scripts)

`progress/state.yaml` keeps one free namespace per module (`modules: {}`). A language course's
scripts keep their queues there. They never write the file themselves: they load and save it
through the course's own tools (`tools/coursechef/state.py`, the same lock, validation and atomic
write as every `study.py` command), via `scripts/course_link.py`. The model never edits it.

```yaml
modules:
  languages:
    pair_queue:                       # scripts/pair_queue.py
      last_check: "2026-03-10"        # date of the last check that updated the queue
      features:
        vowel_length:                 # a feature id of data/phonetics.yaml
          clean_streak: 1             # clean checks in a row; leaves the queue at policy.leave_after_clean
          fails: 3                    # failed attempts, all checks together
          failed_checks: 1            # checks with at least one failure; "weak" at policy.weak_after_failed_checks
          weak: false
          items:                      # what to practise, first = next
            - {words: [word_a, word_b], origin: pair}     # a pair of data/phonetics.yaml
            - {words: [word_e], origin: real}             # a word the learner really got wrong
          since: "2026-03-02"
    audio_review_queue:               # scripts/audio_review_queue.py
      suspended: false                # true during a consolidation period: nothing is due
      items:
        - {unit: "02", date: "2026-03-11", kind: listen, closed: "03"}
        - {unit: "01", date: "2026-03-13", kind: read_aloud, closed: "03"}   # unit without audio
    voices_per_character:             # scripts/tts_build.py: one fixed voice per character per unit
      "05": {narrator: voice_x, "character name": voice_y}
```

- `pair_queue`: a failure resets `clean_streak` and adds to `fails`; a check with a failure adds
  one to `failed_checks`; a result "with reservation" neither adds nor subtracts; a word the
  learner really got wrong goes first and displaces the generic pairs of its feature.
- `audio_review_queue`: at most one review per day; on a collision the later one moves to the
  next free day; a unit without audio is reviewed by reading aloud.
- Synthesised audio and its log (which voice read what) live in the course under `media/`
  (see `recipe/20-tts.md`); speech models live outside the course (`~/.coursechef/models/`).
