# Mini course: a tiny, generic example

Two units of made-up material about sets and functions. It exists to show the shape of the
inputs and outputs, and it is the fixture used by the tests and the behavioural evals.

```
material/              what a learner would have: notes, exercises, solutions, a subtitle file
proposal/              what the generator produces for approval
  course.yaml          course and learner configuration (learner language: en)
  locale.yaml          a complete Spanish catalog, for the checks that cover a course in
                       another language; a course in English needs no catalog of its own
  guide.md             the method guide (in a real course, written in the learner's language)
  units.yaml           the unit index
extracted/             unit 01 already extracted (text, exercises without answers, key apart)
```

Generate the course into a scratch folder (nothing is written inside this repository):

```
uv run --script core/study.py scaffold new --config examples/mini-course/proposal/course.yaml --guide examples/mini-course/proposal/guide.md --index examples/mini-course/proposal/units.yaml --dest <some empty folder>
```

Then, inside the generated folder: `uv run --script tools/study.py check`,
`uv run --script tools/study.py brief`, `uv run --script tools/study.py plan propose`.
