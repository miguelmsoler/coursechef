# sources/units.yaml

What the course contains. Written by `study.py units ...`; read with `unit show` / `unit list`.

```yaml
meta:
  material_type: book            # as guessed by the inventory, confirmed by the generator
  notes: ["..."]
  page_maps:                     # verified printed-page -> PDF-page anchors, per material
    textbook:
      - {printed: 1, pdf: 6, verified: true}
      - {printed: 61, pdf: 65, verified: true}
units:
  - id: "03"                     # string; stable for the life of the course
    title: Eating and drinking
    order: 3                     # unique integer; defines the sequence
    hand_edited: false           # true: a merge never touches this unit
    extracted: false             # set by the prepare skill when sources/units/03/ is ready
    est_days: {min: 4, max: 5}
    ceiling: []                  # what this unit introduces; the level ceiling is built from these
    segments:
      - {id: A, title: At the bar, pages: [20, 23], verified: true,
         audio: {file: audio/l03.mp3, start_s: 0.0, end_s: 117.6, verified: true}}
    resources:
      - {role: text, path: book.pdf, pages: [20, 31], verified: true}
      - {role: key, path: book.pdf, pages: [127, 128], verified: false}
```

- Resource `role`: `text`, `exercises`, `key`, `audio`, `video`, `subtitles`, `transcript`,
  `notes`, `other`. `pages` are PDF page numbers, `[first, last]`.
- **Merge rules** (`units merge --proposal FILE`): a unit with `hand_edited: true` is kept
  whole; known data is never replaced by nothing; a mapping with `verified: true` is never
  replaced by an unverified one; `extracted`, `ceiling` and `notes` keep their existing value;
  verified page anchors always win; units missing from the proposal are kept (unless
  `--prune`, which still spares hand-edited ones). Merging the same proposal twice changes
  nothing.
- **Page maps**: `units page MATERIAL PRINTED` answers `exact` only on an anchor or between two
  anchors with the same offset; otherwise `estimate`, to be checked on the page image and saved
  with `units anchor`. Unknown stays `null`; nothing is interpolated silently.
- Fields of a segment are set with `units set UNIT FIELD VALUE --segment SEGMENT` (segment ids
  may contain dots).
