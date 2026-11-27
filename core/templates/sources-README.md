# sources/ — material derived from the course material, unit by unit

The original material stays where it is (`{{material_root}}`) and is never modified. This
folder holds what was extracted from it, **only for the {{units}} already reached**: extraction
is incremental, one {{unit}} at a time, when the learner gets there.

```
sources/
  units.yaml               the unit index (written by `{{tool}} units ...`)
  units/<unit id>/
    text.md                the unit's text or transcript, verified against the source
    exercises.md           exercises with numbered gaps/items, WITHOUT answers
    notes.md               ambiguities and traps found in the exercises (written at extraction time)
```

What each {{unit}} introduces (its `ceiling`: the concepts, structures or vocabulary that may be
demanded once it is studied) is stored in the index, not in a loose file:
`{{tool}} units set <unit id> ceiling "[first concept, second concept]"`.

Answer keys are **not** here: they live in `keys/<unit id>/`, apart, so that opening an
exercise file can never show an answer.

Rules that come from experience:

- **Locate with the text layer, quote from the image.** OCR text contains errors. Anything
  quoted to the learner (a sentence for a card, an exercise, a key) is checked against the page
  image first (`{{tool}} pdf pages FILE FIRST LAST`).
- **Page numbers are PDF page numbers.** The printed number differs by an offset that is not
  constant. Use `{{tool}} units page MATERIAL PRINTED`; if it answers `estimate`, verify on the
  image and save the result with `{{tool}} units anchor MATERIAL PRINTED PDF`.
- **Unknown stays null.** A missing page or time boundary is `null` until verified. Never
  interpolate: an approximate value without a mark is worse than no value.
- **Facts are verified, not remembered.** Before deciding with a fact about the material (what a
  unit contains, a page, a count), check it against the index, the key or the page image.
