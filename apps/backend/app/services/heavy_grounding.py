"""Fact provenance, clarification and deterministic checks for Heavy tailoring."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from typing import Any

from app.llm import complete_json, get_llm_config, get_model_name, get_safe_max_tokens
from app.prompts.heavy import HEAVY_ATS_PLAN_PROMPT, HEAVY_CRITIC_PROMPT
from app.services.ats_matching import ats_term_matches, skill_phrase_matches
from app.services.improver import _validate_resume_result
from app.services.resume_preservation import finalize_ai_resume
from app.services.text_match import keyword_in_text
from app.services.writing_quality import scrub_em_dashes

_HR_MARKER = re.compile(r"\s*\((?:m\s*/\s*w|k\s*/\s*m|f\s*/\s*m)[^)]*\)", re.I)
_NON_CONCRETE_REQUIREMENT = re.compile(
    r"\b(?:\d+\s*\+?\s*(?:lat|lata|rok|roku|years?|yrs?)|experience|doświadczeni\w*|"
    r"staż\w*|seniority|komunikac\w*|communication|teamwork|praca zespołowa|"
    r"leadership|przywództw\w*|motywac\w*|motivation|kreatywn\w*|"
    r"creative|adaptability|elastycznoś\w*|samodzielnoś\w*|independence)\b",
    re.I,
)


def source_with_confirmed_skills(
    source: dict[str, Any], skills: list[dict[str, str]] | None, language: str = "en"
) -> dict[str, Any]:
    """Use stored candidate attestations as source facts without editing the master CV."""
    enriched = copy.deepcopy(source)
    technical = enriched.setdefault("additional", {}).setdefault("technicalSkills", [])
    known = {str(skill).casefold() for skill in technical}
    attested: dict[str, dict[str, str]] = {}
    for item in skills or []:
        keyword = str(item.get("keyword") or "").strip()
        level = item.get("level")
        if not keyword or level not in {"used", "basic"}:
            continue
        previous = attested.get(keyword.casefold())
        if previous and previous.get("level") == "used" and level == "basic":
            continue
        attested[keyword.casefold()] = item
    for item in attested.values():
        keyword = str(item["keyword"]).strip()
        level = item["level"]
        if level == "basic" and keyword.casefold() in known:
            continue
        label = (
            keyword
            if level == "used"
            else f"{keyword} ({'podstawy' if language == 'pl' else 'basic'})"
        )
        if label.casefold() not in known:
            technical.append(label)
            known.add(label.casefold())
    return enriched


def missing_heavy_questions(
    source: dict[str, Any], keywords: dict[str, Any], language: str = "en"
) -> list[dict[str, str]]:
    """Ask about every offer skill without evidence anywhere in the current CV."""
    categories = keywords.get("requirement_categories")
    hard = (
        categories.get("hard_skills_and_tools")
        if isinstance(categories, dict)
        else None
    )
    requirements = [
        *(keywords.get("required_skills") or []),
        *(keywords.get("preferred_skills") or []),
        *(hard if isinstance(hard, list) else []),
    ]
    logistics = (
        {
            term.strip().casefold()
            for term in (categories.get("logistics_and_conditions") or [])
            if isinstance(term, str) and term.strip()
        }
        if isinstance(categories, dict)
        else set()
    )
    source_texts = _source_texts(source)
    seen: set[str] = set()
    questions: list[dict[str, str]] = []
    for requirement in requirements:
        if not isinstance(requirement, str) or not requirement.strip():
            continue
        term = requirement.strip()
        key = term.casefold()
        if key in seen or key in logistics:
            continue
        seen.add(key)
        if any(ats_term_matches(term, text, source) for text in source_texts):
            continue
        questions.append(
            {
                "id": f"q{len(questions) + 1}",
                "keyword": term,
                "question": (
                    f"Czy możesz potwierdzić: {term}?"
                    if language.startswith("pl")
                    else f"Can you confirm: {term}?"
                ),
            }
        )
    return questions


def _is_clarifiable_requirement(row: dict[str, Any], keyword: str) -> bool:
    """Restrict optional questions to named tools, standards and credentials."""
    if _NON_CONCRETE_REQUIREMENT.search(keyword):
        return False
    kind = row.get("question_kind")
    return kind in {None, "tool", "standard", "credential"}


def _normalize_match_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _skill_word_stems(text: str) -> set[str]:
    """Use conservative word stems for critic-vetted editorial skill labels."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return {word[:5] for word in re.findall(r"\w+", plain) if len(word) >= 5}


def _source_texts(value: Any) -> list[str]:
    """Collect actual source strings without JSON escaping for evidence matching."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [text for item in value for text in _source_texts(item)]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _source_texts(item)]
    return []


def _entry_sections(source: dict[str, Any]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Include item-based custom sections when they hold experience or projects."""
    sections = [
        (
            section,
            [
                entry
                for entry in source.get(section, []) or []
                if isinstance(entry, dict)
            ],
        )
        for section in ("workExperience", "personalProjects")
    ]
    for key, custom in (source.get("customSections") or {}).items():
        if isinstance(custom, dict) and isinstance(custom.get("items"), list):
            sections.append(
                (
                    f"customSections.{key}",
                    [item for item in custom["items"] if isinstance(item, dict)],
                )
            )
    return sections


def confirmed_answers(answers: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """Only substantive affirmative answers can extend the fact base."""
    accepted: list[dict[str, str]] = []
    for answer in answers or []:
        text = str(answer.get("answer", "")).strip()
        if re.search(
            r"\b(?:no|nie|never|not used|did not|haven't|hasn't|n/a|nie używa\w*|nie miał\w*|will learn|want to learn|plan to learn|maybe|perhaps|not sure|planuję|zamierzam|chciałbym|chciałabym)\b",
            text,
            re.I,
        ):
            continue
        min_words = 2 if answer.get("_plan_verified") == "true" else 4
        if len(text.split()) < min_words:
            continue
        accepted.append(answer)
    return accepted


def source_fingerprint(source: dict[str, Any], job: str) -> str:
    """Bind answers to a particular resume and offer version."""
    payload = json.dumps([source, job], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def get_original_resume_data(resume: dict[str, Any]) -> dict[str, Any] | None:
    """Use the edited structured master as the factual Heavy source."""
    data = resume.get("processed_data")
    if not data and resume.get("content_type") == "json":
        try:
            data = json.loads(resume["content"])
        except (json.JSONDecodeError, KeyError, TypeError):
            return None
    return data if isinstance(data, dict) else None


def validate_heavy_resume(value: Any, fallback: dict[str, Any]) -> dict[str, Any]:
    """Repair the common empty-list custom-section shape before schema validation."""
    if not isinstance(value, dict):
        return _validate_resume_result(value)
    normalized = copy.deepcopy(value)
    if not isinstance(normalized.get("customSections"), dict):
        source_custom = fallback.get("customSections")
        normalized["customSections"] = copy.deepcopy(
            source_custom if isinstance(source_custom, dict) else {}
        )
    return _validate_resume_result(normalized)


def fact_base(
    source: dict[str, Any], answers: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    """Keep source wording and per-entry provenance visible to the writer."""
    entries: dict[str, list[dict[str, Any]]] = {}
    for section, section_entries in _entry_sections(source):
        entries[section] = []
        for entry in section_entries:
            entries[section].append(
                {
                    "id": entry.get("id"),
                    "identity": {
                        key: entry.get(key)
                        for key in ("title", "company", "name", "role", "years")
                        if entry.get(key)
                    },
                    "verified_tasks": [
                        row
                        for row in entry.get("description", [])
                        if isinstance(row, str) and row.strip()
                    ],
                }
            )
    thin = any(
        len(entry["verified_tasks"]) < 3
        for section in entries.values()
        for entry in section
    )
    named_projects = [
        entry.get("name")
        for entry in source.get("personalProjects", []) or []
        if isinstance(entry, dict) and entry.get("name")
    ]
    anchors: dict[str, Any] = {
        "entries": [
            {"section": section, "id": entry.get("id"), **entry["identity"]}
            for section, section_entries in entries.items()
            for entry in section_entries
        ],
        "education": source.get("education", []),
        "certifications": source.get("additional", {}).get(
            "certificationsTraining", []
        ),
        "named_tools": source.get("additional", {}).get("technicalSkills", []),
        "hard_numbers": list(
            dict.fromkeys(
                number
                for text in _source_texts(source)
                for number in re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:%|[KkMm])?\b", text)
            )
        ),
        "named_projects": list(dict.fromkeys(named_projects)),
        "dates": list(
            dict.fromkeys(
                date
                for text in _source_texts(source)
                for date in re.findall(
                    r"\b(?:19|20)\d{2}(?:\s*[-–—/]\s*(?:(?:19|20)\d{2}|present|current|obecnie))?\b",
                    text,
                    re.I,
                )
            )
        ),
    }
    actions = [
        {"section": section, "entry_id": entry.get("id"), "fact": task}
        for section, section_entries in entries.items()
        for entry in section_entries
        for task in entry["verified_tasks"]
    ]
    return {
        "hard_anchors": anchors,
        "immutable_anchors": anchors,
        "role_lens_synthesis": {
            "allowed": [
                "Reframe verified actions through the target role's perspective.",
                "Infer a logical business, operational or organizational purpose from verified actions.",
                "Synthesize soft, analytical and organizational capabilities that reasonably follow from verified actions.",
                "Separate distinct supported facets of a compound fact into non-redundant bullets.",
            ],
            "constraints": [
                "Do not add organizations, positions, dates, numbers, metrics, named projects, tools, technologies, systems or credentials absent from the source or approved answers.",
                "Do not turn general or basic familiarity into a claim of practical use.",
            ],
        },
        "verified_actions_and_facts": actions,
        "editorial_freedom": (
            "Fully re-architect verified actions through the target role's lens. "
            "Synthesize and unpack distinct supported actions, infer their logical "
            "business or operational purpose, and express soft, analytical and "
            "organizational capabilities that follow from those actions. Preserve "
            "all hard anchors; never invent tools, technologies, systems, credentials, "
            "organizations, positions, dates, numbers or metrics."
        ),
        "source_sections": source,
        "candidate_status": source.get("summary", ""),
        "thin_cv": thin,
        "entries": entries,
        "verified_skills": source.get("additional", {}).get("technicalSkills", []),
        "education": source.get("education", []),
        "languages": source.get("additional", {}).get("languages", []),
        "certifications": source.get("additional", {}).get(
            "certificationsTraining", []
        ),
        "confirmed_answers": confirmed_answers(answers),
    }


async def analyze_heavy_offer(
    source: dict[str, Any],
    job_description: str,
    language: str,
    answers: list[dict[str, str]] | None = None,
    *,
    scored_terms: list[str] | None = None,
    target_pages: int = 1,
) -> dict[str, Any]:
    """Plan requirement evidence, role-lens bridges and bullet angles."""
    config = get_llm_config()
    canonical_terms = {
        term.strip().casefold(): term.strip()
        for term in scored_terms or []
        if isinstance(term, str) and term.strip()
    }

    def require_scored_term_classification(value: dict[str, Any]) -> dict[str, Any]:
        """Retry incomplete plans before their vocabulary can reach the writer."""
        if not canonical_terms:
            return value
        classifications = [
            {
                term.strip().casefold()
                for term in (value.get(key) or [])
                if isinstance(term, str)
            }
            for key in ("verifiable_requirements", "conceptual_and_transferable")
        ]
        missing = canonical_terms.keys() - classifications[0] - classifications[1]
        duplicated = classifications[0] & classifications[1] & canonical_terms.keys()
        if missing or duplicated:
            raise ValueError(
                "Heavy ATS plan has "
                f"{len(missing)} unclassified and {len(duplicated)} duplicate scored terms"
            )
        return value

    planning_facts = fact_base(source)
    planning_facts["submitted_answers"] = answers or []
    raw = await complete_json(
        prompt=HEAVY_ATS_PLAN_PROMPT.format(
            fact_base=json.dumps(planning_facts, ensure_ascii=False),
            job_description=job_description,
            ats_score_terms=json.dumps(
                list(canonical_terms.values()), ensure_ascii=False
            ),
            target_pages=target_pages,
            user_answers=json.dumps(answers or [], ensure_ascii=False),
        ),
        system_prompt=(
            "Classify hard requirements using literal evidence. Map supported "
            "conceptual requirements to source entries using grounded action "
            "synthesis, and plan distinct bullets within each entry budget. Return JSON only."
        ),
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        response_validator=require_scored_term_classification,
        schema_type="keywords",
        operation_name="heavy_ats_plan",
    )
    if not isinstance(raw, dict):
        raise ValueError("Heavy ATS plan did not return an object")
    approved_answer_ids = {
        answer_id
        for answer_id in (raw.get("confirmed_answer_ids") or [])
        if isinstance(answer_id, str)
        and any(answer.get("id") == answer_id for answer in answers or [])
    }
    approved_answers = confirmed_answers(
        [
            {**answer, "_plan_verified": "true"}
            for answer in answers or []
            if answer.get("id") in approved_answer_ids
        ]
    )
    evidence_texts = [
        _normalize_match_text(text)
        for text in _source_texts(source) + _source_texts(approved_answers)
    ]
    source_evidence_texts = [
        _normalize_match_text(text) for text in _source_texts(source)
    ]
    evidence_text = " ".join(evidence_texts)
    offer_text = job_description.casefold()

    def phrases(key: str) -> list[str]:
        values = raw.get(key)
        return (
            [
                canonical_terms.get(v.strip().casefold(), v.strip())
                for v in values
                if isinstance(v, str)
                and v.strip()
                and (
                    v.strip().casefold() in offer_text
                    or v.strip().casefold() in canonical_terms
                )
            ]
            if isinstance(values, list)
            else []
        )

    hard = phrases("verifiable_requirements")
    conceptual = phrases("conceptual_and_transferable")
    bridgeable_terms = {phrase.casefold() for phrase in [*conceptual, *hard]}

    def evidence_location(evidence: str) -> tuple[str | None, Any]:
        normalized = _normalize_match_text(evidence)
        for section, section_entries in _entry_sections(source):
            for entry in section_entries:
                if any(
                    normalized in _normalize_match_text(text)
                    for text in entry.get("description", [])
                    if isinstance(text, str)
                ):
                    return section, entry.get("id")
        if normalized in _normalize_match_text(str(source.get("summary") or "")):
            return "summary", None
        for entry in source.get("education", []) or []:
            if isinstance(entry, dict) and any(
                normalized in _normalize_match_text(text)
                for text in _source_texts(entry)
            ):
                return "education", entry.get("id")
        for key, value in (source.get("additional") or {}).items():
            if any(
                normalized in _normalize_match_text(text)
                for text in _source_texts(value)
            ):
                return f"additional.{key}", None
        if any(
            normalized in _normalize_match_text(text)
            for text in _source_texts(approved_answers)
        ):
            return "confirmed_answers", None
        return None, None

    valid_entries = {
        (section, str(entry.get("id")))
        for section, section_entries in _entry_sections(source)
        for entry in section_entries
    }
    approved_answer_by_id = {
        str(answer.get("id")): answer
        for answer in approved_answers
        if answer.get("level") == "used"
    }
    bridges: list[dict[str, Any]] = []
    answer_phrase_entries: dict[tuple[str, str], set[tuple[str, str]]] = {}

    def accept_bridges(rows: Any) -> None:
        """Keep hard evidence literal and map soft synthesis to source entries."""
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            phrase = row.get("offer_phrase", row.get("requirement"))
            evidence = row.get("verified_cv_evidence", row.get("quote"))
            if not isinstance(phrase, str) or not isinstance(evidence, str):
                continue
            if phrase.strip().casefold() not in bridgeable_terms or (
                canonical_terms and phrase.strip().casefold() not in canonical_terms
            ):
                continue
            normalized = _normalize_match_text(evidence)
            if not normalized:
                continue
            canonical_phrase = canonical_terms.get(
                phrase.strip().casefold(), phrase.strip()
            )
            is_conceptual = phrase.strip().casefold() in {
                term.casefold() for term in conceptual
            } and phrase.strip().casefold() not in {term.casefold() for term in hard}
            raw_section = row.get("section")
            raw_entry_id = row.get("entry_id")
            raw_answer_ids = row.get("supporting_answer_ids")
            supporting_answer_ids = (
                list(
                    dict.fromkeys(
                        str(answer_id)
                        for answer_id in raw_answer_ids
                        if isinstance(answer_id, (str, int))
                        and str(answer_id) in approved_answer_by_id
                        and keyword_in_text(
                            str(
                                approved_answer_by_id[str(answer_id)].get("keyword")
                                or ""
                            ),
                            phrase,
                        )
                    )
                )
                if isinstance(raw_answer_ids, list)
                else []
            )
            valid_location = (
                isinstance(raw_section, str)
                and (raw_section, str(raw_entry_id)) in valid_entries
            )
            if supporting_answer_ids and not valid_location:
                continue
            literal_source_evidence = any(
                normalized in text for text in source_evidence_texts
            )
            literal_approved_answer = any(
                normalized
                in _normalize_match_text(
                    str(approved_answer_by_id[answer_id].get("answer") or "")
                )
                for answer_id in supporting_answer_ids
            )
            if is_conceptual:
                if not valid_location:
                    continue
                section, entry_id = raw_section, raw_entry_id
            else:
                if not literal_source_evidence and not (
                    literal_approved_answer and supporting_answer_ids
                ):
                    continue
                if literal_source_evidence:
                    section, entry_id = evidence_location(evidence)
                elif valid_location and supporting_answer_ids:
                    section, entry_id = raw_section, raw_entry_id
                else:
                    section, entry_id = evidence_location(evidence)
            mapped_location = (str(section or ""), str(entry_id or ""))
            supporting_answer_ids = [
                answer_id
                for answer_id in supporting_answer_ids
                if mapped_location
                in answer_phrase_entries.get(
                    (answer_id, canonical_phrase.casefold()), set()
                )
                or len(
                    answer_phrase_entries.get(
                        (answer_id, canonical_phrase.casefold()), set()
                    )
                )
                < 2
            ]
            if not literal_source_evidence and not supporting_answer_ids:
                continue
            bridge_key = (
                canonical_phrase.casefold(),
                str(section or ""),
                str(entry_id or ""),
            )
            if any(
                (
                    bridge["offer_phrase"].casefold(),
                    str(bridge.get("section") or ""),
                    str(bridge.get("entry_id") or ""),
                )
                == bridge_key
                for bridge in bridges
            ):
                continue
            bridges.append(
                {
                    "offer_phrase": canonical_phrase,
                    "verified_cv_evidence": evidence,
                    "section": section,
                    "entry_id": entry_id,
                    "supporting_answer_ids": supporting_answer_ids,
                }
            )
            for answer_id in supporting_answer_ids:
                answer_phrase_entries.setdefault(
                    (answer_id, canonical_phrase.casefold()), set()
                ).add(mapped_location)

    accept_bridges(raw.get("semantic_bridges"))
    verified_stems = _skill_word_stems(
        " ".join(_source_texts(source) + _source_texts(approved_answers))
    )
    bridge_skill_terms = [
        bridge["offer_phrase"]
        for bridge in bridges
        if isinstance(bridge.get("offer_phrase"), str)
    ]
    professional_skill_terms = list(
        dict.fromkeys(
            term.strip()
            for term in (raw.get("professional_skill_terms") or [])
            if isinstance(term, str)
            and 1 <= len(term.strip().split()) <= 4
            and term.strip().casefold() not in {phrase.casefold() for phrase in hard}
            and (
                _skill_word_stems(term) & verified_stems
                or any(
                    skill_phrase_matches(term, bridge_term)
                    for bridge_term in bridge_skill_terms
                )
            )
        )
    )
    source_skills = {
        skill.strip().casefold(): skill.strip()
        for skill in source.get("additional", {}).get("technicalSkills", [])
        if isinstance(skill, str) and skill.strip()
    }
    skills_to_drop = list(
        dict.fromkeys(
            source_skills[term.strip().casefold()]
            for term in (raw.get("skills_to_drop") or [])
            if isinstance(term, str) and term.strip().casefold() in source_skills
        )
    )
    eligible_questions = [
        row
        for row in raw.get("clarifying_questions") or []
        if isinstance(row, dict)
        and isinstance(row.get("question"), str)
        and (keyword := row.get("target_keyword")) in hard
        and _is_clarifiable_requirement(row, keyword)
        and keyword.casefold() not in evidence_text
    ]
    questions = [
        {
            "id": f"q{index + 1}",
            "keyword": row["target_keyword"],
            "question": row["question"],
        }
        for index, row in enumerate(eligible_questions[:4])
    ]
    role_title = raw.get("clean_role_title")
    if not isinstance(role_title, str) or not role_title.strip():
        raise ValueError("Heavy ATS plan omitted the target role")
    entry_budgets = [
        {
            "section": row["section"],
            "entry_id": row["entry_id"],
            "bullets": max(1, min(5, row["bullets"])),
        }
        for row in (raw.get("entry_budgets") or [])
        if isinstance(row, dict)
        and (row.get("section"), str(row.get("entry_id"))) in valid_entries
        and isinstance(row.get("bullets"), int)
    ]
    budget_by_entry = {
        (row["section"], str(row["entry_id"])): row["bullets"] for row in entry_budgets
    }
    phrase_lookup = {phrase.casefold(): phrase for phrase in [*hard, *conceptual]}
    bullet_synthesis_plan: list[dict[str, Any]] = []
    for row in raw.get("bullet_synthesis_plan") or []:
        if not isinstance(row, dict):
            continue
        section = row.get("section")
        entry_id = row.get("entry_id")
        key = (section, str(entry_id))
        budget = budget_by_entry.get(key)
        raw_bullets = row.get("bullets")
        if budget is None or not isinstance(raw_bullets, list):
            continue
        bullets = []
        for bullet in raw_bullets[:budget]:
            if not isinstance(bullet, dict):
                continue
            angle = bullet.get("angle")
            if not isinstance(angle, str) or not angle.strip():
                continue
            raw_requirements = bullet.get("requirements", [])
            requirements = (
                [
                    phrase_lookup[item.strip().casefold()]
                    for item in raw_requirements
                    if isinstance(item, str)
                    and item.strip().casefold() in phrase_lookup
                ]
                if isinstance(raw_requirements, list)
                else []
            )
            bullets.append(
                {
                    "angle": angle.strip(),
                    "requirements": list(dict.fromkeys(requirements)),
                }
            )
        if bullets:
            bullet_synthesis_plan.append(
                {"section": section, "entry_id": entry_id, "bullets": bullets}
            )
    return {
        "target_language": str(raw.get("target_language") or language),
        "career_stage": (
            raw.get("career_stage")
            if raw.get("career_stage")
            in {
                "no_experience",
                "entry_or_internships",
                "mid_level",
                "senior_or_lead",
                "career_changer",
            }
            else "mid_level"
        ),
        "clean_role_title": role_title.strip(),
        "ats_score_terms": list(canonical_terms.values()),
        "verifiable_requirements": hard,
        "conceptual_and_transferable": conceptual,
        "semantic_bridges": bridges,
        "entry_budgets": entry_budgets,
        "bullet_synthesis_plan": bullet_synthesis_plan,
        "professional_skill_terms": professional_skill_terms,
        "skills_to_drop": skills_to_drop,
        "clarifying_questions": questions,
        "confirmed_answer_ids": [str(answer["id"]) for answer in approved_answers],
    }


def clarification_questions(
    source: dict[str, Any], keywords: dict[str, Any], language: str = "en"
) -> list[dict[str, str]]:
    """Ask about missing offer skills and thin entries, without claiming them."""
    facts = fact_base(source)
    known = json.dumps(facts, ensure_ascii=False).casefold()
    questions: list[dict[str, str]] = []
    skills = [
        *keywords.get("required_skills", []),
        *keywords.get("preferred_skills", []),
    ]
    for skill in skills:
        if not isinstance(skill, str) or not skill.strip() or len(skill.split()) > 4:
            continue
        if skill.casefold() in known:
            continue
        questions.append(
            {
                "id": f"skill_{len(questions)}",
                "keyword": skill,
                "question": (
                    f"Czy masz praktyczne doświadczenie z: {skill}? Jeśli tak, gdzie i co dokładnie robiłeś(-aś)?"
                    if language == "pl"
                    else f"Have you used {skill}? If yes, where and what exactly did you do?"
                ),
            }
        )
        if len(questions) == 2:
            break
    if facts["thin_cv"]:
        if not facts["entries"]["personalProjects"]:
            questions.append(
                {
                    "id": "detail_projects",
                    "keyword": "",
                    "question": (
                        "Czy podczas nauki wykonywałeś(-aś) konkretne zadania techniczne? Podaj zadanie i użyte narzędzia, które możesz potwierdzić."
                        if language == "pl"
                        else "Did you complete a specific technical task during your studies? Describe the task and tools you can confirm."
                    ),
                }
            )
        for section in ("workExperience", "personalProjects"):
            for entry in facts["entries"][section]:
                if len(entry["verified_tasks"]) >= 3:
                    continue
                identity = entry["identity"]
                name = (
                    identity.get("company")
                    or identity.get("name")
                    or identity.get("title")
                    or "wpis"
                )
                questions.append(
                    {
                        "id": f"detail_{section}_{entry['id']}",
                        "keyword": "",
                        "question": (
                            f"Jakie konkretne czynności, narzędzia lub wyniki możesz potwierdzić dla: {name}? Wystarczy jedno zdanie."
                            if language == "pl"
                            else f"What specific tasks, tools or results can you confirm for {name}? One sentence is enough."
                        ),
                    }
                )
                if len(questions) == 4:
                    return questions
    return questions


def clean_headline(title: str, original: str, offer_role: str) -> str:
    """Remove HR suffixes and avoid exact offer-title copying."""
    cleaned = _HR_MARKER.sub("", title)
    cleaned = re.sub(r"\s*\([^)]*\)", "", cleaned)
    cleaned = re.sub(
        r"\b([\wąćęłńóśźż]+)/[\wąćęłńóśźż]+(?:ka|sza)\b", r"\1", cleaned, flags=re.I
    )
    cleaned = cleaned.strip(" -|,/")
    normalized_offer = re.sub(r"\s*\([^)]*\)", "", offer_role).strip(" -|,/")
    if not cleaned or cleaned.casefold() == normalized_offer.casefold():
        return _HR_MARKER.sub("", original).strip() or "Profil zawodowy"
    return cleaned


def _answers_for_entry(
    answers: list[dict[str, str]],
    entry: dict[str, Any],
    section: str,
    plan: dict[str, Any] | None = None,
    source: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Make confirmed checklist answers available while retaining their provenance."""
    entry_id = f"detail_{section}_{entry.get('id')}"
    names = [
        str(entry.get(key) or "").strip().casefold()
        for key in ("company", "name", "title", "role")
        if entry.get(key)
    ]
    question_keywords = {
        str(question.get("id")): str(question.get("target_keyword") or "").strip()
        for question in (plan.get("clarifying_questions") or [] if plan else [])
        if isinstance(question, dict)
    }
    planned_answer_entries = {
        str(answer_id): (str(bridge.get("section") or ""), str(bridge.get("entry_id")))
        for bridge in (plan.get("semantic_bridges") or [] if plan else [])
        if isinstance(bridge, dict)
        for answer_id in (bridge.get("supporting_answer_ids") or [])
    }
    other_entry_names = {
        str(other.get(key) or "").strip().casefold()
        for _, entries in _entry_sections(source or {})
        for other in entries
        if other is not entry
        for key in ("company", "name", "title")
        if other.get(key)
    }
    matched: list[dict[str, str]] = []
    for answer in answers:
        if answer.get("level") == "basic":
            continue
        answer_id = str(answer.get("id") or "")
        answer_text = str(answer.get("answer") or "").casefold()
        keyword = str(
            answer.get("keyword") or question_keywords.get(answer_id) or ""
        ).strip()
        names_this_entry = any(name and name in answer_text for name in names)
        planned_entry = planned_answer_entries.get(answer_id)
        answer_names_other_activity = not names_this_entry and (
            any(name in answer_text for name in other_entry_names)
            or (
                section == "workExperience"
                and bool(
                    re.search(
                        r"\b(project|projects|projekt\w*|studies|studiach)\b",
                        answer_text,
                    )
                )
            )
        )
        if planned_entry is not None:
            if planned_entry == (section, str(entry.get("id"))):
                matched.append({**answer, "keyword": keyword})
        elif answer_id == entry_id or names_this_entry:
            matched.append({**answer, "keyword": keyword})
        elif not answer_names_other_activity and (
            re.fullmatch(r"q[1-9]\d*", answer_id) or answer_id.startswith("skill_")
        ):
            matched.append({**answer, "keyword": keyword})
    return matched


def deterministic_audit(
    source: dict[str, Any],
    candidate: dict[str, Any],
    answers: list[dict[str, str]],
    offer_role: str,
    plan: dict[str, Any] | None = None,
    *,
    critic_approved_skills: set[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Fail closed on unsupported named terms and invalid skills."""
    result = copy.deepcopy(candidate)
    issues: list[str] = []
    approved_answers = confirmed_answers(answers)
    approved_global = " ".join(_source_texts(source) + _source_texts(approved_answers))
    source_skills = [
        skill
        for skill in (source.get("additional") or {}).get("technicalSkills", [])
        if isinstance(skill, str)
    ]
    basic_labels = {
        match.group(1).casefold(): skill
        for skill in source_skills
        if (match := re.fullmatch(r"(.+?) \((?:basic|podstawy)\)", skill, re.I))
        and match.group(1).casefold() not in {item.casefold() for item in source_skills}
    }
    hard = plan.get("verifiable_requirements", []) if plan else []
    bridges = plan.get("semantic_bridges", []) if plan else []
    skills_to_drop = {
        skill.casefold()
        for skill in (plan.get("skills_to_drop", []) if plan else [])
        if isinstance(skill, str)
    }
    project_names = {
        str(entry.get("name") or "").strip().casefold()
        for entry in source.get("personalProjects", [])
        if isinstance(entry, dict) and entry.get("name")
    }
    supported_concepts = {
        row["offer_phrase"].casefold()
        for row in bridges
        if isinstance(row, dict) and isinstance(row.get("offer_phrase"), str)
    }
    professional_concepts = {
        term.casefold()
        for term in (
            plan.get("professional_skill_terms", list(supported_concepts))
            if plan
            else supported_concepts
        )
        if isinstance(term, str)
    }
    transferable_concepts = {
        term.casefold()
        for term in (plan.get("conceptual_and_transferable", []) if plan else [])
        if isinstance(term, str)
    }
    source_stems = _skill_word_stems(approved_global)
    source_numbers = set(re.findall(r"\d+(?:[.,]\d+)?%?", approved_global))
    approved_skill_labels = {
        skill.casefold() for skill in critic_approved_skills or set()
    }
    for section, source_entries in _entry_sections(source):
        originals = {entry.get("id"): entry for entry in source_entries}
        if section.startswith("customSections."):
            section_key = section.partition(".")[2]
            container = result.setdefault("customSections", {}).setdefault(
                section_key, {}
            )
            candidate_entries = container.setdefault("items", [])
        else:
            candidate_entries = result.setdefault(section, [])
        if not isinstance(candidate_entries, list):
            candidate_entries = []
            if section.startswith("customSections."):
                container["items"] = candidate_entries
            else:
                result[section] = candidate_entries
        unknown = [
            entry.get("id")
            for entry in candidate_entries
            if isinstance(entry, dict) and entry.get("id") not in originals
        ]
        if unknown:
            issues.append(f"{section}: unverified entries {unknown}")
            candidate_entries[:] = [
                entry
                for entry in candidate_entries
                if isinstance(entry, dict) and entry.get("id") in originals
            ]
        for entry in candidate_entries:
            if not isinstance(entry, dict):
                continue
            original = originals.get(entry.get("id"))
            if original is None:
                continue
            for key in ("company", "name", "title", "role", "years"):
                if key in original and entry.get(key) != original[key]:
                    issues.append(f"{section}[{entry.get('id')}].{key}: changed anchor")
                    entry[key] = copy.deepcopy(original[key])
            approved_entry = " ".join(
                _source_texts(original)
                + _source_texts(
                    _answers_for_entry(
                        approved_answers, original, section, plan, source
                    )
                )
            )
            rows = entry.get("description", [])
            for index, row in enumerate(rows):
                if not isinstance(row, str):
                    continue
                novel_numbers = (
                    set(re.findall(r"\d+(?:[.,]\d+)?%?", row)) - source_numbers
                )
                if novel_numbers:
                    issues.append(
                        f"{section}[{entry.get('id')}].description[{index}]: novel number"
                    )
                    cleaned = row
                    for number in sorted(novel_numbers, key=len, reverse=True):
                        cleaned = re.sub(
                            rf"(?<!\w){re.escape(number)}(?!\w)", "", cleaned
                        )
                    rows[index] = re.sub(r"\s+([,.;:])", r"\1", cleaned)
                    row = rows[index]
                unsupported = [
                    term
                    for term in hard
                    if keyword_in_text(term, row)
                    and (
                        term.casefold() in basic_labels
                        or not skill_phrase_matches(term, approved_entry)
                    )
                ]
                if unsupported:
                    issues.append(
                        f"{section}[{entry.get('id')}].description[{index}]: {', '.join(unsupported)}"
                    )
                    cleaned = row
                    for term in unsupported:
                        cleaned = re.sub(
                            rf"(?<!\w){re.escape(term)}(?!\w)", "", cleaned, flags=re.I
                        )
                    cleaned = re.sub(r"\s+", " ", cleaned)
                    cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned).strip(" ,;:-")
                    rows[index] = cleaned
            entry["description"] = [
                row for row in rows if isinstance(row, str) and row.strip()
            ]
        present_ids = {
            entry.get("id") for entry in candidate_entries if isinstance(entry, dict)
        }
        for original in source_entries:
            if original.get("id") not in present_ids:
                issues.append(f"{section}[{original.get('id')}]: missing entry")
                candidate_entries.append(copy.deepcopy(original))
    if result.get("education") != source.get("education"):
        issues.append("education: changed anchor")
        result["education"] = copy.deepcopy(source.get("education", []))
    summary = result.get("summary")
    if isinstance(summary, str):
        novel_summary_numbers = (
            set(re.findall(r"\d+(?:[.,]\d+)?%?", summary)) - source_numbers
        )
        if novel_summary_numbers:
            issues.append("summary: novel number")
            for number in sorted(novel_summary_numbers, key=len, reverse=True):
                summary = re.sub(rf"(?<!\w){re.escape(number)}(?!\w)", "", summary)
            result["summary"] = re.sub(r"\s+([,.;:])", r"\1", summary).strip()
    for key in ("certificationsTraining", "languages"):
        if (result.get("additional") or {}).get(key) != (
            source.get("additional") or {}
        ).get(key):
            issues.append(f"additional.{key}: changed anchor")
            result.setdefault("additional", {})[key] = copy.deepcopy(
                (source.get("additional") or {}).get(key, [])
            )
    # The independent semantic auditor distinguishes a future interest in the
    # summary from a false claim of prior use; a string match cannot do that.
    additional = result.setdefault("additional", {})
    skills = []
    for skill in additional.get("technicalSkills", []):
        if not isinstance(skill, str) or len(skill.split()) > 4:
            issues.append(f"invalid skill: {skill}")
            continue
        if skill.casefold() in basic_labels:
            skill = basic_labels[skill.casefold()]
        if (
            skill.casefold() in project_names
            or skill.casefold() in skills_to_drop
            and skill.casefold() not in approved_skill_labels
        ):
            issues.append(f"irrelevant or project-name skill: {skill}")
            continue
        unverified_hard = any(
            keyword_in_text(term, skill) and not keyword_in_text(term, approved_global)
            for term in hard
            if isinstance(term, str)
        )
        skill_stems = _skill_word_stems(skill)
        grounded_synthesis = (
            skill.casefold() in approved_skill_labels
            and (
                skill.casefold() in transferable_concepts
                or bool(skill_stems)
                and skill_stems <= source_stems
            )
            and not unverified_hard
        )
        if unverified_hard or not (
            keyword_in_text(skill, approved_global)
            or any(skill_phrase_matches(skill, term) for term in professional_concepts)
            or grounded_synthesis
        ):
            issues.append(f"unsupported skill: {skill}")
            continue
        skills.append(skill)
    unique_skills = list({skill.casefold(): skill for skill in skills}.values())
    if len(unique_skills) > 20:
        issues.append(f"excess skill tags: {len(unique_skills) - 20}")
    additional["technicalSkills"] = unique_skills[:20]
    info = result.setdefault("personalInfo", {})
    original_title = source.get("personalInfo", {}).get("title", "")
    if plan and offer_role:
        current = str(info.get("title") or "").strip()
        role_prefix = current[: len(offer_role)]
        trailing = current[len(offer_role) :].strip()
        info["title"] = (
            offer_role
            if role_prefix.casefold() == offer_role.casefold()
            and trailing.startswith("(")
            else current
            if keyword_in_text(offer_role, current)
            else offer_role
        )
    else:
        info["title"] = clean_headline(
            str(info.get("title") or ""), str(original_title), offer_role
        )
    return result, issues


async def audit_heavy(
    source: dict[str, Any],
    candidate: dict[str, Any],
    answers: list[dict[str, str]],
    plan: dict[str, Any],
    fixed_row_sections: tuple[str, ...] = (),
) -> tuple[dict[str, Any], list[str]]:
    """Independent semantic review followed by code checks and source restoration."""
    facts = fact_base(source, answers)
    config = get_llm_config()
    raw = await complete_json(
        prompt=HEAVY_CRITIC_PROMPT.format(
            fact_base=json.dumps(facts, ensure_ascii=False),
            ats_plan=json.dumps(plan, ensure_ascii=False),
            candidate=json.dumps(candidate, ensure_ascii=False),
        ),
        system_prompt="You are a strict factual resume auditor. The offer is not evidence. Return JSON only.",
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        operation_name="heavy_fact_check",
    )
    violations = raw.get("violations") if isinstance(raw, dict) else None
    if not isinstance(violations, list):
        raise ValueError("Heavy factual audit did not return violations")
    if not violations:
        code_checked, code_issues = deterministic_audit(
            source,
            copy.deepcopy(candidate),
            answers,
            str(plan.get("clean_role_title") or ""),
            plan,
            critic_approved_skills={
                skill
                for skill in (candidate.get("additional") or {}).get(
                    "technicalSkills", []
                )
                if isinstance(skill, str)
            },
        )
        return (code_checked, code_issues) if code_issues else (candidate, [])
    if not isinstance(raw, dict) or not isinstance(raw.get("resume"), dict):
        raise ValueError("Heavy factual audit did not return a resume")
    checked = validate_heavy_resume(raw["resume"], candidate)
    checked = finalize_ai_resume(
        source,
        checked,
        allow_review_claims=True,
        allow_appended_rows=True,
        allow_restructured_rows=True,
        allow_novel_claims=True,
        allow_skill_rewrite=True,
        allow_headline_rewrite=True,
        allow_cross_section_summary_facts=True,
        fixed_row_sections=fixed_row_sections,
    )
    checked, code_issues = deterministic_audit(
        source,
        checked,
        answers,
        str(plan.get("clean_role_title") or ""),
        plan,
        critic_approved_skills={
            skill
            for skill in (raw["resume"].get("additional") or {}).get(
                "technicalSkills", []
            )
            if isinstance(skill, str)
        },
    )
    for _, entries in _entry_sections(checked):
        for entry in entries:
            if isinstance(entry.get("description"), list):
                entry["description"] = [
                    re.sub(r"(?<!\d)–|–(?!\d)", ", ", scrub_em_dashes(row)).replace(
                        "–", "-"
                    )
                    if isinstance(row, str)
                    else row
                    for row in entry["description"]
                ]
    return checked, [*violations, *code_issues]
