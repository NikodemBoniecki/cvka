# Resume template design references

CVKA's additional print-first designs are original implementations of broadly used
resume layout patterns. The reference repositories below informed the collection;
CVKA does not copy their HTML, CSS, screenshots, sample content, or assets.

## References consulted

- [JSON Resume themes gallery](https://jsonresume.org/themes) — community gallery of
  resume renderings and layout ideas. Individual themes have their own authors and
  licenses; CVKA uses the gallery as a visual reference, not as a source of code.
- [cvfree](https://github.com/samuelbelo/cvfree) — MIT-licensed self-hosted builder
  with multiple print layouts, A4 and Letter output, and a shared content model.
- [open-resume](https://github.com/leochiu-a/open-resume) — MIT-licensed HTML/PDF
  resume builder with single-column, ledger, banner, compact, and dated layouts.
- [Deedy Resume](https://github.com/deedy/Deedy-Resume) — Apache-2.0 two-column
  LaTeX reference; CVKA's existing Deedy template already carries its attribution.
- [Readable Resume HTML](https://github.com/supertj/readable-resume-html) — MIT
  single-column HTML/CSS reference with selectable text and A4/Letter print output.

The new CVKA templates are implemented in `resume-a4-collection.tsx` and
`styles/a4-collection.module.css`. They use CVKA's resume data, section ordering,
preview, and Chromium PDF pipeline. The default paper size remains A4.
