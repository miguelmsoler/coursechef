# languages module

For natural languages studied from a textbook, usually with audio. What every language course
gets, through `scaffold`: the defaults in `module.yaml` (sources, criteria, protocol, error tags,
`module_config.languages`) and the method text in `fragments/`, inserted into the course's
instructions and skills.

Everything else is **knowledge the course generator consults only for a language course**:

```
recipe/     how to set up listening, synthesised audio, dictation, pronunciation, notation,
            cards and the audio review queue; start with recipe/00-overview.md
examples/   small Python scripts the generator copies into <course>/scripts/ when the course
            needs them, adapted by data (course.yaml, data/phonetics.yaml), with tests/
schemas/    data/phonetics.yaml and state.modules.languages
```

The kit never runs the examples (only their tests, in `uv run --with pytest -m pytest`), and a course that is
not a language course receives none of this.
