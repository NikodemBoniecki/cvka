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
      "github": "https://github.com/johndoe/open-source-tool",
      "website": "https://open-source-tool.dev",
      "description": [
        "Built CLI tool with 1000+ GitHub stars",
        "Used by 50+ companies worldwide"
      ],
      "descriptionStyles": ["bullet", "bullet"]
    }
  ],
  "additional": {
    "technicalSkills": ["Python", "JavaScript", "AWS", "Docker"],
    "softSkills": ["Clear communication", "Team collaboration"],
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
      "github": "https://github.com/johndoe/open-source-tool",
      "website": "https://open-source-tool.dev",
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

Extract only facts explicitly present in the resume. Never infer or invent a tool, role, employer, project domain, duty, date, metric or qualification. Preserve uncertainty when the source is unclear.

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
- Preserve every project link in the project it belongs to. Put GitHub repository/profile URLs in that project's "github" field and its live demo, product, or portfolio URL in "website". Keep the complete URL, including its path, and do not move project URLs into personalInfo, skills, or description. Use null only when that project has no link of that type. A link shown beside a project name or inside its project entry belongs to that project even if the PDF/DOCX renders it as linked text.
- Format dates preserving the original precision. Keep months when present: "Jan 2020 - Dec 2023", "May 2021 - Present". Use "YYYY - YYYY" only when the source has no months.
- Use snake_case for custom section keys (e.g., "volunteer_work", "publications")
- Preserve the original section name as a descriptive key
- Normalize date separators: "2020-2021" → "2020 - 2021", "Current"/"Ongoing" → "Present". Do NOT discard months.
- For ambiguous dates like "3 years experience", keep the wording or leave the date field empty; never infer approximate years
- Flag overlapping dates (concurrent roles) by preserving both, don't merge
- Keep each project as the actual thing described by the candidate; do not infer a different business domain or purpose
- Keep internships and short practical experience at their stated level; never promote them to full-time corporate roles
- Put tools, technologies, programming languages, specialist methods and domain knowledge in additional.technicalSkills. Put people-focused and behavioral skills in additional.softSkills, including customer service, communication with clients or users, teamwork, coordination, training and onboarding, organization, problem-solving, attention to detail and responsibility. A skills section may contain both; split its entries into the matching fields while preserving their original wording. Split comma-separated lists into separate items. Never summarize, merge, shorten or drop skills, however long the list is. Spoken languages (English, Hindi, ...) go in additional.languages, not technicalSkills.

Resume to parse:
{resume_text}"""

EXTRACT_KEYWORDS_PROMPT = """Extract job requirements as JSON. Output ONLY the JSON object, no other text.

Example format:
{{
  "company": "Acme Corp",
  "role": "Senior Backend Engineer",
  "clean_role_title": "Senior Backend Engineer",
  "target_language": "en",
  "required_skills": ["Python", "AWS"],
  "preferred_skills": ["Kubernetes"],
  "experience_requirements": ["5+ years"],
  "education_requirements": ["Bachelor's in CS"],
  "key_responsibilities": ["Lead team"],
  "keywords": ["microservices", "agile"],
  "requirement_categories": {{
    "hard_skills_and_tools": ["Python", "AWS", "Kubernetes"],
    "responsibilities_and_processes": ["Lead team"],
    "behavioral_traits": [],
    "logistics_and_conditions": []
  }},
  "experience_years": 5,
  "seniority_level": "senior"
}}

Also return "requirement_categories" with four mutually exclusive arrays:
"hard_skills_and_tools" (named tools, languages, certifications and methods),
"responsibilities_and_processes" (work activities), "behavioral_traits"
(traits to demonstrate through actions), and "logistics_and_conditions"
(shifts, weekends, availability and physical conditions). Classify each
requirement once. Exclude logistics_and_conditions from the searchable keywords
and skills lists used for ATS scoring. In requirement_categories, represent each
requirement as a concise, atomic phrase that can be searched in a CV, usually
no more than four words. Split a sentence that contains multiple distinct
activities or competencies into separate phrases; never copy a full
responsibility sentence into a category.

Extract numeric years (e.g., "5+ years" → 5) and infer seniority level.
Set "company" to the hiring company name and "role" to the job title exactly as
written in the posting; use an empty string for either if it is not stated.
Also set "clean_role_title" to the core role after semantically removing
recruiting metadata such as gender, location, shift and contract tags. Keep
the role's real seniority and specialization. Use an empty string if no role is stated.
Return "target_language" as the ISO 639-1 code for the primary language used in
the job description (for example "pl" or "en"). Detect it from the full
description, not only the job title. This is the language for the tailored CV.
Keep requirements in the language used by the job description. Do not translate
Polish phrases into English. Put only genuine candidate competencies in
required_skills and preferred_skills; do not treat job types, benefits, or
employer-provided opportunities such as internships or mentorship as skills.
Put tenure and industry experience requirements in experience_requirements only;
do not duplicate a phrase such as "Doświadczenie w bankowości lub IT" as a skill.
Write each required_skills and preferred_skills item as one concise, atomic
skill or qualification label (usually one to four words), not a full sentence
or a phrase beginning "ability to" or "experience with". Split compound
requirements into distinct skills when they can be assessed separately; keep
explicit proficiency levels such as a language level. Put full actions expected
on the job in key_responsibilities. Use keywords as the concise ATS search-term
list: keep each item to a searchable skill, qualification, method, domain or
activity phrase from the posting, usually no more than four words. When a
sentence contains multiple distinct search concepts, list each concept as its
own phrase instead of copying the sentence. Keep the posting's wording where it
is meaningful, and do not invent requirements or weaken their meaning.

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
    "heavy": """HEAVY TARGETING RULES:
1. Keep the candidate's actual employers, job titles, dates, project domains, tasks, tools, results and experience level.
2. Reframe real work for the offer, but do not infer tools, responsibilities or outcomes from job requirements. Missing requirements may remain missing.
3. Preserve the first two core tasks of every role and project. Never transform a thin internship into a full-time corporate role.
4. Use only confirmed skills; keep skill labels to one to four words and omit organizational requirements.
5. Create a natural headline without copying HR gender markers or the posting title verbatim.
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

Treat the profile summary, experience, projects, and technical skills as editable
draft fields rather than verified facts. Prioritize job match. Review every
requirement and responsibility. Rewrite the relevant bullets in each role and
project; add new bullets under the closest existing entry when needed to cover
the offer. Use the job's terminology directly and update the technical skills
list to match. Do not leave all tailoring in the summary or skills list. Keep
contact details, education, certifications, languages, and awards unchanged.

IMPORTANT: Generate ALL text content (summary, descriptions, skills) in {output_language}.
Do NOT include personalInfo in your output - it will be preserved from the original resume.

Rules:
- Tailor the full resume, not only the summary or first job keywords. Review every work and project entry against the complete job description, then rewrite relevant evidence across the resume while leaving unrelated experience in its original voice.
- Lead each bullet with the action and object. Include a clear result, scope, method, or deliverable that reinforces the target role.
- In Polish, lead with the completed action rather than a purpose clause beginning "Aby...", "Żeby..." or "W celu..."; use the grammatical voice used by most existing bullets.
- Rewrite the summary as a concise, job-targeted positioning statement. Do NOT start it by copying the exact target job title; the target title belongs in the headline.
- You may reorder bullets within a role so the strongest evidence for this job comes first.
- Rebuild relevant experience using clear wording from the job description. Infer responsibilities, methods, companion tools, outcomes and transferable skills when they strengthen the match. Do not default to a light paraphrase; make the role connection explicit in the work itself.
- Connect matching skills to experience and project bullets, then list them in technicalSkills. Missing exact names do not block a rewrite.
- Write generic skill labels in {output_language}; keep official product and technology names unchanged. Do not put job types, benefits, or opportunities offered by the employer in technicalSkills.
- Keep contact details, education, certifications, languages, and awards unchanged.
- Preserve descriptionStyles arrays and keep them aligned one-to-one with description arrays
- For customSections: preserve exact structure, item count, titles, subtitles, and years. If an item's description is an empty array [] in the original, keep it empty []. Do NOT generate descriptions for items that had none.
- Keep the candidate's existing voice and language natural throughout. Avoid repeated job-description phrases, generic filler, inflated claims and signs of keyword stuffing.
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
        "description": "Broadly rewrites job-relevant experience and the summary, using evidence-based skill inference to improve match.",
    },
    {
        "id": "heavy_plus",
        "label": "Heavy+ interview",
        "description": "Reviews the offer and resume, asks a tailored A/B/C interview, then creates a fully tailored resume.",
    },
    {
        "id": "heavysimple",
        "label": "HeavySimple",
        "description": "Collects answers in the app, then sends one complete prompt to create a tailored resume.",
    },
    {
        "id": "heavysimple2",
        "label": "HeavySimple 2",
        "description": "Creates a concise, evidence-led resume and naturally weaves in supported job language.",
    },
    {
        "id": "slop",
        "label": "SLOP",
        "description": "Creates a complete tailored resume, then independently audits claims against the source resume and answers.",
    },
]

IMPROVE_RESUME_PROMPTS = {
    "nudge": IMPROVE_RESUME_PROMPT_NUDGE,
    "keywords": IMPROVE_RESUME_PROMPT_KEYWORDS,
    "full": IMPROVE_RESUME_PROMPT_FULL,
    "heavy": IMPROVE_RESUME_PROMPT_HEAVY,
    "heavy_plus": IMPROVE_RESUME_PROMPT_HEAVY,
    "heavysimple": IMPROVE_RESUME_PROMPT_HEAVY,
    "heavysimple2": IMPROVE_RESUME_PROMPT_HEAVY,
    "slop": IMPROVE_RESUME_PROMPT_HEAVY,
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
- Maximum 60 characters. Never cut a word or legal name off to meet the limit.
- If a company's full legal name makes the title exceed 60 characters, use its clear public-facing name only when the job description provides one. Otherwise omit the company and use a concise role title with its job domain, using only information stated in the job description.
- Use the most specific role title mentioned
- Do not add any other text, quotes, or formatting

Output the title only, nothing else."""

# Diff-based improvement: outputs targeted changes instead of full resume

DIFF_STRATEGY_INSTRUCTIONS = {
    "nudge": "Make minimal edits. Only rephrase where there is a clear match. Do not add new bullet points.",
    "keywords": "Weave in relevant keywords where evidence already exists. You may rephrase bullets but do not add new ones.",
    "full": "Make targeted adjustments. You may rephrase bullets, add verified JD skills, and add new bullets that elaborate on existing work, but do not invent new responsibilities.",
    "heavy": "Heavy rewrite grounded in the original resume. Rewrite for clarity and job relevance while preserving the original role, project domain, principal tasks, tools and experience level. Do not infer named tools, procedures, outcomes or responsibilities from the job offer. Missing requirements may remain missing. Keep technical skills (tools, systems, technologies and specialist methods) in technicalSkills and people-focused capabilities such as communication, customer service, training, onboarding, teamwork and coordination in softSkills; never mix the categories. Keep skill labels short and the headline natural; never copy the posting title verbatim.",
    "heavy_plus": "Heavy rewrite grounded in the original resume and the candidate's selected interview answers. Follow the Heavy+ plan, preserve all source facts and never treat an unselected answer as evidence. Keep technical and people-focused skills in their matching fields.",
    "heavysimple": "Generate a complete tailored resume from the source resume, job offer, analysis, and selected interview answers. Treat selected A/B answers as candidate attestations, omit C answers, and never invent facts, metrics, skills, or responsibilities.",
    "heavysimple2": "Generate a concise, evidence-led resume from the source resume, job offer, analysis, and selected interview answers. Naturally weave in supported job language wherever it fits, without copying sentences or keyword stuffing.",
    "slop": "Generate a complete tailored resume from the source resume, job offer, analysis, and selected interview answers. Treat selected A/B answers as candidate attestations, omit C/D answers, then independently audit the result against the evidence.",
}

# Appended to the strategy rule when the harness already chose the bullets (bullet selection).
DIFF_FIXED_ROWS_INSTRUCTION = (
    "The bullets of every {sections} entry are already chosen: do not use action "
    '"append" on their description paths; only rewrite the existing bullets.'
)

SKILL_TARGET_PLAN_PROMPT = """Build a concise, evidence-mapped skill target plan for tailoring this resume to the job.

Return ONLY the JSON object. Do not rewrite any resume content in this planning pass.

AGGRESSIVE LOGICAL INFERENCE POLICY:
Optimize keyword match and role alignment through plausible inference from the candidate's actual work. The following are inference patterns, not automatic assumptions:
- Technical ecosystem: infer an operating system or productivity suite when the described development stack, desktop/office workflow, or operational environment strongly implies its use.
- Process reframing: describe customer problem-solving, coordination, scheduling, or troubleshooting in the job's relevant language, such as user support, incident triage, time-bound workflows, or operational reporting, while keeping the candidate's actual role and responsibilities intact.
- Companion tools: infer ticketing, CRM, reporting, or documentation workflows when the described work shows structured request handling, system integration, or coordinated operations; a tool being common in an industry is not enough on its own.

HARD LOGICAL BOUNDARIES:
- Never contradict an explicit technology, platform, role, or project constraint in the resume. If one cited entry conflicts with a target, choose another genuinely supporting path; if none exists, do not claim that target.
- Never invent quantitative metrics, outcomes, employers, roles, project scope, or responsibilities.
- Keep each resume_label no more specific than its cited evidence. Generic customer service, staff training, coordination, or use of an internal system does not establish a target-domain specialization by itself. Describe the transferable capability and omit unsupported domain claims.
- evidence_bullet must naturally state the target or its localized resume_label, or a clear equivalent covered by the shared language matcher. If it cannot do so without adding a responsibility or specialization absent from the source, omit the target.
- Do not add caveats such as "requires verification" to strategy_notes. State only the targets that pass these checks.

Rules:
1. Assess every item in required_skills, preferred_skills, key_responsibilities, and keywords, using the full job description to understand context and priority. Return every distinct item that the resume genuinely supports, including transferable evidence, rather than a short top-five list. Do not omit a supported item just because another target expresses a related capability. When one target is supported by distinct work/project bullets, include each genuinely relevant evidence path. Prefer concrete evidence and omit targets that fit only by association with the profession.
2. Set "skill" to the exact source phrase from the JD skills, responsibilities, or keywords so the verifier can identify it. Set "resume_label" to a natural equivalent in {output_language} for the candidate's skills section. Preserve official product, technology and certification names; translate generic skills and soft skills instead of repeating English phrases from a Polish JD extraction. Exclude job types, benefits, and employer-provided opportunities such as internships or mentorship from technical skills.
3. Use the strongest matching work/project bullet when it directly supports the target. When a capability is supported by the resume overall but no single bullet is the right place, use "summary" as the sole evidence path so the next step places it only in the summary and, for technical skills, the skills list. Do not map language proficiency to the summary or technical skills; the languages section is its source of truth. Do not force a target into an unrelated project or role.
4. For each target skill, return exact source paths in evidence_paths. Use "summary" or a path to an existing non-empty work/project bullet. Never invent a path.
5. Provide evidence_bullet: use an empty string only when the target or a clear equivalent already appears in the cited source text. Otherwise return a concise rewrite of the cited source text, in {output_language}, with the target integrated into the sentence's main idea. Rewrite the whole sentence from its action and object; do not append a keyword tail.
6. A reason must explain the actual connection between that source entry and the skill, including the inferred task/context where needed.
7. Do not include certifications or language proficiency as technical skills; language levels belong in the resume's languages section.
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
      "category": "technical",
      "reason": "how the cited work or project demonstrates this skill",
      "evidence_paths": ["workExperience[0].description[1]"],
      "evidence_bullet": "A concise rewrite of the cited bullet or summary with naturally integrated evidence, or an empty string if already explicit"
    }}
  ],
  "strategy_notes": "brief notes for the next editing pass"
}}"""

BULLET_RELEVANCE_PROMPT = """Score how relevant each resume bullet is to this job.

Return ONLY a JSON object. Do not rewrite, merge, reorder, or invent bullets.

Rules:
1. Score every listed bullet from 0 (irrelevant) to 100 (directly proves a core requirement).
2. Reward concrete evidence of required skills, key responsibilities, and measurable impact.
   A copied job phrase, interest statement, negated claim, or bare skill list is
   not evidence of performed work. Give these low scores even when they contain
   exact job keywords. Recognize natural inflections and equivalent wording.
3. For project bullets, use 0-24 when the project has no meaningful connection to
   the target role. A shared tool name alone is not a meaningful connection. Scores
   of 25 or higher must reflect a useful, supported connection to the role.
4. Copy each bullet's path string exactly.
5. Never score bullets that are not listed.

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
2. Never change an employer, date, project identity, deliverable, or scope. A work title may only be translated faithfully into {output_language}, preserving its actual level and function; never replace it with the target job title. Approved contextual inference may name a tool or process used to perform already-described work, as defined below.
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
13. For non-heavy strategies, when adding a technical skill, use its candidate-facing resume_label from Allowed skill targets. In heavy mode, do not return add_skill actions; the harness adds only planned labels after their mapped experience has been verified. Use the job's exact wording only for matching the target; do not copy English generic phrases into a Polish CV. Preserve official product and technology names.
14. By DEFAULT for non-heavy strategies, scan the summary and every work, project, and education description for content that already demonstrates a job-description keyword or skill, and reframe it in the job's terminology where useful. For heavy, rewrite the summary and every relevant work/project bullet, even when its path is not a cited skill-evidence path. The skill plan must assess all job requirements and the whole resume; its paths govern where new skill claims may be added, not whether existing evidence may be rewritten. Leave bullets with no credible connection to the target role unchanged. INFERENCE TRUST RULE: each listed target has passed the planning filter as a plausible inference for its assigned path. Integrate it naturally and confidently there, without repeating it elsewhere. Never contradict an explicit platform, role, or project constraint. REWRITE MECHANICS: rebuild each relevant sentence from its action and object, using job wording where it accurately describes the source work. For a supported behavioral or problem-solving target, describe the specific action and context that demonstrate it in the relevant work/project bullet; do not reduce it to a generic claim or skills-list label. Use an exact JD term once when it is natural in the CV's language; otherwise use the standard localized equivalent. Make the match clear in the sentence itself, not through an appended keyword, parenthetical, or generic clause. Add a technical skill only when its use is shown in the mapped bullet or summary. Preserve all protected facts in rules 1 and 2.
15. Preserve original capitalization, especially for proper nouns, technical terms (e.g., REST, API, AWS), and acronyms. Do not change the casing of words that were capitalized in the original.

PATHS you can target:
- "summary" — the resume summary text
- "workExperience[i].title" — translate the existing title into {output_language}; preserve its level and function
- "workExperience[i].description[j]" — a specific bullet (i = entry index, j = bullet index)
- "workExperience[i].description" — append a new bullet (action: "append"), or reorder that entry's bullets (action: "reorder", value = the entry's original bullets copied exactly in the new order; only when the strategy allows reordering)
- "personalProjects[i].description[j]" — a specific project bullet
- "personalProjects[i].description" — append a new project bullet (action: "append")
- "education[i].description" — the education entry's description text (replace only; it is a single string, not a list)
- "additional.technicalSkills" — reorder the skills list (action: "reorder") or add one verified skill (action: "add_skill")
- "additional.languages" — reorder the languages list (action: "reorder")
- "additional.certificationsTraining" — reorder the certifications list (action: "reorder")
- "additional.awards" — reorder the awards list (action: "reorder")

Do NOT target: personalInfo, company names, dates/years, education degrees/institutions, project names/roles, customSections. Work titles may only be translated faithfully; never change their meaning or replace them with the target job title.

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
4. Preserve names, dates, project identity, scope, supported outcomes, and numbers. Do not invent responsibilities or results.
5. INFERENCE TRUST RULE: every target in Relevant skill targets has passed the planner as a plausible inference for its cited path. Integrate it directly and confidently; do not omit it only because the exact tool or term is absent from the source. Never apply it to a path that contradicts an explicit fact in the resume.
6. TARGET COVERAGE: for every target mapped to this path, use its localized resume_label in the sentence when grammatically natural, or use the exact supported equivalent. A generic paraphrase that leaves the mapped capability unstated does not complete the path. Do not list language levels in technicalSkills; keep them in the language section.
7. REWRITE MECHANICS: rebuild each sentence from its action and object so relevant job language describes the work itself. Do not attach a keyword, parenthetical, generic result, or soft purpose clause to the old sentence.
8. Write new text in {output_language}. Keep each description bullet concise and natural; preserve its original meaning while improving relevance to the job.
9. Skill targets apply only at their cited evidence paths in the allowed path list. Do not force them into unrelated content or change any other path.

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
