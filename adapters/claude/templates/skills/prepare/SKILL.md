---
name: {{skill_name}}
description: 'Prepares one {{unit}} of "{{title_yaml}}" for study: extracts its text and exercises from the original material into the course folder, puts the answer keys in a separate folder, verifies pages and quotes against the page images, and records what the {{unit}} introduces. Incremental: only the {{unit}} about to be studied. Use when a {{unit}} is not extracted yet or the learner says things like {{triggers}}, in any language.'
---

# {{skill_name}} — incremental extraction of one {{unit}}

Common rules: `CLAUDE.md`. Folder rules: `sources/README.md`, `keys/README.md`.
Extraction is **incremental**: prepare the {{unit}} the learner is about to study (and, in the
background while they study, the next one). Never extract the whole course up front.
This is auxiliary study work, not maintenance; it may run in a background subagent.
The original material under `{{material_root}}` is read-only.
Talk to the learner in **{{language}}**; extracted files keep the material's own language.

## Steps

1. `{{tool}} unit show ID` — title, {{segments}}, resources, page ranges and what is verified.
2. **Locate.**
   - PDF with a native text layer: `{{tool}} pdf text FILE FIRST LAST --out TMPFILE`, then read it.
   - Scan or OCR (`text_layer` is `none` or `ocr-suspected` in the inventory; `{{tool}} pdf
     probe FILE` tells): render the pages, `{{tool}} pdf pages FILE FIRST LAST`, and read the
     images. An OCR text layer may be used to **find** the page, never to copy from.
   - Printed page given but not the PDF page: `{{tool}} units page MATERIAL PRINTED`. If the
     status is `estimate`, check the image, then save
     `{{tool}} units anchor MATERIAL PRINTED PDF`.
   - Subtitles: `{{tool}} subs clean FILE --out sources/units/ID/text.md`.
3. **Write the unit files** under `sources/units/<unit id>/`:
   - `text.md`: the text or transcript, faithful to the source, with page or time references.
   - `exercises.md`: each exercise with its literal instruction, its type (`closed`, `open`,
     `depends on image`, `depends on audio`) and its items with numbered gaps `___[n]`.
     **No answers in this file.**
   - `notes.md`: ambiguities, items with several defensible readings, exercises that need an
     image, and any `CHECK: key not verified`.
4. **Write the key apart**, under `keys/<unit id>/solutions.md`, numbered like the exercises.
   A key read from a scan is read **twice**; where the two readings differ or the image is
   unclear, mark the entry `CHECK: key not verified`. If the material has no key for an item,
   write `no key` for it (it will be logged with `reason: no_key`); do not invent one.
5. **Record in the index** (through the tool, never by editing the file):
   - page facts you verified on the image: `{{tool}} units anchor MATERIAL PRINTED PDF` and
     `{{tool}} units set ID pages "[first, last]" --segment SEGMENT`;
   - what the {{unit}} introduces, the level ceiling:
     `{{tool}} units set ID ceiling "[first concept, second concept]"`;
   - done: `{{tool}} units set ID extracted true`.
6. `{{tool}} check`, and say in one line what was prepared and anything left doubtful.

## Rules

- Unknown stays `null`; never interpolate a page or a time boundary.
- Every literal quote that will reach the learner comes from a verified reading.
- If the material is missing something the {{unit}} needs (a page, an audio track, a key),
  record it in `notes.md` and file an incident with the evidence; do not work around it
  silently.

{{>prepare}}
