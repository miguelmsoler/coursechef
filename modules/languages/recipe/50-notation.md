# Notation: diacritics, long-vowel marks, script details

The guide states which marks are required in the target language (accents, long-vowel marks,
cedillas, script variants). `module_config.languages.notation` holds the two rules the tutor
applies:

- **`distinctive_is_error: true`**: a missing or wrong mark that tells two words apart (a different
  word, tense or case) is an error like any other. Any other slip is logged with
  `severity: notation`: explained mark by mark, it may make a card, it does not lower the score
  and does not trigger a special lesson.
- **A text with none of the required marks is redone**, not corrected: the learner forgot the
  rule, they did not make dozens of errors.
- **`input_substitutions: [{written, means}]`**: what the learner's keyboard types instead of a
  mark they cannot type (for example a letter with a diaeresis written for the same letter with a
  long-vowel mark). Agree on them while generating, record them here and in the guide; a
  substitution is **never** an error and never a notation slip.

Write these rules in the guide with their reason, and point at the exact letter when correcting.
Ask the learner, once, which keyboard and system they use: it decides the substitutions.
