<div align="center">

[![CVKA by 221 Studio](assets/cvka-header.svg)](https://221studio.pl/)

# CVKA

**CVKA is an open-source CV and resume builder by Nikodem Boniecki and 221 Studio.** Tailor a master resume to job descriptions, review AI-assisted edits, and export polished PDFs.

[221 Studio](https://221studio.pl/) · [GitHub repository](https://github.com/NikodemBoniecki/cvka) · [Setup guide](SETUP.md)

**English** | [Español](README.es.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [Português (BR)](README.pt-BR.md)

</div>

## What CVKA does

1. Upload or create a master resume.
2. Add a job description and tailor your resume for the role.
3. Review content, ATS checks, and keyword coverage.
4. Export the finished resume as a PDF.

CVKA runs locally with a FastAPI backend, Next.js frontend, and SQLite database. Configure a hosted AI provider or use a local model. The app does not require a user account.

## Quick start

See [SETUP.md](SETUP.md) for prerequisites and full instructions. With Docker installed:

```bash
git clone https://github.com/NikodemBoniecki/cvka.git
cd cvka
docker compose up --build
```

Open <http://localhost:3000>.

## Links

- [221 Studio](https://221studio.pl/)
- [CVKA source code and issue tracker](https://github.com/NikodemBoniecki/cvka)
- [Apache 2.0 license](LICENSE)
- [Third-party attribution](NOTICE)

### Heavy rewrite behavior

Heavy uses a complete resume draft instead of the diff/skill-plan pipeline. It can
rewrite, combine, split and expand experience bullets and infer plausible methods,
tools and transferable tasks from their context. Identity, employment dates,
education and formal qualifications remain protected. Other strategies retain
verified diffs. Explicit bullet-selection limits still constrain the selected rows.

The backend generates up to three drafts within the request deadline. Each draft
is preserved and scored with the same deterministic ATS calculation used by the
app; missing keywords and writing findings feed the next revision. A draft cannot
replace the current best if it adds hard writing findings. Otherwise, a higher
score wins; a tie only wins when it reduces hard findings. An exact repeat stops
the loop early. ATS phrase matching also tolerates constrained inflectional word
endings in backend scoring and UI coverage. This is bounded optimization, not a
guarantee of a perfect score or independent verification of inferred claims.
Heavy skips the older master-only keyword injector and separate writing rewrite.

With `CAPTURE_HEAVY_PROMPT_TRACES` enabled, private JSONL traces also contain
`heavy_decision` events: baseline, accepted/rejected candidates, repaired paths,
selection and final output/score (after page fitting), including hard finding rule
and path details. Traces and resume data remain gitignored. Preview records persist
their strategy so confirmation retains heavy restructuring; the nullable column
is migrated automatically for SQLite/PostgreSQL.
