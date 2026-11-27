---
name: {{skill_name}}
description: 'Diagnoses progress in "{{title_yaml}}" against the calendar and the advancement criteria, using only numbers computed by the tools from the event log. Read-only. Use when the learner asks how they are doing, whether they are behind, or for a progress report, with phrases like {{triggers}}, in any language.'
---

# {{skill_name}} — diagnosis against the calendar and the criteria

Common rules: `CLAUDE.md`. Calendar, criteria and the symptom/remedy table: `guide.md`.
Talk to the learner in **{{language}}**. This skill only reads.

1. `{{tool}} brief` — position, days used in the {{unit}} against its cap, criteria, due cards.
2. `{{tool}} stats report` — each criterion by name, official score and floor. Names and
   details are already in the learner's language: quote them as given.
3. `{{tool}} stats focus` — recurring error tags and special-lesson triggers.
4. `{{tool}} unit list` — where the learner is in the course.
5. `{{tool}} stats calibration` — real versus estimated minutes per kind of step.

Then write a short report:

- **Where you are**: {{unit}} number and title, phase, days used versus planned.
- **Criteria**: each by its name, the number, pass / fail / no data yet.
- **What keeps going wrong**: the top tags with counts and one real example each
  (`{{tool}} events query --tag TAG --last 3`).
- **Against the calendar**: ahead, on time or behind, with the dates from the guide.
- **What I recommend**: at most three concrete actions, taken from the guide's remedy table.

Every number comes from a command. If a number looks wrong, do not correct it by hand: file an
incident (`{{id}}-session`, section 5).
