# Antigravity adapter (placeholder, not implemented)

Nothing here is functional. This note records what an implementation would need, so that the
core stays ready for it.

What carries over unchanged, because it is assistant-neutral:

- the whole data model and the tools (`course.yaml`, the index, the event log, the state,
  `uv run --script tools/study.py ...`);
- the method guide and the module fragments (plain Markdown with placeholders);
- incidents and the maintenance history, which are files, not messages between sessions.

What the adapter has to provide (`adapter.py` with `CONFIG_DEFAULTS` and `render()`, see
`adapters/README.md`):

1. **The instruction file** in whatever location and format the assistant reads project rules
   from, rendered from the same content as `adapters/claude/templates/CLAUDE.md`.
2. **The seven roles** (session, grader, tutor, progress, special lesson, prepare, fix) in the
   assistant's own mechanism for reusable procedures (rules, workflows or equivalent). The
   bodies of the Claude skill templates are mostly neutral procedure text and can be shared;
   the frontmatter and the way a role is triggered are what differ.
3. **Where maintenance files live** (`CONFIG_DEFAULTS["maintenance"]["dir"]`).
4. **Tool permissions**: the roles need to run `uv run --script tools/study.py`, read files and write
   files in a scratch folder.

Open points to verify against the assistant's documentation when this is implemented: how
project-level rules are discovered, whether procedures can be invoked by intent or only by
name, how long instruction files may be, and whether a headless mode exists so that the
behavioural evals (`evals/behavior/`) can drive it the same way.

Suggested first step: factor the neutral body of each Claude skill template into
`core/templates/roles/<role>.md` and let both adapters wrap it. This was not done yet on
purpose: with a single adapter there is no second consumer to shape the split.
