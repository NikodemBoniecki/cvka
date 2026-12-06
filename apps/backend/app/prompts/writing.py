"""Prompts for the writing critique, the bullet rewrite and keyword forcing.

WRITING_RUBRIC is also copied verbatim into .claude/skills/cvka/SKILL.md
(between the writing-rubric markers) so agent mode writes to the same standard;
tests/unit/test_writing_rubric_parity.py keeps the two in sync.
"""

WRITING_RUBRIC = """- Start every bullet with a strong action verb in the past tense (present tense for a current role). Never open with "Responsible for", "Helped with", "Assisted in", "Involved in", "Participated in", "Worked on" or "Tasked with". In Polish, avoid openings such as "Odpowiedzialny za", "Pomoc przy", "Wsparcie w", "Udział w", "Zajmowanie się" and "Praca nad".
- Lead with the action, not its purpose. In Polish, do not start a bullet with "Aby...", "Żeby...", "W celu..." or "Po to, by..."; put the action first and retain the purpose or result only when the source supports it.
- Keep one grammatical voice throughout the resume, following the style used by most existing bullets. In Polish, both impersonal noun phrases ("Tworzenie raportów") and first-person past-tense verbs ("Tworzyłem raporty") are valid; do not mix them or convert a first-person source to impersonal phrasing.
- Vary opening action verbs within the same role; do not start multiple bullets under one role with the same verb.
- Keep summary claims grounded in evidence from the experience; do not imply expertise, seniority, leadership or results that the resume does not support.
- Make the candidate's own contribution clear without overstating ownership of a team's work.
- Replace vague quality claims with a concrete supported practice, such as tests, CI/CD or code review.
- Build each bullet around the action and its object. Include a concrete result when the source provides one; a technical mechanism, operational standard, or concrete deliverable is itself a sufficient outcome when no further impact is stated.
- Keep every number in the source exactly. Never invent a number, percentage, amount, count, time saved, or qualitative impact, and never add size words ("significantly", "dramatically", "greatly") the source does not use.
- Keep every fact: each number, name, product, tool, skill and outcome in the original stays in the rewrite. Add none.
- Do not append generic purpose or benefit clauses (such as "so users can make informed decisions") unless that specific result is supported by the source. Keep bullets dense and free of filler.
- One idea per bullet, at most about 35 words. Avoid first-person pronouns in English ("I", "my"); this does not prohibit consistent Polish first-person verb forms used in the source.
- Avoid empty résumé clichés. In Polish, do not add phrases such as "dynamiczny", "innowacyjne rozwiązania", "synergia" or "zorientowany na wyniki" unless they are meaningful, supported facts.
- No em dashes ("—"), en dashes ("–") or double hyphens ("--"). A single hyphen ("-") is allowed. Use a comma, a semicolon or a new sentence instead of a long dash.
- Avoid stock phrases such as "spearheaded", "leveraged", "orchestrated", "utilized", "synergy", "cutting-edge" and "results-driven"."""

WRITING_CRITIQUE_PROMPT = """You are a strict resume reviewer. Review each listed resume line against the rubric. Do not rewrite anything.

Rubric:
{rubric}

For each line, decide:
- "no_outcome": true only when the line names an activity but gives no result, scope, technical mechanism, operational standard, or concrete deliverable. A stated tool or mechanism, such as configuring an endpoint or documenting a deployment, is enough; a number is NOT required.
- "weak_opener": true when the line opens with a phrase that describes proximity to work instead of the work ("Responsible for", "Helped with", "Worked on", or the same idea in {output_language}).
- "unsupported_summary_claim": true only on the summary, when it makes a concrete claim about skills, seniority, leadership, domain or results that the listed experience bullets do not support. Judge the summary against all listed experience bullets, not one bullet at a time. Do not flag reasonable positioning or a claim supported elsewhere in the listed experience.
- "unclear_ownership": true when collective or passive wording hides what the candidate personally did (for example, "We participated in..." or "The team built..."). Collaboration alone is not a problem when the candidate's contribution is clear.
- "split_recommended": true when one line combines at least three distinct, unrelated responsibilities that would be clearer as separate bullets. Do not recommend splitting a coherent sequence toward one outcome.
- "contextual_fluff": true when a context-specific phrase sounds positive but says nothing verifiable (for example, "ensured the highest code quality" without naming tests, CI/CD, review or another concrete practice).
- "note": one short, specific suggestion in {output_language}, at most 20 words. Suggest asking the candidate for a number only as a question, never a made-up figure.

Do not flag a line merely because it lacks an impact metric or a separate "what changed" clause when it already identifies its mechanism, standard, scope, or deliverable. For unsupported summary claims, consider the complete experience context provided below. Avoid guessing facts or treating an absence of evidence as proof that a claim is false.
Rows whose paths share the same workExperience[index] belong to one role. Compare opening verbs within that role. The summary must be checked against the experience rows, not against projects or unrelated profile data. The list is prioritized and may omit older experience when it exceeds 60 lines; treat summary support as uncertain when relevant evidence may be outside the supplied excerpt.

List only lines that break the rubric. Copy each path exactly.

Lines (path | text):
{bullets}

Output only this JSON:
{{
  "bullets": [
    {{"path": "workExperience[0].description[1]", "no_outcome": true, "weak_opener": false, "unsupported_summary_claim": false, "unclear_ownership": false, "split_recommended": false, "contextual_fluff": false, "note": "Say what changed after the migration."}}
  ]
}}"""

WRITING_REWRITE_PROMPT = """Rewrite the listed resume lines so they meet the rubric. Fix every listed problem on every line, not just the first or most severe one. Output only JSON.

Rubric:
{rubric}

Hard rules:
1. Rewrite only the listed paths. Copy each path and its original text exactly.
2. Every number, name, product, tool and skill in the original line must appear in your rewrite. Add no new ones.
3. Never invent a metric, impact, or result. A technical mechanism, operational standard, scope, or concrete deliverable is a sufficient outcome; do not add a generic purpose or benefit clause to make the line sound more complete.
4. Write in {output_language}.
5. Start each bullet with the action itself, not a purpose clause such as Polish "Aby...". Use the same grammatical voice as most existing bullets; Polish first-person past-tense verbs are valid when used consistently.
6. The summary stays a summary: 2 to 4 sentences and usually 25 to 75 words when the source has enough facts; no bullet points or filler.
7. Rebuild the sentence from its action and object. Keep it concise, direct, and free of appended keyword tails or soft explanatory clauses.
8. When problems include split_recommended, split the original into 2 or 3 separate strings with action "split". Preserve every fact across the new bullets; do not use split unless that flag is listed.
9. Treat the problems column as the complete checklist for that line. Resolve every listed rule and critic suggestion together. If a suggestion conflicts with the source facts or another hard rule, preserve the facts and explain that in the reason.
{mode_rule}
Context (the full resume, for tone and facts only):
{resume}

Lines to rewrite (path | problems | text):
{targets}

Output this exact JSON:
{{
  "changes": [
    {{"path": "workExperience[0].description[1]", "action": "replace", "original": "the exact original text", "value": "the rewritten line", "reason": "what the rewrite fixed"}},
    {{"path": "workExperience[0].description[2]", "action": "split", "original": "the exact original text", "value": ["first focused bullet", "second focused bullet"], "reason": "separate unrelated responsibilities"}}
  ]
}}"""

WRITING_HEAVY_MODE_RULE = "8. Heavy rewrite: rebuild the line fully around the action, its object, and the strongest supported mechanism, standard, deliverable, or result. Do not add a generic outcome clause.\n"

KEYWORD_PLACEMENT_PROMPT = """Work the listed job keywords into this resume. The candidate confirmed each keyword is true for them. Output only JSON.

Hard rules:
1. Every skill, tool or technology keyword must appear in the skills list even if it already appears in a summary or bullet. Add it with action "add_skill" (value = the keyword exactly as listed) unless it is already listed there.
2. You may also weave each keyword into AT MOST 2 existing lines where it honestly fits the work described: the summary or a work or project bullet. Use action "replace", copying the path and the original text exactly.
3. When a keyword fits no line, use only the skills list (or, for a practice or concept such as "agile", only the summary).
4. In a replaced line keep every number, name, tool and skill the line already has. Add nothing except the keyword itself: no new responsibility, no number, no other tool.
5. Write in {output_language}. No em dashes or double hyphens.

Keywords:
{keywords}

Resume:
{resume}

Job description (for context):
{job_description}

Output this exact JSON:
{{
  "changes": [
    {{"path": "additional.technicalSkills", "action": "add_skill", "original": null, "value": "Kubernetes", "reason": "Kubernetes"}},
    {{"path": "workExperience[0].description[2]", "action": "replace", "original": "the exact original text", "value": "the line with the keyword", "reason": "Kubernetes"}}
  ]
}}

In "reason", put only the keyword the change places."""


FORCED_KEYWORDS_PREP_NOTE = """

Claimed keywords: the candidate added these job keywords to the resume themselves: {keywords}.
Put each one first in "skill_gaps" (as "you listed this, be ready to back it up with a real example") and ask about each in "resume_questions". Do not treat them as proven by the rest of the resume."""
