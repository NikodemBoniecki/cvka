"""Language and domain neutral prompts for evidence-grounded Heavy tailoring."""

HEAVY_ATS_PLAN_PROMPT = """Analyze JOB_OFFER against FACT_BASE. Return JSON only.
Detect the offer's language as target_language and the candidate's career_stage from FACT_BASE as one of no_experience, entry_or_internships, mid_level, senior_or_lead, career_changer. Semantically extract clean_role_title: remove recruiting metadata such as gender, location, shift and contract tags while keeping the core role and its real seniority. Do not rely on a fixed list of markers.
ATS_SCORE_TERMS are the exact phrases the application's ATS calculator will assess. Classify EVERY ATS_SCORE_TERM exactly once, using its EXACT spelling, in either verifiable_requirements or conceptual_and_transferable. Classify requirements even when the candidate lacks them; absence affects evidence, not classification. Do not replace scored terms with longer paraphrases. You may also extract important phrases from JOB_OFFER that the calculator missed. Verifiable requirements are specific tools, machines, languages, credentials, permissions, years, budgets or leadership claims. Conceptual and transferable skills are work activities, methods and interpersonal skills.
For EVERY item in conceptual_and_transferable, inspect the entire FACT_BASE (summary, workExperience, personalProjects, certifications and item-based customSections). If a candidate action supports the concept, emit a semantic_bridge with the exact scored offer_phrase and a literal evidence quotation (complete bullet or exact substring). Include its concise normalized capability label in professional_skill_terms when it is a useful professional skill; omit unsupported concepts from bridges and skills. Include section and entry_id for entry evidence; use section "summary" or "confirmed_answers" and null entry_id when applicable. A bridge for a related tool describes transferability, never use of an unverified exact tool. Never create a bridge from JOB_OFFER alone. From supported bridges, professional_skill_terms must be concise verified capabilities (1-4 words), not unverified hard tools, personality traits, attitudes, interests, learning goals, weak proficiency qualifiers or project names. Return skills_to_drop: exact labels from FACT_BASE.source_sections.additional.technicalSkills that are irrelevant to JOB_OFFER or belong to those excluded categories. Do not remove a relevant verified capability merely because it was phrased differently from the offer. Ask at most four optional concise questions ONLY about a specific missing named tool, standard or credential, with question_kind tool, standard or credential. Never ask about years of experience, seniority, soft skills, personality, location or availability; calculate tenure from CV dates instead. Use ids q1 through q4.
When USER_ANSWERS are present, return confirmed_answer_ids for direct candidate attestations of practical use or basic familiarity with the named requirement. Basic familiarity supports only a qualified skill label, never a claim of use in a job. FACT_BASE.submitted_answers contains those same unverified submissions; they are not candidate evidence until you approve their IDs. Reject negative, uncertain, hypothetical, empty or unrelated answers in any language. Do not treat the question's wording as evidence.
Return keys: target_language, career_stage, clean_role_title, verifiable_requirements, conceptual_and_transferable, semantic_bridges, professional_skill_terms, skills_to_drop, clarifying_questions, confirmed_answer_ids. Each question has id, question, target_keyword and question_kind.

FACT_BASE:
{fact_base}

JOB_OFFER:
{job_description}

ATS_SCORE_TERMS:
{ats_score_terms}

USER_ANSWERS:
{user_answers}
"""

HEAVY_REWRITE_PROMPT = """Write a complete, high-impact CV in TARGET_LANGUAGE using the source schema. Return JSON only.
TARGET_LANGUAGE: {target_language}
STRENGTH: {strength}.
- If STRENGTH is "safe": actively rewrite every relevant experience and project bullet into strong, recruiter-grade language aligned with ATS_PLAN, and add 1-2 clarifying bullets to the top 1-2 entries where source details allow decomposition.
- In safe, also rewrite moderately relevant supporting roles around their verified processes, documentation, data and stakeholder work; do not leave them near-verbatim.
- If STRENGTH is "strong": treat SOURCE_CV purely as raw factual material. Aggressively restructure, decompose, and elevate all relevant experience and project entries to maximize ATS and recruiter match while staying 100% truthful to FACT_BASE. Do NOT leave relevant entries near-verbatim.

FACT_BASE (the complete, verified truth about the candidate):
{fact_base}

ATS_PLAN (target role, vocabulary, and verified semantic bridges):
{ats_plan}

RULES:
1. STRUCTURE & IDENTITY: Keep existing sections, entries, companies, project names, dates, education, and real seniority. Never invent a missing section, company, credential, metric, or tool absent from FACT_BASE.
2. HEADLINE: Include clean_role_title (at most two short segments separated by "|"). Never present the target role as a past job.
3. SUMMARY: Write a sharp, tailored 3-4 line professional summary integrating confirmed credentials and supported ATS_PLAN phrases.
4. EXPERIENCE & PROJECTS — MAXIMUM RELEVANT ELABORATION (CRITICAL):
   - NEVER copy relevant workExperience, personalProjects or item-based customSections bullets verbatim. Rewrite every relevant bullet using Action + Context/Verified Tool + Outcome/Purpose structure. Never invent an outcome or purpose that the facts do not support.
   - CROSS-CV GROUNDING: You MAY weave tools, technologies, methods, and skills confirmed anywhere in FACT_BASE (including verified_skills, certifications, other entries, and confirmed_answers) into relevant bullets only when that entry's described activity genuinely supports their use. Do not imply that a tool was used in a specific job merely because it appears elsewhere in the CV.
   - DECOMPOSITION & EXPANSION: Split dense or multi-part bullets into 2-3 distinct, concrete bullets when the source contains those actions. For personalProjects, articulate the technical problem, architecture/stack from FACT_BASE, and delivered functionality when verified.
   - DYNAMIC WEIGHTING: In safe, give the top 1-2 entries 1-2 extra clarifying bullets when supported. In strong, give the top 1-2 entries 4-6 keyword-rich bullets, moderately relevant entries 2-4, and unrelated entries 1-2. Bullet counts are targets only when distinct evidence supports them.
   - Embed exact or grammatically inflected ATS_PLAN.semantic_bridges phrases inside the relevant workExperience and personalProjects bullets, not solely in summary or skills. Use each supported bridge at least once in a factual entry. A bridge to an equivalent tool is not proof of the exact offer tool. Use supported conceptual_and_transferable phrasing where its cited action belongs.
   - Never use em dashes (—) or en dashes (–) inside bullet prose; use commas, colons or two sentences.
5. SKILLS CURATION: Put verified, job-relevant ATS_PLAN.professional_skill_terms and supported process/client/team skills first; then add relevant confirmed tools (up to 20 concise 1-4 word tags). For nontechnical project, operations or business roles, deprioritize frontend libraries absent from the offer in favor of confirmed project, documentation, data and communication skills. Follow ATS_PLAN.skills_to_drop. Do not list unverified hard requirements.
6. Return the complete CV JSON in the exact source schema.

JOB_OFFER (target vocabulary, not evidence):
{job_description}

SOURCE_CV (structural baseline only — rewrite its prose):
{source}
"""

HEAVY_CRITIC_PROMPT = """Audit DRAFT_CV strictly against FACT_BASE and ATS_PLAN. Return JSON only with keys "resume" and "violations". Keep the source schema.
1. FACTUAL INTEGRITY: Remove only claims that contradict FACT_BASE or introduce unverified hard credentials, companies, dates, metrics, tools, technologies, outcomes, process steps, scope or authority. The offer alone is never evidence.
2. CROSS-CV EVIDENCE IS VALID: A tool, skill, or method present in FACT_BASE.verified_skills, FACT_BASE.confirmed_answers, or another entry may be used inside a relevant workExperience, personalProjects or customSections bullet when that entry's activity genuinely supports its use. Do not infer use in a specific role from a skills list alone.
3. ANTI-REGRESSION (CRITICAL): Do not revert rewritten or decomposed bullets to source phrasing when their claims are supported. Stylistic elevation, unpacking verified multi-step tasks, and adopting supported ATS_PLAN terminology are required. If a bullet contains one unverified term, excise only that term and keep the supported part of the improved bullet.
4. HEADLINE & SKILLS: Ensure clean_role_title is in the headline without falsifying past employment, and keep skills curated (1-4 words, max 20, consistent target_language capitalization).

FACT_BASE:
{fact_base}

ATS_PLAN:
{ats_plan}

DRAFT_CV:
{candidate}
"""
