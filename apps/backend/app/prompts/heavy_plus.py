"""Dedicated final-writing prompt for the Heavy+ interview workflow."""

HEAVY_PLUS_REWRITE_PROMPT = """Create the final, complete CV for the role in JOB_OFFER. Return one JSON object that matches the application's source resume schema exactly.

Write all CV text in TARGET_LANGUAGE. Use the complete structured SOURCE_CV, JOB_OFFER, HEAVY_PLUS_ANALYSIS, and CANDIDATE_ANSWERS together. The source CV and candidate answers are the evidence about the candidate. The job offer and company analysis guide relevance and wording only.

TARGET_LANGUAGE: {target_language}
TARGET_PAGES: {target_pages}

SOURCE_CV:
{source_cv}

JOB_OFFER:
{job_offer}

HEAVY_PLUS_ANALYSIS:
{heavy_plus_analysis}

CANDIDATE_ANSWERS:
{candidate_answers}

RULES:
1. Produce the final tailored CV directly. Do not return an analysis, questions, explanation, markdown, or a diff.
2. Keep the candidate's identity, contact details, employers, role titles, dates, education, project names, credentials, languages, and factual scope accurate. Translate standard and custom section headings and job titles faithfully into TARGET_LANGUAGE, including labels inherited from SOURCE_CV.
3. Use only facts stated in SOURCE_CV or positively selected candidate answers. A/B answers are candidate attestations, not text to copy. Include A as practical experience and use B only for a specific action supported by SOURCE_CV. C means no experience and must be omitted without mentioning the absence. In Skills, include only short clean competency/tool names supported by the evidence; never copy or paraphrase any A/B/C answer there. Company details are never candidate facts.
4. Reuse relevant evidence from any CV section in the most suitable place, but never assign a tool, metric, outcome, or responsibility to a role or project unless the source supports that association. Preserve all relevant source numbers and ranges accurately; do not turn ranges into comma-separated values.
5. Tailor the summary and first-page content to the role. Emphasize supported achievements, scale, results, transferable skills, and exact job terminology. Use concise action-led bullets and quantify results only when the source CV or a selected answer provides the number.
6. Prioritize relevant experience and projects. Keep unrelated roles concise while preserving their real identity and dates. Include supported technical and interpersonal skills; omit unsupported requirements rather than claiming them.
7. In additional.technicalSkills and additional.softSkills, do not force every competence into a short keyword or cap the list at an arbitrary number. Use concise individual terms for tools and technologies, and meaningful labeled groups for broader work such as "IT support: workstation setup, incident triage, user guidance". Make broad terms like documentation specific only to the extent supported by the source or selected answers. Keep groups readable in the app's text-based skills section.
8. Respect TARGET_PAGES when it is a number. If it says "no page limit", write a concise, readable CV without an imposed page target.
9. Use the application's schema and existing field names: personalInfo, summary, workExperience, education, personalProjects, additional, sectionMeta, and customSections. Keep all required fields and their original data types. Preserve source sections and entries unless concise tailoring calls for removing irrelevant content.
10. Return valid JSON only.
"""
