# data/phonetics.yaml (language courses that practise pronunciation)

The sounds a course works on, as data. Everything specific to one language lives here (and in
`course.yaml`); the course's scripts (`recipe/`) contain no language content. Checked by
`uv run --script scripts/phonetics_validate.py` (copied from `examples/`), which the generator runs after
writing the file and the maintenance session runs after every change.

```yaml
schema_version: 1
features:                       # one entry per sound feature the course practises
  - id: vowel_length            # stable label: used in tags, the pair queue and the results
    label: long and short vowels   # in the learning language (what the learner reads)
    has_pair: true              # false when no minimal pair exists: practised with word_lists only
    contrast: >-                # what the mouth does differently from the first language
      ...
    hints: ["...", "..."]       # exactly two, the ladder before playing the model again
pairs:                          # minimal pairs: two real words that differ only in one feature
  - feature: vowel_length
    words: [word_a, word_b]
    glosses: ["...", "..."]     # one per word, in the learning language
    from_unit: "03"             # first unit where both words are known (null: any unit)
    secondary_features: []      # other features the pair also exercises (ids above)
    no_auto_discrimination: false   # true: speech recognition cannot tell them apart
    verified: false             # true only after checking both words in the material or a dictionary
frames:                         # carrier phrases: speech engines fail on isolated words
  - "... {word} ..."            # exactly one {word}
word_lists:                     # practice words per feature (features without pairs, warm-up)
  vowel_length: [...]
homophones: [[word_c, word_d]]  # same sound, different spelling: never a perception item
policy:
  max_attempts: 3               # per practice item
  requeue_failed: 1             # a failed item comes back once at the end of the round
  model_voices: 3               # model recordings in different voices before each attempt
  leave_after_clean: 2          # a feature leaves the pair queue after this many clean checks
  weak_after_failed_checks: 2   # a feature is "weak" only after failing in this many checks
```

## Rules

- **Entry rule for a pair**: both words exist, they differ only in the feature, each has a gloss,
  `from_unit` is set when one of them is taught late, and `verified: true` is written only after
  checking. Pairs are seeded from the book's own pronunciation section when it has one, else
  from the language pair, always with `verified: false`.
- **An unverified pair never scores.** It may be used for listening practice (perception), and
  its result is a hint, never a verdict.
- `no_auto_discrimination: true` pairs are never judged by speech recognition: the learner's own
  judgement or the tutor's listening decides.
- Automatic scores (recognition, intelligibility) are hints and trends, never verdicts; they are
  compared only within the same model and never block a unit (`recipe/40-pronunciation.md`).
- Words, glosses and frames are data written for this course; nothing here is copied into the
  kit.
