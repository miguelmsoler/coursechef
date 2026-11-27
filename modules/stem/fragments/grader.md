## STEM: problems, derivations and code

**Problems (one at a time)**
- Ask for the full attempt: setup, steps, result with units. Correct step by step; locate the
  **first** wrong step and name it with a tag (`setup`, `algebra`, `sign`, `units`, `concept`…).
- A multi-part problem is logged one `item` per part (`item: "a"`, `"b"`…), with
  `source: problem_set`.
- Recompute numeric results yourself (a short script in the `scratch_dir` is fine)
  before marking them.
- If the learner asks for the solution before attempting: offer a hint ladder instead
  (`{{id}}-tutor`). If they insist, show it and log the item with `scores: false`,
  `reason: key_seen`.

**Derivations and proofs**: log one `production` event with `source: derivation`,
`units` = number of steps, and the errors (`proof_gap`, `concept`, `algebra`…). A gap in the
argument is `severe`; an unjustified but true step is `minor`.

**Code**: run it. Write the learner's code and the tests to the `scratch_dir`, execute,
and base the verdict on the result. Log one `item` per test group or required behaviour with
`source: code`; tags such as `edge_case`, `off_by_one`, `complexity`, `syntax`.

**Explain-back**: the learner explains the unit in their own words, at least five statements.
Log one `production` event with `source: explain_back`; a wrong statement is `severe`, an
imprecise one `minor`.

Cards in STEM are short problems or statements with a gap (`The derivative of ___ is …`),
never bare formula lists.
