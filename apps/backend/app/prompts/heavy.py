"""Language and domain neutral prompts for evidence-grounded Heavy tailoring."""

HEAVY_ATS_PLAN_PROMPT = """Analyze JOB_OFFER against FACT_BASE. Return JSON only.
Detect the offer's language as target_language and the candidate's career_stage from FACT_BASE as one of no_experience, entry_or_internships, mid_level, senior_or_lead, career_changer. Semantically extract clean_role_title: remove recruiting metadata such as gender, location, shift and contract tags while keeping the core role and its real seniority. Do not rely on a fixed list of markers.
ATS_SCORE_TERMS are the exact phrases the application's ATS calculator will assess. Classify EVERY ATS_SCORE_TERM exactly once, using its EXACT spelling, in either verifiable_requirements or conceptual_and_transferable. Classify requirements even when the candidate lacks them; absence affects evidence, not classification. Do not replace scored terms with longer paraphrases. You may also extract important phrases from JOB_OFFER that the calculator missed. Verifiable requirements are specific tools, machines, languages, credentials, permissions, years, budgets or leadership claims. Conceptual and transferable skills are work activities, methods and interpersonal skills.
For every scored requirement except logistics_and_conditions, inspect the entire FACT_BASE. For hard tools, technologies, systems, credentials, dates, numbers and other named facts, require literal evidence in FACT_BASE or an approved USER_ANSWER; never infer that a specific hard item was used. For behavioral_traits and conceptual_and_transferable requirements, a literal quotation is NOT required: map each supported phrase to one or two concrete work, project or item-based custom entries whose verified actions naturally demonstrate it. Do not leave an evidenced soft or conceptual requirement without an entry mapping merely because the source uses different words. Do not infer a trait from the offer alone.
Return semantic_bridges as objects with keys "offer_phrase" (exact ATS_SCORE_TERM), "verified_cv_evidence" (the supporting source fact, quoted or accurately paraphrased for soft/conceptual requirements), "section", "entry_id", and "supporting_answer_ids" (approved USER_ANSWER ids that support a hard requirement; otherwise an empty list). For soft/conceptual bridges, section and entry_id MUST identify a real source entry. For hard-item bridges, evidence must be literal and the location must identify its source. A candidate attestation with empty context may be mapped to one or two most relevant entry ids based on the verified activities in FACT_BASE; this mapping identifies where the attested skill best fits, but does not add unsupported details about how it was used. Basic familiarity can support only a qualified skill label, not a claim of practical use in an entry. A related tool supports transferability, never verified use of an exact missing tool. Do not use keys "requirement" or "quote".
Keep professional_skill_terms concise and supported by verified actions or approved answers. Return skills_to_drop as exact source skill labels irrelevant to this offer. Return entry_budgets for every work, project and item-based custom entry as objects with section, entry_id and bullets: allocate up to five bullets according to relevance and TARGET_PAGES; do not lower a relevant entry's budget solely because its source has fewer bullets. Return bullet_synthesis_plan as objects with section, entry_id, and bullets, where bullets is an ordered list of objects with "angle" (a distinct, concrete topic/perspective for that bullet) and "requirements" (exact relevant offer phrases). Provide one angle for every bullet in that entry's budget. Use different evidenced facets of a compound activity to cover distinct dimensions of the offer; keep angles grounded in the facts. Respect TARGET_PAGES and keep wording dense. Students and recent graduates with target-domain projects or certificates are entry_or_internships, not career_changer; reserve career_changer for established careers in another domain. Leave clarifying_questions empty. The application builds a complete checklist of missing offer skills across any CV and offer. Calculate tenure from CV dates rather than asking about it.
When USER_ANSWERS are present, return confirmed_answer_ids for direct candidate attestations of practical use or basic familiarity with the named requirement. Basic familiarity supports only a qualified skill label, never a claim of use in a job. FACT_BASE.submitted_answers contains those same unverified submissions; they are not candidate evidence until you approve their IDs. Reject negative, uncertain, hypothetical, empty or unrelated answers in any language. Do not treat the question's wording as evidence.
Return keys: target_language, career_stage, clean_role_title, verifiable_requirements, conceptual_and_transferable, semantic_bridges, professional_skill_terms, skills_to_drop, entry_budgets, bullet_synthesis_plan, clarifying_questions, confirmed_answer_ids. The application supplies the question list independently of this planning response.

FACT_BASE:
{fact_base}

JOB_OFFER:
{job_description}

ATS_SCORE_TERMS:
{ats_score_terms}

TARGET_PAGES:
{target_pages}

USER_ANSWERS:
{user_answers}
"""

HEAVY_REWRITE_PROMPT = """Write a complete, high-impact CV in TARGET_LANGUAGE using the source schema. Return JSON only.
TARGET_LANGUAGE: {target_language}
Re-architect relevant experience and project bullets from the verified facts using the target role's perspective. Write each bullet anew; do not merely reorder, lightly paraphrase or mirror one source bullet.
Follow ATS_PLAN.entry_budgets and ATS_PLAN.bullet_synthesis_plan for each entry. Write one bullet for every planned angle and use the full allocated budget for relevant entries, covering distinct facets while staying within verified facts.

FACT_BASE (the complete, verified truth about the candidate):
{fact_base}

ATS_PLAN (target role, vocabulary, and verified semantic bridges):
{ats_plan}

RULES:
1. STRUCTURE & IDENTITY: Keep existing sections, entries, companies, project names, dates, education, and real seniority. Never invent a missing section, company, credential, metric, or tool absent from FACT_BASE.
2. HEADLINE: Include clean_role_title (at most two short segments separated by "|"). Never present the target role as a past job.
3. SUMMARY: Write a sharp, tailored 3-4 line professional summary integrating confirmed credentials and supported ATS_PLAN phrases.
4. EXPERIENCE & PROJECTS — MAXIMUM RELEVANT ELABORATION (CRITICAL):
   - Rebuild relevant workExperience, personalProjects and item-based customSections bullets using the perspective of clean_role_title. Lead with the most relevant action, then explain its verified context, purpose or result. Reconstruct the sentence rather than performing a 1:1 paraphrase. You may state a logical business, operational or organizational purpose implied by the verified action, but never invent a measurable outcome.
   - UNPACKING: When a source fact contains several distinct actions, phases, responsibilities or outcomes, separate them into concise, non-redundant bullets when the entry budget and synthesis plan call for it. Each bullet must express a different supported facet; do not repeat one fact to fill space.
   - CROSS-CV GROUNDING: You MAY weave tools, technologies, methods, and skills confirmed anywhere in FACT_BASE (including verified_skills, certifications, other entries, and confirmed_answers) into relevant bullets only when that entry's described activity genuinely supports their use. Do not imply that a tool was used in a specific job merely because it appears elsewhere in the CV.
   - Compress low-relevance roles to one or two factual bullets. For other entries, use one distinct factual bullet per planned angle up to the assigned budget. Never add filler or repeat a claim to reach a target.
   - Integrate supported ATS_PLAN.semantic_bridges and USER_ANSWERS naturally into the main action, process or purpose of a bullet. Never append a skill phrase as a trailing clause after a comma. Use conceptual and behavioral language where the mapped action belongs. A bridge to an equivalent tool is not proof of the exact offer tool.
   - Do not claim a confirmed hard skill was used in a specific job merely because the candidate confirmed it. Use the planner's mapped entry only as a relevance placement; add no invented context, process or result beyond the candidate's answer.
   - Never use em dashes (—) or en dashes (–) inside bullet prose; use commas, colons or two sentences.
5. SKILLS CURATION: Put verified, job-relevant ATS_PLAN.professional_skill_terms and supported process, client and team skills first; then add relevant confirmed tools. Deduplicate semantically before limiting to 20 concise tags. Preserve distinct concrete skills when they represent different capabilities; remove broad labels that duplicate a more precise item. Follow ATS_PLAN.skills_to_drop. Do not list unverified hard requirements.
6. Return the complete CV JSON in the exact source schema.

JOB_OFFER (target vocabulary, not evidence):
{job_description}

SOURCE_CV (structural baseline only — rewrite its prose):
{source}
"""

HEAVY_CRITIC_PROMPT = """Audit the ENTIRE DRAFT_CV against the ENTIRE FACT_BASE. Return JSON only with keys "resume" and "violations". Keep the source schema. If violations is empty, resume MUST be identical to DRAFT_CV. Each violation must identify a concrete unsupported hard claim and its path. Never edit style, wording, paraphrases, sentence length or supported facts.
1. AUDIT SCOPE: Flag and remove only hard hallucinations: unsupported tools, technologies, systems, credentials, organizations, project names, dates, positions, numbers or metrics, and duties that have no reasonable basis in FACT_BASE or approved USER_ANSWERS. The job offer is not evidence. Do not flag a role-lens rewrite merely because its phrasing differs from the source.
2. ALLOWED INFERENCES — NEVER FLAG: (a) a logical business, operational or organizational purpose of a verified activity; (b) soft skills, ways of thinking, initiative, analysis, problem-solving or collaboration that reasonably follow from the described actions; (c) splitting one compound source fact into distinct bullets describing different verified aspects of the same entry; (d) synonyms or target-industry terminology from JOB_OFFER used to describe work the candidate actually performed. These are editorial synthesis, not new hard facts.
3. CROSS-CV EVIDENCE: A hard skill listed elsewhere in FACT_BASE does not establish that it was used in a specific role. A practical-use USER_ANSWER may be placed only where the planner mapped it; do not invent how or when it was used. Basic familiarity supports a qualified skill label only.
4. ANTI-REGRESSION: Preserve supported role-lens rewrites, decomposed bullets and target terminology. If a bullet contains a hard hallucination alongside supported content, remove or correct only the unsupported claim and preserve the supported wording and structure.
5. HEADLINE & SKILLS: Keep clean_role_title in the headline without falsifying past employment. Keep skills curated (1-4 words, max 20, consistent target_language capitalization); do not add unconfirmed hard skills.

FACT_BASE:
{fact_base}

ATS_PLAN:
{ats_plan}

DRAFT_CV:
{candidate}
"""
