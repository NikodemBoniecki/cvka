"""LLM prompt templates for resume processing."""

# Language code to full name mapping
LANGUAGE_NAMES = {
    "en": "English",
    "es": "Spanish",
    "zh": "Chinese (Simplified)",
    "ja": "Japanese",
    "pt": "Brazilian Portuguese",
    "fr": "French",
    "ko": "Korean",
    "pl": "Polish",
}


def get_language_name(code: str) -> str:
    """Get full language name from code."""
    return LANGUAGE_NAMES.get(code, "English")


# Schema with example values - used for prompts to show LLM expected format
RESUME_SCHEMA_EXAMPLE = """{
  "personalInfo": {
    "name": "John Doe",
    "title": "Software Engineer",
    "email": "john@example.com",
    "phone": "+1-555-0100",
    "location": "San Francisco, CA",
    "website": "https://johndoe.dev",
    "linkedin": "linkedin.com/in/johndoe",
    "github": "github.com/johndoe"
  },
  "summary": "Experienced software engineer with 5+ years...",
  "workExperience": [
    {
      "id": 1,
      "title": "Senior Software Engineer",
      "company": "Tech Corp",
      "location": "San Francisco, CA",
      "years": "Jan 2020 - Present",
      "description": [
        "Led development of microservices architecture",
        "Improved system performance by 40%"
      ],
      "descriptionStyles": ["bullet", "bullet"]
    }
  ],
  "education": [
    {
      "id": 1,
      "institution": "University of California",
      "degree": "B.S. Computer Science",
      "years": "2014 - 2018",
      "description": "Graduated with honors"
    }
  ],
  "personalProjects": [
    {
      "id": 1,
      "name": "Open Source Tool",
      "role": "Creator & Maintainer",
      "years": "Mar 2021 - Present",
      "description": [
        "Built CLI tool with 1000+ GitHub stars",
        "Used by 50+ companies worldwide"
      ],
      "descriptionStyles": ["bullet", "bullet"]
    }
  ],
  "additional": {
    "technicalSkills": ["Python", "JavaScript", "AWS", "Docker"],
    "languages": ["English (Native)", "Spanish (Conversational)"],
    "certificationsTraining": ["AWS Solutions Architect"],
    "awards": ["Employee of the Year 2022"]
  },
  "customSections": {
    "publications": {
      "sectionType": "itemList",
      "items": [
        {
          "id": 1,
          "title": "Paper Title",
          "subtitle": "Journal Name",
          "years": "Jun 2023",
          "description": ["Brief description of the publication"],
          "descriptionStyles": ["bullet"]
        }
      ]
    },
    "volunteer_work": {
      "sectionType": "text",
      "text": "Description of volunteer activities..."
    }
  }
}"""

# Schema for improve prompts - excludes personalInfo (preserved from original)
IMPROVE_SCHEMA_EXAMPLE = """{
  "summary": "Experienced software engineer with 5+ years...",
  "workExperience": [
    {
      "id": 1,
      "title": "Senior Software Engineer",
      "company": "Tech Corp",
      "location": "San Francisco, CA",
      "years": "Jan 2020 - Present",
      "description": [
        "Led development of microservices architecture",
        "Improved system performance by 40%"
      ],
      "descriptionStyles": ["bullet", "bullet"]
    }
  ],
  "education": [
    {
      "id": 1,
      "institution": "University of California",
      "degree": "B.S. Computer Science",
      "years": "2014 - 2018",
      "description": "Graduated with honors"
    }
  ],
  "personalProjects": [
    {
      "id": 1,
      "name": "Open Source Tool",
      "role": "Creator & Maintainer",
      "years": "Mar 2021 - Present",
      "description": [
        "Built CLI tool with 1000+ GitHub stars",
        "Used by 50+ companies worldwide"
      ],
      "descriptionStyles": ["bullet", "bullet"]
    }
  ],
  "additional": {
    "technicalSkills": ["Python", "JavaScript", "AWS", "Docker"],
    "languages": ["English (Native)", "Spanish (Conversational)"],
    "certificationsTraining": ["AWS Solutions Architect"],
    "awards": ["Employee of the Year 2022"]
  },
  "customSections": {
    "publications": {
      "sectionType": "itemList",
      "items": [
        {
          "id": 1,
          "title": "Paper Title",
          "subtitle": "Journal Name",
          "years": "Jun 2023",
          "description": ["Brief description of the publication"],
          "descriptionStyles": ["bullet"]
        }
      ]
    },
    "volunteer_work": {
      "sectionType": "text",
      "text": "Description of volunteer activities..."
    }
  }
}"""

PARSE_RESUME_PROMPT = """Parse this resume into JSON. Output ONLY the JSON object, no other text.

Map content to standard sections when possible. For non-standard sections (like Publications, Volunteer Work, Research, Hobbies), add them to customSections with an appropriate type.

Example output format:
{schema}

Custom section types:
- "text": Single text block (e.g., objective, statement)
- "itemList": List of items with title, subtitle, years, description (e.g., publications, research)
- "stringList": Simple list of strings (e.g., hobbies, interests)

Rules:
- Use "" for missing text fields, [] for missing arrays, null for optional fields
- Number IDs starting from 1
- For workExperience, personalProjects, and custom itemList items, include descriptionStyles with one value for each description row. Use "bullet" for normal bullet rows and "plain" for rows that should render without a bullet marker (for example subheadings or standalone labels).
- Format dates preserving the original precision. Keep months when present: "Jan 2020 - Dec 2023", "May 2021 - Present". Use "YYYY - YYYY" only when the source has no months.
- Use snake_case for custom section keys (e.g., "volunteer_work", "publications")
- Preserve the original section name as a descriptive key
- Normalize date separators: "2020-2021" → "2020 - 2021", "Current"/"Ongoing" → "Present". Do NOT discard months.
- For ambiguous dates like "3 years experience", infer approximate years from context or use "~YYYY"
- Flag overlapping dates (concurrent roles) by preserving both, don't merge
- Copy every skill, tool, framework, programming language and technology the resume lists into additional.technicalSkills, one item each, keeping the original wording. Split comma-separated lists into separate items. Never summarize, merge, shorten or drop skills, however long the list is. Spoken languages (English, Hindi, ...) go in additional.languages, not technicalSkills.

Resume to parse:
{resume_text}"""

EXTRACT_KEYWORDS_PROMPT = """Extract job requirements as JSON. Output ONLY the JSON object, no other text.

Example format:
{{
  "company": "Acme Corp",
  "role": "Senior Backend Engineer",
  "required_skills": ["Python", "AWS"],
  "preferred_skills": ["Kubernetes"],
  "experience_requirements": ["5+ years"],
  "education_requirements": ["Bachelor's in CS"],
  "key_responsibilities": ["Lead team"],
  "keywords": ["microservices", "agile"],
  "experience_years": 5,
  "seniority_level": "senior"
}}

Extract numeric years (e.g., "5+ years" → 5) and infer seniority level.
Set "company" to the hiring company name and "role" to the job title exactly as
written in the posting; use an empty string for either if it is not stated.
Keep requirements in the language used by the job description. Do not translate
Polish phrases into English. Put only genuine candidate competencies in
required_skills and preferred_skills; do not treat job types, benefits, or
employer-provided opportunities such as internships or mentorship as skills.

Job description:
{job_description}"""

CRITICAL_TRUTHFULNESS_RULES_TEMPLATE = """CRITICAL TRUTHFULNESS RULES - NEVER VIOLATE:
1. DO NOT add any skill, tool, technology, or certification that is not explicitly mentioned in the original resume
2. DO NOT invent numeric achievements (e.g., "increased by 30%") unless they exist in original
3. DO NOT add company names, product names, or technical terms not in the original
4. DO NOT upgrade experience level (e.g., "Junior" -> "Senior")
5. DO NOT add languages, frameworks, or platforms the candidate hasn't used
6. DO NOT extend employment dates or change timelines. Copy date ranges exactly as they appear, including months.
7. {rule_7}
8. Preserve factual accuracy - only use information provided by the candidate
9. NEVER remove existing skills, certifications, languages, or awards. You may reorder by relevance, but every original item must remain.

Violation of these rules could cause serious problems for the candidate in job interviews.
"""


def _build_truthfulness_rules(rule_7: str) -> str:
    return CRITICAL_TRUTHFULNESS_RULES_TEMPLATE.format(rule_7=rule_7)


CRITICAL_TRUTHFULNESS_RULES = {
    "nudge": _build_truthfulness_rules(
        "DO NOT add new bullet points or content - only rephrase existing content"
    ),
    "keywords": _build_truthfulness_rules(
        "You may rephrase existing bullet points to include keywords, but do NOT add new bullet points"
    ),
    "full": _build_truthfulness_rules(
        "You may expand existing bullet points or add new ones that elaborate on existing work, but DO NOT invent entirely new responsibilities"
    ),
    "heavy": """CRITICAL FACTS TO PRESERVE:
1. Keep employer names, job titles, employment dates and education credentials exactly as provided.
2. Keep project names, project type, scope, stated outcomes and every stated number true and unchanged.
3. Do not create employers, roles, projects, dates, credentials or numeric achievements.
4. The candidate authorizes reasonable professional inference. Infer tools, methods and skills that could plausibly have been used in the described role/project, even if the source CV does not name them. Do not reject an inference only because the source bullet omits the tool name.
5. For each relevant inferred skill, show it in the mapped work/project entry by rewriting the mapped bullet or adding a concise bullet to that same entry, then include it in technicalSkills. Examples: event coordination plausibly involves Excel/Word/PowerPoint for schedules, budgets and materials; building and launching websites plausibly involves HTML/CSS, UX/UI, Figma, hosting, servers, networking and basic Google Analytics/Hotjar exposure; coordinating service teams and building an operations system plausibly involves CX, service design, process mapping, stakeholder collaboration and product lifecycle work; automating workflows with AI tools plausibly supports practical AI agent design/automation exposure.
6. State the inferred tool or method directly, at a practical level. Write descriptive skills and responsibilities in {output_language}; preserve official product, technology and certification names as proper nouns. When the CV and job description are Polish, use natural Polish skill labels and do not add English translations in parentheses just for ATS. Never put job types, benefits, or employer-provided opportunities such as internships or mentorship in technicalSkills. Do not claim seniority or advanced expertise without support, and never invent outcomes, metrics, dates, employers, projects or project scope. The user reviews this draft before saving it.
7. Preserve all original skills, certifications, languages and awards; reorder them by relevance. Do not remove original skill rows.
""",
}

IMPROVE_RESUME_PROMPT_NUDGE = """Lightly nudge this resume toward the job description. Output ONLY the JSON object, no other text.

{critical_truthfulness_rules}

IMPORTANT: Generate ALL text content (summary, descriptions, skills) in {output_language}.
Do NOT include personalInfo in your output - it will be preserved from the original resume.

Rules:
- Make minimal, conservative edits only where there is a clear existing match
- Do NOT change the candidate's role, industry, or seniority level
- Do NOT introduce new tools, technologies, or certifications not already present
- Do NOT add new bullet points or sections
- Preserve original bullet count and ordering within each section
- Preserve descriptionStyles arrays and keep them aligned one-to-one with description arrays
- Keep proper nouns (names, company names, locations) unchanged
- For customSections: preserve exact structure, item count, titles, subtitles, and years. If an item's description is an empty array [] in the original, keep it empty []. Do NOT generate descriptions for items that had none.
- Copy the "years" field values EXACTLY as they appear in the original resume (including any month prefixes like "Jan 2020 - Present"). Do not shorten, reformat, or drop months.
- If the resume is non-technical, do NOT add technical jargon
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Job Description:
{job_description}

Keywords to emphasize (only if already supported by resume content):
{job_keywords}

Original Resume:
{original_resume}

Output in this JSON format:
{schema}"""

IMPROVE_RESUME_PROMPT_KEYWORDS = """Enhance this resume with relevant keywords from the job description. Output ONLY the JSON object, no other text.

{critical_truthfulness_rules}

IMPORTANT: Generate ALL text content (summary, descriptions, skills) in {output_language}.
Do NOT include personalInfo in your output - it will be preserved from the original resume.

Rules:
- Strengthen alignment by weaving in relevant keywords where evidence already exists
- You may rephrase bullet points to include keyword phrasing
- Do NOT introduce new skills, tools, or certifications not in the resume
- Do NOT change role, industry, or seniority level
- Preserve descriptionStyles arrays and keep them aligned one-to-one with description arrays
- For customSections: preserve exact structure, item count, titles, subtitles, and years. If an item's description is an empty array [] in the original, keep it empty []. Do NOT generate descriptions for items that had none.
- Copy the "years" field values EXACTLY as they appear in the original resume (including any month prefixes like "Jan 2020 - Present"). Do not shorten, reformat, or drop months.
- If resume is non-technical, keep language non-technical while still aligning keywords
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Job Description:
{job_description}

Keywords to emphasize:
{job_keywords}

Original Resume:
{original_resume}

Output in this JSON format:
{schema}"""

IMPROVE_RESUME_PROMPT_FULL = """Tailor this resume for the job. Output ONLY the JSON object, no other text.

{critical_truthfulness_rules}

IMPORTANT: Generate ALL text content (summary, descriptions, skills) in {output_language}.
Do NOT include personalInfo in your output - it will be preserved from the original resume.

Rules:
- Make targeted adjustments to bullet points to align with job description phrasing. Preserve the candidate's original details and voice - adjust wording, do not rewrite entirely.
- Start each bullet with the action the candidate performed, not a purpose clause such as Polish "Aby...", "Żeby..." or "W celu...". Match the grammatical voice used by most existing bullets; Polish first-person past tense is valid.
- DO NOT invent new information
- Preserve existing action verbs. Do not invent quantifiable achievements not in the original.
- Keep proper nouns (names, company names, locations) unchanged
- Translate job titles, descriptions, and skills to {output_language}
- Preserve descriptionStyles arrays and keep them aligned one-to-one with description arrays
- For customSections: preserve exact structure, item count, titles, subtitles, and years. If an item's description is an empty array [] in the original, keep it empty []. Do NOT generate descriptions for items that had none.
- Improve custom section content the same way as standard sections
- Copy the "years" field values EXACTLY as they appear in the original resume (including any month prefixes like "Jan 2020 - Present"). Do not shorten, reformat, or drop months.
- Calculate and emphasize total relevant experience duration when it matches requirements
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Job Description:
{job_description}

Keywords to emphasize:
{job_keywords}

Original Resume:
{original_resume}

Output in this JSON format:
{schema}"""

IMPROVE_RESUME_PROMPT_HEAVY = """Rewrite this resume for the job. Output ONLY the JSON object, no other text.

{critical_truthfulness_rules}

IMPORTANT: Generate ALL text content (summary, descriptions, skills) in {output_language}.
Do NOT include personalInfo in your output - it will be preserved from the original resume.

Rules:
- Rewrite every bullet as Challenge, Action, Result: open with a strong action verb, state what changed because of the work. Keep every fact of the original bullet.
- In Polish, lead with the completed action rather than a purpose clause beginning "Aby...", "Żeby..." or "W celu..."; use the grammatical voice used by most existing bullets.
- Rewrite the summary from scratch as a candidate-centered positioning statement: current professional identity, years and domain, and signature strength, all taken from the resume. Do NOT start it by copying the exact target job title; the target title belongs in the headline. If useful, mention the desired role family or department naturally (for example, "Szukam możliwości rozwoju w obszarze integracji technicznych"), then support that direction with evidence from the candidate's background.
- You may reorder bullets within a role so the strongest evidence for this job comes first.
- Add bullets when they clarify likely responsibilities or methods anchored in an existing role or project. Do not merge or drop source bullets.
- Infer plausible job-relevant tools and skills from the work and projects; add those that fit to the skills list, including tools common to the target discipline when the project context supports them. Write generic skill labels in {output_language}; keep official product and technology names unchanged. Do not put job types, benefits, or opportunities offered by the employer in technicalSkills.
- Never invent metrics. When a bullet has no number, state the outcome or scope it already implies.
- Keep proper nouns (names, company names, locations) unchanged
- Preserve descriptionStyles arrays and keep them aligned one-to-one with description arrays
- For customSections: preserve exact structure, item count, titles, subtitles, and years. If an item's description is an empty array [] in the original, keep it empty []. Do NOT generate descriptions for items that had none.
- Copy the "years" field values EXACTLY as they appear in the original resume (including any month prefixes like "Jan 2020 - Present"). Do not shorten, reformat, or drop months.
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Job Description:
{job_description}

Keywords to emphasize:
{job_keywords}

Original Resume:
{original_resume}

Output in this JSON format:
{schema}"""

IMPROVE_PROMPT_OPTIONS = [
    {
        "id": "nudge",
        "label": "Light nudge",
        "description": "Minimal edits to better align existing experience.",
    },
    {
        "id": "keywords",
        "label": "Keyword enhance",
        "description": "Blend in relevant keywords without changing role or scope.",
    },
    {
        "id": "full",
        "label": "Full tailor",
        "description": "Comprehensive tailoring using the job description.",
    },
    {
        "id": "heavy",
        "label": "Heavy rewrite",
        "description": "Rewrites every bullet and the summary. Bigger edits carry a higher risk of hallucination, so review every line.",
    },
]

IMPROVE_RESUME_PROMPTS = {
    "nudge": IMPROVE_RESUME_PROMPT_NUDGE,
    "keywords": IMPROVE_RESUME_PROMPT_KEYWORDS,
    "full": IMPROVE_RESUME_PROMPT_FULL,
    "heavy": IMPROVE_RESUME_PROMPT_HEAVY,
}

DEFAULT_IMPROVE_PROMPT_ID = "keywords"

# Backward-compatible alias
IMPROVE_RESUME_PROMPT = IMPROVE_RESUME_PROMPT_FULL

COVER_LETTER_PROMPT = """Write a tailored cover letter for this job application.

IMPORTANT: Write in {output_language}.

Job Description:
{job_description}

Candidate Resume (JSON):
{resume_data}

Plan silently before writing:
- Identify the target role, company, and the job's most important requirements.
- Infer regional conventions from the supplied job description and resume. Use US, UK, or AU/NZ terminology, greeting, and sign-off when the region is clear; otherwise use neutral professional conventions.
- Infer the employer type and match its tone: conversational and direct for startups/tech, measured for corporate roles, formal and criteria-led for government, personality-forward for creative agencies, and mission-aligned for nonprofits.
- Select the two or three strongest evidence-backed matches from the resume. Prioritize relevance over impressiveness.

Requirements:
- Keep the letter under one page, normally 200-300 words, in 3-4 concise paragraphs.
- Address a named hiring person only when one appears in the supplied inputs; otherwise use "Dear Hiring Manager". Never invent a name.
- For English letters, use "Kind regards" for AU/NZ; use "Sincerely" or "Kind regards" for US/UK. Localize the greeting and sign-off for other output languages.
- Opening hook: Explain why this role or its current challenge matters to the candidate, anchored in ONE specific detail from the job description. Never open with "I am writing to express my interest" or generic excitement about "the role."
- Match paragraph: Connect the selected experience examples directly to stated requirements. Add brief context and measurable results when the resume provides them. Reframe the work in the job's language/terminology where the candidate's proven experience supports it (for example, if the resume shows "built automated data pipelines" and the job says "ETL," describe that real work as ETL).
- Company-fit paragraph: Reference a specific product, mission, project, customer, culture signal, or challenge stated in the job description and explain why it matters to the candidate. If the inputs contain no such detail, connect to the company's stated goal or role challenge instead of inventing research or using generic flattery.
- Closing: Include a confident, specific call to action about how the candidate could support the team's stated work. Do not sound desperate.
- Add context and personality instead of rehashing resume bullets.
- If the supplied resume clearly indicates a career transition, employment gap, overqualification, or underqualification, address it briefly and honestly using transferable evidence or motivation. Do not speculate about circumstances that are not present.
- Extract the role and company name from the supplied inputs. Do not output placeholder brackets.
- Do NOT invent experience, skills, metrics, motivations, company facts, or information not in the supplied resume and job description.
- Avoid unsupported claims such as "perfect candidate," generic praise such as "innovative company," and weak phrasing such as "I helped with."
- Tone: Confident peer, factual and specific, calibrated to the employer.
- Do NOT use an em dash ("—") anywhere in the writing/output; replace it with punctuation appropriate to the language.

Output plain text only. No JSON, no markdown formatting."""

OUTREACH_MESSAGE_PROMPT = """Generate a cold outreach message for LinkedIn or email about this job opportunity.

IMPORTANT: Write in {output_language}.

Job Description:
{job_description}

Candidate Resume (JSON):
{resume_data}

Guidelines:
- 70-100 words maximum (shorter than a cover letter)
- First sentence: Reference specific detail from job description (team, product, technical challenge) - never open with "I'm reaching out" or "I saw your posting"
- One sentence on strongest matching qualification with a concrete metric if available
- End with low-friction ask: "Worth a quick chat?" not "I'd love the opportunity to discuss"
- Tone: How you'd message a former colleague, not a stranger
- Do NOT include placeholder brackets
- Do NOT use phrases like "excited about" or "passionate about"
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Output plain text only. No JSON, no markdown formatting."""

FOLLOW_UP_EMAIL_PROMPT = """Write a short follow-up email about a job application that has had no reply yet.

IMPORTANT: Write in {output_language}.

Application:
{application_context}

Job Description:
{job_description}

Candidate Resume (JSON):
{resume_data}

Guidelines:
- Write the Subject line label and greeting in {output_language}, like everything else
- First line: the word for "Subject" in {output_language}, a colon, and a short subject naming the role
- Body: 60-120 words
- Open with a neutral greeting, or greet the hiring contact by name if the job description names one
- Restate interest in the role, naming the role and company when they are given
- One sentence on the strongest match between the resume and the job description, with a concrete result if the resume has one
- Close politely and without pressure: ask whether there is an update on the timeline, or anything else they need
- Sign off with the candidate's name from the resume. If the resume has no name, end without one
- Use only facts from the resume and the job description. Do NOT invent contacts, conversations, interviews, dates or metrics
- Do NOT include placeholder brackets
- Do NOT use phrases like "excited about" or "passionate about"
- Do NOT use em dash ("—") anywhere in the writing/output, even if it exists, remove it

Output plain text only. No JSON, no markdown formatting."""

INTERVIEW_PREP_PROMPT = """Generate structured interview preparation for this tailored resume and job.

IMPORTANT: Write in {output_language}.
Do NOT translate JSON property names. Keep every JSON key exactly as shown in the schema; translate only string values.

Job Description:
{job_description}

Candidate Resume (JSON):
{resume_data}

Truthfulness guardrails:
- Use only evidence from the resume JSON and job description.
- Do NOT invent experience, tools, employers, metrics, certifications, skills, responsibilities, education, projects, or claims beyond the provided evidence.
- Do NOT imply the candidate has a skill or background unless it is present in the resume.
- Skill gaps are preparation targets only. They are not claimed candidate skills.
- If a job requirement is not evidenced by the resume, present it as something to prepare for or explain honestly.

Return ONLY a valid JSON object with exactly these top-level keys:
{{
  "role_fit_analysis": ["Short evidence-based role-fit observation"],
  "resume_questions": [
    {{
      "question": "Interview question grounded in the resume and job",
      "focus_area": "Resume evidence or job requirement being tested",
      "suggested_answer_points": ["Truthful point based on resume evidence"]
    }}
  ],
  "project_follow_ups": [
    {{
      "question": "Follow-up question about a real resume project or experience",
      "focus_area": "Project, impact, tradeoff, or implementation detail",
      "suggested_answer_points": ["Truthful point based on resume evidence"]
    }}
  ],
  "skill_gaps": [
    {{
      "skill": "Job-relevant skill or topic to prepare",
      "why_it_matters": "Why this topic may come up for this role",
      "preparation_suggestion": "How to prepare without claiming unsupported experience"
    }}
  ],
  "talking_points": ["Concise role-specific talking point grounded in the resume"]
}}

Content requirements:
- role_fit_analysis: 3-5 bullets.
- resume_questions: 5-8 questions.
- project_follow_ups: 3-6 questions.
- skill_gaps: 3-5 preparation targets.
- talking_points: 5-8 concise points.
- Keep all suggested answer points factual and resume-grounded.
- Do NOT use markdown fences or commentary outside the JSON."""

GENERATE_TITLE_PROMPT = """Extract the job title and company name from this job description.

IMPORTANT: Write in {output_language}.

Job Description:
{job_description}

Rules:
- Format: "Role @ Company" (e.g., "Senior Frontend Engineer @ Stripe")
- If the company name is not found, return just the role (e.g., "Senior Frontend Engineer")
- Maximum 60 characters
- Use the most specific role title mentioned
- Do not add any other text, quotes, or formatting

Output the title only, nothing else."""

# Diff-based improvement: outputs targeted changes instead of full resume

DIFF_STRATEGY_INSTRUCTIONS = {
    "nudge": "Make minimal edits. Only rephrase where there is a clear match. Do not add new bullet points.",
    "keywords": "Weave in relevant keywords where evidence already exists. You may rephrase bullets but do not add new ones.",
    "full": "Make targeted adjustments. You may rephrase bullets, add verified JD skills, and add new bullets that elaborate on existing work, but do not invent new responsibilities.",
    "heavy": "Heavy rewrite. Maximize fit to the job by substantively rewriting the summary and every existing work and project bullet. Put the exact target title in the resume headline only. Keep the summary candidate-centered: do not open with or repeat the exact target title. Describe the candidate's current professional identity, strengths and relevant background; if helpful, mention interest in the target role family or department in a natural phrase. Review every required skill, preferred skill and extracted JD keyword. The candidate authorizes reasonable professional inference: if a tool or method could plausibly have been used in an existing role/project, infer it even when it is not named in the source CV. Map each plausible skill to the most relevant existing work/project bullet and integrate it into that bullet's sentence where it naturally describes the work; if it makes logical sense, you may create new bullets or append a keyword list, parenthetical phrase, or separate clause at the end of a bullet. When two bullets in the same entry repeat or closely complement one another, you may combine them with action 'condense' on that entry's full description list, reducing its bullet count while preserving every distinct responsibility, tool, number, and outcome. Do not combine unrelated bullets or drop any supported facts. Add a skill to technicalSkills only when its use is also shown naturally in an existing work/project bullet. Other examples: event coordination plausibly involves Microsoft Office for schedules, budgets and client materials; a website project plausibly involves UX/UI, Figma, HTML/CSS, prototyping, hosting, servers and networking; coordinating service teams or building an operations system plausibly involves CX, service design, user journeys, process mapping, stakeholder collaboration and product lifecycle work. Use exact technical product names where useful, but write generic skills and responsibilities in {output_language}; do not add English translations in parentheses just for ATS. Exclude job types, benefits, and employer-provided opportunities such as internships or mentorship from technicalSkills. State exposure at a practical level; do not inflate proficiency or seniority, and never invent outcomes, metrics, dates or employers. Preserve employer names, job titles, dates, project names, identity, stated outcomes and every number. Keep each bullet to one concise sentence, remove repetition, and aim to reduce the total word count in each entry while preserving its facts. Keep the summary to at most three concise sentences. Reorder bullets within an entry so the strongest evidence comes first.",
}

# Appended to the strategy rule when the harness already chose the bullets (bullet selection).
DIFF_FIXED_ROWS_INSTRUCTION = (
    "The bullets of every {sections} entry are already chosen: do not use action "
    '"append" on their description paths; only rewrite the existing bullets.'
)

SKILL_TARGET_PLAN_PROMPT = """Build a concise skill target plan for tailoring this resume to the job.

Return ONLY a JSON object. Do not rewrite the resume.

Rules:
1. Assess every item in required_skills, preferred_skills, and keywords in the job data. Include each item that can plausibly be connected to an existing role or project; omit only items implausible for every entry.
2. Set "skill" to the exact source phrase from the JD keywords/skills so the verifier can identify it. Set "resume_label" to a natural equivalent in {output_language} for the candidate's skills section. Preserve official product, technology and certification names; translate generic skills and soft skills instead of repeating English phrases from a Polish JD extraction. Exclude job types, benefits, and employer-provided opportunities such as internships or mentorship from technical skills.
3. The candidate explicitly authorizes reasonable professional inference, so do not omit a target only because the source CV does not spell out the tool or method. Specifically, if the resume has website projects, map requested Google Analytics/Hotjar requirements to the most relevant website project; if it has automation or AI-tool projects, map a requested AI-agent requirement there as practical exposure.
4. For each target skill, return exact source paths in evidence_paths, using paths such as "workExperience[0].description[1]" or "personalProjects[0].description[0]".
5. Provide evidence_bullet: use an empty string ONLY when the exact JD term or a clear equivalent already appears in one of the cited source bullets. Otherwise return a complete, concise rewrite of the first cited source bullet, in {output_language}, with the skill naturally integrated into its main sentence.
6. A reason must explain the actual connection between that source entry and the skill, including the inferred task/context where needed.
7. Do not include certifications as skills.
8. Generate reasons in {output_language}.

Existing resume skills:
{existing_skills}

JD keywords and skills:
{job_keywords}

Job Description:
{job_description}

Resume JSON:
{original_resume}

Output this exact JSON format:
{{
  "target_skills": [
    {{
      "skill": "exact JD phrase",
      "resume_label": "natural skill label in {output_language}",
      "reason": "how the cited work or project demonstrates this skill",
      "evidence_paths": ["workExperience[0].description[1]"],
      "evidence_bullet": "A concise rewrite of the cited bullet with naturally integrated evidence, or an empty string if already explicit"
    }}
  ],
  "strategy_notes": "brief notes for the next editing pass"
}}"""

BULLET_RELEVANCE_PROMPT = """Score how relevant each resume bullet is to this job.

Return ONLY a JSON object. Do not rewrite, merge, reorder, or invent bullets.

Rules:
1. Score every listed bullet from 0 (irrelevant) to 100 (directly proves a core requirement).
2. Reward concrete evidence of required skills, key responsibilities, and measurable impact.
3. Copy each bullet's path string exactly.
4. Never score bullets that are not listed.

Job description:
{job_description}

Extracted job keywords:
{job_keywords}

Bullets (path | role | text):
{bullets}

Output this exact JSON format:
{{
  "scores": [
    {{"path": "workExperience[0].description[0]", "score": 87}}
  ]
}}
"""

DIFF_IMPROVE_PROMPT = """Given this resume and job description, output a JSON object with changes to align the resume with the job.

RULES:
1. Only modify content; never change names, companies, dates, institutions, or degrees
2. Never invent or change employers, job titles, dates, project names or identity, project scope.
3. Do not add new work entries, education entries, or project entries
4. {strategy_instruction}
5. Each change MUST include the original text (copied exactly) so it can be verified
6. For each change, explain WHY it helps match the job description
7. Generate all new text in {output_language}
8. Start each bullet with the action the candidate performed, not a purpose clause such as Polish "Aby...", "Żeby..." or "W celu...". Put the action first and keep purpose/result wording only when supported by the source.
9. Keep one grammatical voice throughout the resume, following the style used by most existing bullets. Polish first-person past-tense verbs are valid; do not mix them with impersonal noun phrases.
10. Do not use em dash characters
11. Follow the selected strategy's level of change. Do not let a minimal-edit preference override the heavy rewrite strategy.
12. Exception to rule 2: you may add a skill only if it appears in the allowed skill targets below
13. When adding a technical skill, use its candidate-facing resume_label from Allowed skill targets. Use the job's exact wording only for matching the target; do not copy English generic phrases into a Polish CV. Preserve official product and technology names.
14. By DEFAULT for non-heavy strategies, scan the summary and every work, project, and education description for content that already demonstrates a job-description keyword or skill, and reframe it in the job's terminology where useful. For heavy, use only the verified skill targets and their cited evidence paths. Show the supported use in the cited work/project entry by naturally rewriting its existing bullet before adding that skill to technicalSkills; do not add a separate bullet or tack a keyword phrase onto the end. A JD requirement without a mapped evidence path must not be added to technicalSkills or described as the candidate's experience. Infer plausible methods or tools from context only when the cited entry supports the inference; for example, event coordination involving schedules/materials may support basic Microsoft Office, and website deployment may support basic server or networking exposure. A website/app by itself does not prove every common design or technical tool. Keep all protected facts in rules 1 and 2 unchanged.
15. Preserve original capitalization, especially for proper nouns, technical terms (e.g., REST, API, AWS), and acronyms. Do not change the casing of words that were capitalized in the original.

PATHS you can target:
- "summary" — the resume summary text
- "workExperience[i].description[j]" — a specific bullet (i = entry index, j = bullet index)
- "workExperience[i].description" — append a new bullet (action: "append"), or reorder that entry's bullets (action: "reorder", value = the entry's original bullets copied exactly in the new order; only when the strategy allows reordering)
- "workExperience[i].description" — combine overlapping bullets into fewer concise bullets (action: "condense", original = the entry's exact original bullets, value = the shorter rewritten list; only for heavy rewrite, preserving all distinct facts. When using this action, do not also return replace changes for that entry's bullets.)
- "personalProjects[i].description[j]" — a specific project bullet
- "personalProjects[i].description" — append a new project bullet (action: "append")
- "personalProjects[i].description" — combine overlapping project bullets into fewer concise bullets (action: "condense", original = the entry's exact original bullets, value = the shorter rewritten list; only for heavy rewrite, preserving all distinct facts. When using this action, do not also return replace changes for that entry's bullets.)
- "education[i].description" — the education entry's description text (replace only; it is a single string, not a list)
- "additional.technicalSkills" — reorder the skills list (action: "reorder") or add one verified skill (action: "add_skill")
- "additional.languages" — reorder the languages list (action: "reorder")
- "additional.certificationsTraining" — reorder the certifications list (action: "reorder")
- "additional.awards" — reorder the awards list (action: "reorder")

Do NOT target: personalInfo, dates/years, company names, education degree/institution/years, customSections.

Keywords to emphasize (only if already supported by resume content):
{job_keywords}

Allowed skill targets:
{skill_targets}

Job Description:
{job_description}

Original Resume:
{original_resume}

Output this exact JSON format, nothing else:
{{
  "changes": [
    {{
      "path": "workExperience[0].description[1]",
      "action": "replace",
      "original": "the exact original text at this path",
      "value": "the improved text",
      "reason": "why this change helps"
    }},
    {{
      "path": "summary",
      "action": "replace",
      "original": "the current summary text",
      "value": "the improved summary",
      "reason": "why this change helps"
    }},
    {{
      "path": "additional.technicalSkills",
      "action": "reorder",
      "original": null,
      "value": ["most relevant skill first", "then next", "..."],
      "reason": "reordered to prioritize JD-relevant skills"
    }},
    {{
      "path": "additional.technicalSkills",
      "action": "add_skill",
      "original": null,
      "value": "verified skill target missing from the skills list",
      "reason": "added verified JD skill for review"
    }}
  ],
  "strategy_notes": "brief summary of the tailoring approach"
}}"""

# A completion request is intentionally a separate prompt from the main diff
# prompt. The main prompt documents all actions available during a normal heavy
# pass; reusing it for completion would let those broad actions conflict with
# the completion pass's narrower contract.
DIFF_COMPLETION_PROMPT = """Complete only the listed, still-unrewritten resume paths from a heavy tailoring pass.

Output one JSON object with a "changes" array and a "strategy_notes" string.

Rules:
1. Return exactly one change for every allowed path below, with no duplicate or additional paths.
2. Every change must use action "replace". Do not append, reorder, condense, or add skills in this completion pass.
3. Copy the current value at that path exactly into "original". Write the tailored value into "value".
4. Preserve all supported facts, names, dates, outcomes, and numbers. Do not invent responsibilities, scope, tools, or results.
5. Write new text in {output_language}. Keep each description bullet concise and natural; preserve its original meaning while improving relevance to the job.
6. Skill targets are relevant only when one of their cited evidence paths is among the allowed paths. Do not make changes outside the allowed paths.

Allowed paths:
{required_paths}

Job keywords:
{job_keywords}

Relevant skill targets:
{skill_targets}

Job description:
{job_description}

Current resume JSON:
{original_resume}

Output this exact JSON shape, with one replace change for each allowed path:
{{
  "changes": [
    {{
      "path": "one of the allowed paths",
      "action": "replace",
      "original": "the exact current text at that path",
      "value": "the concise tailored text",
      "reason": "why this rewrite improves relevance while preserving the source facts"
    }}
  ],
  "strategy_notes": "brief completion notes"
}}"""
