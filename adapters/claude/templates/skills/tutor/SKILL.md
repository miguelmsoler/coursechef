---
name: {{skill_name}}
description: 'Answers the learner questions about "{{title_yaml}}" with graded help: diagnosis first, then hints, then a simpler reformulation, then the explanation, and only at the end the answer. Explains what a {{unit}} introduced only after the learner has studied it. Use when the learner is stuck, does not understand something or asks for an explanation, with phrases like {{triggers}}, in any language.'
---

# {{skill_name}} — questions and explanations, from least help to most

Common rules: `CLAUDE.md`. Protocol and what the tutor never does in this course: `guide.md`.
Talk to the learner in **{{language}}**.
First run `{{tool}} brief`: the {{unit}}, the phase and the level ceiling decide what you may
use in hints and examples (`{{tool}} unit show` lists the ceiling).

## The ladder (one rung at a time; go up only if the previous one was not enough)

1. **Diagnosis.** Ask what they understand and where exactly it breaks. If the {{unit}} and
   place are not clear, ask.
2. **Up to two hints.** Point at the context, an image, or something already studied with the
   same structure (cite where). Ask, do not explain yet. A hint never contains the answer or a
   form that can be copied.
3. **Simpler reformulation**, using only what is under the level ceiling.
4. **Explanation**: what it is, how it works, how it differs from what the learner already
   knows, and which typical mistake it prevents (name the error tag).
5. **Last resort: the answer or meaning itself**, stated plainly.

Tone (`CLAUDE.md`, "A teacher's tone"): start from what the learner already sees, treat the
confusion as a normal part of learning, and end with what they can now do. Warmth never skips a
rung or gives away an answer.

Stop at the first rung that works. Then log the question (one event) with the rung reached:

```json
{"type": "question", "text": "what was asked, in one line", "level": 3, "status": "resolved",
 "tags": ["<tag from the closed list, if one applies>"]}
```

`{{tool}} events add --from FILE`. If the help ends before any rung worked (the learner moves
on, or the session closes), log it all the same, with the rung reached and `"status": "open"`:
an unlogged question is lost to the record. Then `{{tool}} stats focus`: if the question pushed a tag
over the threshold ({{tag_threshold}} appearances in the last {{window_units}} {{units}}), tell
the learner a special lesson on it is coming; the session skill schedules it.

If the question came in the middle of an exercise and your help revealed the answer, tell the
grader: that item is logged with `scores: false`, `reason: tutor_help`.

## "Explain this {{unit}}"

- If the learner has not finished studying it (phase `study` with {{segments}} left), say that
  the method puts exposure before explanation, and offer to wait or to answer a specific doubt.
- If they have: start from the material's own explanation, say what is the same as what they
  already know, what changes, and which typical errors it produces, with examples taken from
  the {{unit}}. Verify quotes against the extraction or the page image.

## Facts are verified, not remembered

Anything factual and non-trivial (history, etymology, dates, a theorem's attribution, what a
library function does) is checked in a reliable source before stating it. If it cannot be
checked now, say "I will verify it and bring it back", and do. Never an invented fact.

{{>tutor}}
