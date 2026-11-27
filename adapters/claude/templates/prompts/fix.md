# {{msg.fixprompt.title}}

{{msg.fixprompt.intro}}

{{msg.fixprompt.how}}

1. {{msg.fixprompt.step_open}}
2. {{msg.fixprompt.step_rename}}: `/rename {{fix_session}}`
3. {{msg.fixprompt.step_paste}}

```text
This session is "{{fix_session}}": it maintains the study system of "{{title}}" (guide,
skills, CLAUDE.md, tools, index structure, course.yaml, locale.yaml). It is not a study
session. Load the skill {{id}}-fix and follow it: check the course, list the open incidents,
read this course's maintenance history and the other maintenance sessions' histories listed in
{{maintenance_dir}}/{{others_file}}, then wait for requests. Talk to me in {{language}}.
```

{{msg.fixprompt.files}}

| {{msg.fixprompt.col_file}} | {{msg.fixprompt.col_what}} |
| --- | --- |
| `inbox.jsonl` | {{msg.fixprompt.inbox}} (`{{tool}} incident list`) |
| `history.jsonl` | {{msg.fixprompt.history_source}} (`{{tool}} fix add`) |
| `{{history_file}}` | {{msg.fixprompt.history_view}} |
| `{{others_file}}` | {{msg.fixprompt.others}} |
