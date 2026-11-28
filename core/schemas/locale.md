# locale.yaml

Everything the tools say to the learner, in the language the learner chose to learn in. One per
course, next to `course.yaml`. Written by `scaffold new` and `scaffold set-language` (from the
kit) and by `study.py locale merge`; validated by `study.py locale validate` and `study.py
check`. Never edited by a study session. Design and tests: `docs/multilingual.md`.

```yaml
language: es-AR                 # BCP-47; must equal learner.language in course.yaml
messages:                       # the closed key set of core/coursechef/locale.py (KEYS)
  plan.review_cards: "<review {n} due card(s): {ids}, in the learning language>"  # same {placeholders} as en.yaml
  num.decimal: ","              # decimal separator used in scores
  weekday.0: "<Monday>"         # 0 = Monday ... 6 = Sunday
  ...
labels:                         # keyed by the English ids of course.yaml
  terms:
    unit: {singular: "<unit>", plural: "<units>"}
    segment: {singular: "<section>", plural: "<sections>"}
  criteria: {exercises: "<closed exercises>", ...}            # every criterion of the course
  protocol: {study.input: "<read the section ...>", ...}      # every <phase>.<step id>
glossary:                       # method terms the assistant must use consistently
  card: {term: "<card>", gloss: "<a sentence or problem with a gap ...>"}
  ...                           # keys: locale.GLOSSARY_KEYS
triggers:                       # phrases that start each skill, in the learner's language and script
  session: ["<what's on today>", ...]
  ...                           # roles: locale.TRIGGER_ROLES; 2-60 characters each
```

Values in `<angle brackets>` stand for the text in the learning language. The kit ships only
the English reference, `core/locales/en.yaml`; every other language's file is a complete
translation of it written for the course.

Rules checked by the validator:

- every message key present, none unknown, none empty, placeholders identical to the registry;
- every glossary key with a non-empty term and gloss; every trigger role with at least one
  phrase of 2-60 characters (a warning when every phrase is ASCII for a language usually written
  in another script);
- `labels` cover both terms, every criterion and every protocol step of the course;
- `language` equals `learner.language`.

A kit catalog (`core/locales/<lang>.yaml`; today only `en.yaml`) has the same `messages`, `glossary` and `triggers`,
and instead of `labels` a `translations` table: `terms` keyed by the English unit word
(`unit`, `lesson`, `topic`...) and `labels` keyed by the English label text of the kit's own
defaults and modules. A course label whose English text is not in that table is course-specific
and must be given in the `--locale` file. `en.yaml` has no `translations`: English labels are
used as they are.

A course without `locale.yaml` (generated before it existed) keeps working: messages fall back
to English, labels and terms to `course.yaml`, triggers to `course.yaml: triggers` plus English.
