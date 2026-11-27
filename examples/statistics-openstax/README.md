# Statistics (OpenStax), chapters 1–3: a real-material example

A real, openly licensed textbook used to test the generator end to end on material that was
not written for this kit: a typeset PDF of 228 pages whose **answer keys live inside the book**
(a "Solutions" section at the end of each chapter) and whose **printed page numbers differ from
the PDF page numbers**.

```
material/statistics-ch01-03.pdf   chapters 1–3 of the book (see ATTRIBUTION.md)
```

What it exercises:

- inventory of a single large PDF with a text layer (no separate key files to find by name);
- locating the per-chapter "Solutions" sections and keeping them apart as keys;
- mapping printed pages to PDF pages (in this excerpt, printed page 232 is PDF page 228);
- sections per chapter (1.1, 1.2, ...) as study segments, "Practice" and "Homework" as exercises;
- a course in a language different from the material's (the material is in English; the
  learner can choose any language).

To try it, load the kit as a plugin and ask the generator, for example:

> Generate a course from `examples/statistics-openstax/material` into `<an empty folder outside this repository>`.

The material is © 2020 Texas Education Agency, published by OpenStax, licensed CC BY 4.0. It
is **not** covered by this repository's license; see [`ATTRIBUTION.md`](ATTRIBUTION.md).
