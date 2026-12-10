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

Heavy uses a complete resume draft instead of the diff/skill-plan pipeline. It
reauthors the profile, skills, and bullets in every existing experience and project
entry for the target role. Contact details, employer and project identity,
employment dates, education, certifications, languages, and awards stay fixed.
Heavy can expand selected work/project bullet sets, so page-fit settings are
checked after the rewrite instead of locking the selected bullet count.

The backend generates up to three drafts within the request deadline. The first
draft receives no duplicate copy of the source as a previous draft. Every valid
revision replaces the previous one; ATS scores, keyword coverage, and writing
findings provide feedback and trace diagnostics but never reject a draft. The
prompt asks for concrete target-role duties and outcomes in each bullet, rather
than minor paraphrases or keyword lists. The source sent to the model has blank
narrative fields, so the model fills each existing entry from the job requirements
without anchoring on old bullet wording. Job extraction asks for concise, atomic
skill labels rather than full requirement sentences. Heavy skips the older
master-only keyword injector and separate writing rewrite.

Local Heavy traces are enabled by default; set `CAPTURE_HEAVY_PROMPT_TRACES=false`
to disable them. The backend only honors capture when bound to loopback, using a
localhost frontend and SQLite. It writes
private JSONL files to `apps/backend/data/heavy_prompt_traces/`, including pipeline
stage starts and durations, each model request and raw model output, and
`heavy_decision` events. These traces can contain resume data and prompts; the
folder is gitignored. Preview records persist their strategy so confirmation
retains Heavy restructuring; the nullable column is migrated automatically for
SQLite/PostgreSQL.

**Heavy+** adds an interview before that rewrite. It researches the company through the configured LLM provider's web-search tool, shows an offer/CV analysis with sources and asks 5–8 tailored questions with A/B/C answer statements. It waits for the candidate's selections before generating the CV, then passes that analysis to the writer with the offer, CV and accepted answers. Analysis guides relevance and wording; candidate claims still require source evidence. Heavy+ uses the same Heavy fact check, preview and confirmation flow.
