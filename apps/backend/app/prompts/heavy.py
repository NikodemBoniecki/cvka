"""Language and domain neutral prompts for evidence-grounded Heavy tailoring."""

HEAVY_ATS_PLAN_PROMPT = """Analyze JOB_OFFER against FACT_BASE. Return JSON only.
Detect the offer's language as target_language and the candidate's career_stage from FACT_BASE as one of no_experience, entry_or_internships, mid_level, senior_or_lead, career_changer. Semantically extract clean_role_title: remove recruiting metadata such as gender, location, shift and contract tags while keeping the core role and its real seniority. Do not rely on a fixed list of markers. Return an empty string if the posting states no role title.
ATS_SCORE_TERMS are the exact phrases the application's ATS calculator will assess. Classify EVERY ATS_SCORE_TERM exactly once, using its EXACT spelling, in either verifiable_requirements or conceptual_and_transferable. Classify requirements even when the candidate lacks them; absence affects evidence, not classification. Do not replace scored terms with longer paraphrases. You may also extract important phrases from JOB_OFFER that the calculator missed. Verifiable requirements are specific tools, machines, languages, credentials, permissions, years, budgets or leadership claims. Conceptual and transferable skills are work activities, methods and interpersonal skills.
For EVERY scored requirement in all categories except logistics_and_conditions, inspect the entire FACT_BASE, including work, projects, education, languages, certifications and skills. Emit a semantic_bridge only when a literal quotation from the candidate's source supports it. Each semantic_bridges object MUST use keys "offer_phrase" (exact ATS_SCORE_TERM), "verified_cv_evidence" (literal source quote), "section", and "entry_id" (null when absent). Do not use keys "requirement" or "quote". Behavioral traits may be supported indirectly by concrete actions such as independently implementing a system, running an activity, or coordinating departments; never infer a trait from the offer alone. A related tool supports transferability, never verified use of the exact missing tool. Separate verified skills into technical_skill_terms (tools, systems, programming languages, technologies, concrete domain knowledge and specialist methods) and soft_skill_terms (communication, teamwork, coordination, customer service, training, workshop facilitation, onboarding, leadership and other people-focused or behavioral capabilities). Keep each label concise and supported by FACT_BASE. Classify activities such as training employees or coordinating departments as soft skills unless they name a concrete technical method or tool. Do not put soft skills or general work activities in technical_skill_terms. Return skills_to_drop as exact source skill labels irrelevant to this offer. Return entry_budgets for every work, project and item-based custom entry as objects with section, entry_id and bullets: 3-5 for core entries, 2-3 for transferable entries and 1-2 for unrelated entries. Respect TARGET_PAGES and keep wording dense rather than padding bullets. Students and recent graduates with target-domain projects or certificates are entry_or_internships, not career_changer; reserve career_changer for established careers in another domain. Leave clarifying_questions empty. The application builds a complete checklist of missing offer skills across any CV and offer. Calculate tenure from CV dates rather than asking about it.
When USER_ANSWERS are present, return confirmed_answer_ids for direct candidate attestations of practical use or basic familiarity with the named requirement. Basic familiarity supports only a qualified skill label, never a claim of use in a job. FACT_BASE.submitted_answers contains those same unverified submissions; they are not candidate evidence until you approve their IDs. Reject negative, uncertain, hypothetical, empty or unrelated answers in any language. Do not treat the question's wording as evidence.
Return keys: target_language, career_stage, clean_role_title, verifiable_requirements, conceptual_and_transferable, semantic_bridges, technical_skill_terms, soft_skill_terms, skills_to_drop, entry_budgets, clarifying_questions, confirmed_answer_ids. The application supplies the question list independently of this planning response.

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

HEAVY_REWRITE_PROMPT = """Write a complete, high-impact CV in TARGET_LANGUAGE using the schema and field values in FACT_BASE.source_sections. Return JSON only.
TARGET_LANGUAGE: {target_language}
Rewrite relevant experience and project bullets into compact Action + verified context/tool + purpose statements.
Follow ATS_PLAN.entry_budgets for every entry. Never pad unrelated roles or split one factual action into trivial bullets.

FACT_BASE (the complete, verified truth about the candidate; source_sections is the full structural baseline, while the other fields index its supported evidence):
{fact_base}

ATS_PLAN (target role, vocabulary, and verified semantic bridges):
{ats_plan}

RULES:
1. STRUCTURE & IDENTITY: Keep existing sections, entries, companies, project names, dates, education, and real seniority. Translate work titles faithfully into TARGET_LANGUAGE while preserving their actual level and function; never replace one with the target job title. Never invent a missing section, company, credential, metric, or tool absent from FACT_BASE.
2. HEADLINE: Include clean_role_title (at most two short segments separated by "|"). Never present the target role as a past job.
3. SUMMARY: Write a sharp, tailored 3-4 line professional summary integrating confirmed credentials and supported ATS_PLAN phrases.
4. EXPERIENCE & PROJECTS — MAXIMUM RELEVANT ELABORATION (CRITICAL):
   - Rewrite relevant workExperience, personalProjects and item-based customSections bullets using Action + Context/Verified Tool + Outcome/Purpose structure. Never invent an outcome or purpose that the facts do not support.
   - CROSS-CV GROUNDING: You MAY weave tools, technologies, methods, and skills confirmed anywhere in FACT_BASE (including verified_skills, certifications, other entries, and confirmed_answers) into relevant bullets only when that entry's described activity genuinely supports their use. Do not imply that a tool was used in a specific job merely because it appears elsewhere in the CV.
   - Compress low-relevance roles to one or two factual bullets. Keep high-relevance entries within their assigned budget. Never add filler to reach a target.
   - Embed exact or grammatically inflected ATS_PLAN.semantic_bridges phrases inside the relevant workExperience and personalProjects bullets, not solely in summary or skills. Use each supported bridge at least once in a factual entry. A bridge to an equivalent tool is not proof of the exact offer tool. Use supported conceptual_and_transferable phrasing where its cited action belongs.
   - Never use em dashes (—) or en dashes (–) inside bullet prose; use commas, colons or two sentences.
5. SKILLS CURATION: Keep additional.technicalSkills for tools, systems, technologies, domain knowledge and specialist methods. Keep additional.softSkills for supported people-focused and behavioral capabilities such as communication, customer service, training, onboarding, teamwork and coordination. Use ATS_PLAN.technical_skill_terms and ATS_PLAN.soft_skill_terms in their matching fields; never put soft skills in technicalSkills. Deduplicate semantically and limit each field to 20 concise items. Preserve distinct specific tools such as PostgreSQL and SQLite; remove redundant umbrella labels such as SQL when specific tools already express them. Follow ATS_PLAN.skills_to_drop. Do not list unverified hard requirements.
6. Return the complete CV JSON in the exact source schema.

JOB_OFFER (target vocabulary, not evidence):
{job_description}
"""

HEAVY_CRITIC_PROMPT = """Audit the ENTIRE DRAFT_CV in the context of the ENTIRE FACT_BASE. Return JSON only with keys "resume" and "violations". Keep the source schema. If violations is empty, resume MUST be identical to DRAFT_CV. Each violation must identify a concrete unsupported claim and its path. Never edit style, paraphrases, sentence length or supported facts.
1. FACTUAL INTEGRITY: Remove only claims that contradict FACT_BASE or introduce unverified hard credentials, companies, dates, metrics, tools, technologies, outcomes, process steps, scope or authority. The offer alone is never evidence.
2. CROSS-CV EVIDENCE IS VALID: A tool, skill, or method present in FACT_BASE.verified_skills, FACT_BASE.confirmed_answers, or another entry may be used inside a relevant workExperience, personalProjects or customSections bullet when that entry's activity genuinely supports its use. Do not infer use in a specific role from a skills list alone.
3. ANTI-REGRESSION (CRITICAL): Do not revert rewritten or decomposed bullets to source phrasing when their claims are supported. Stylistic elevation, unpacking verified multi-step tasks, and adopting supported ATS_PLAN terminology are required. If a bullet contains one unverified term, excise only that term and keep the supported part of the improved bullet.
4. HEADLINE & SKILLS: Ensure clean_role_title is in the headline without falsifying past employment. Keep technicalSkills for tools, technologies, domain knowledge and specialist methods; keep softSkills for supported people-focused capabilities such as communication, customer service, training, onboarding, teamwork and coordination. Do not mix the categories. Keep each label to 1-4 words and each list to max 20 items, using consistent target_language capitalization.
5. LOCALIZED TITLES: A faithful translation of an existing work title is allowed. Preserve the actual role, seniority, employer, and dates; never substitute the target job title for a past role.

FACT_BASE:
{fact_base}

ATS_PLAN:
{ats_plan}

DRAFT_CV:
{candidate}
"""
