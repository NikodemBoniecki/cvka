"""Fact provenance, clarification and deterministic checks for Heavy tailoring."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from typing import Any

from app.llm import complete_json, get_llm_config, get_model_name, get_safe_max_tokens
from app.prompts.heavy import (
    HEAVY_ATS_PLAN_PROMPT,
    HEAVY_CRITIC_PROMPT,
    HEAVY_PLUS_COMPANY_RESEARCH_PROMPT,
    HEAVY_PLUS_INTERVIEW_PROMPT,
    RONALDINHO_INTERVIEW_PROMPT,
)
from app.schemas.models import DEFAULT_SECTION_META
from app.services.ats_matching import ats_term_matches, skill_phrase_matches
from app.services.improver import _validate_resume_result
from app.services.resume_preservation import (
    finalize_ai_resume,
    localize_heavy_section_labels,
)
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
_OFFER_SECTION = re.compile(
    r"^\s*(?:zakres\s+obowiązków|obowiązki|odpowiedzialności|wymagania|"
    r"doświadczenie|kwalifikacje|responsibilities|key\s+responsibilities|"
    r"duties|tasks|requirements|experience|qualifications)\s*[:\-–]?\s*(.*)$",
    re.IGNORECASE,
)
_NON_SKILL_OFFER_TEXT = re.compile(
    r"\b(?:benefit\w*|multisport|ubezpieczeni\w*|prywatn\w+\s+opiek\w+|"
    r"pełn\w+\s+etat|full[- ]time|salary|wynagrodzeni\w*|premi\w*)\b",
    re.IGNORECASE,
)
_LANGUAGE_REQUIREMENT = re.compile(
    r"\b(?:language|język\w*|english|german|french|spanish|italian|polish|"
    r"chinese|mandarin|russian|ukrainian|portuguese|dutch|swedish|norwegian|"
    r"angielski|niemiecki|francuski|hiszpański|włoski|polski|chiński|rosyjski)\b",
    re.I,
)
HEAVY_PROMPT_IDS = frozenset({"heavy", "heavy_plus"})
INTERVIEW_PROMPT_IDS = frozenset({"heavy", "heavy_plus", "ronaldinho"})
DIRECT_WRITER_PROMPT_IDS = frozenset({"heavy_plus", "ronaldinho"})
INTERVIEW_FACT_KINDS = frozenset(
    {
        "credential",
        "technical_skill",
        "soft_skill",
        "language",
        "experience",
        "logistics",
        "other",
    }
)
INTERVIEW_ANSWER_MODES = frozenset({"yes_no", "activities", "options"})
INTERVIEW_FACT_DESTINATIONS = {
    "credential": "certificationsTraining",
    "technical_skill": "technicalSkills",
    "soft_skill": "softSkills",
    "language": "languages",
}
CERTIFICATE_SECTION_LABELS = {
    "en": "Certificates and licenses",
    "es": "Certificaciones y licencias",
    "fr": "Certificats et licences",
    "ja": "資格・免許",
    "ko": "자격증 및 면허",
    "pl": "Certyfikaty i licencje",
    "pt": "Certificados e licenças",
    "zh": "证书与执照",
}
LANGUAGE_SECTION_LABELS = {
    "en": "Languages",
    "es": "Idiomas",
    "fr": "Langues",
    "ja": "言語",
    "ko": "언어",
    "pl": "Języki",
    "pt": "Idiomas",
    "zh": "语言",
}


def is_heavy_prompt(prompt_id: str | None) -> bool:
    """Whether a tailoring strategy uses the full-document Heavy pipeline."""
    return prompt_id in HEAVY_PROMPT_IDS


def requires_interview(prompt_id: str | None) -> bool:
    """Whether the app collects candidate answers before tailoring."""
    return prompt_id in INTERVIEW_PROMPT_IDS


def uses_direct_writer(prompt_id: str | None) -> bool:
    """Whether the selected mode writes directly without Heavy postprocessing."""
    return prompt_id in DIRECT_WRITER_PROMPT_IDS


def credential_items_match(left: str, right: str) -> bool:
    """Match equivalent credential labels despite punctuation or a parenthetical note."""

    def normalized(value: str) -> str:
        folded = unicodedata.normalize("NFKD", value.casefold())
        plain = "".join(char for char in folded if not unicodedata.combining(char))
        return " ".join(re.findall(r"[a-z0-9]+", plain))

    def forms(value: str) -> set[str]:
        result = {normalized(value)}
        suffix = re.search(r"\s*\(([^()]*)\)\s*$", value)
        if suffix:
            note_tokens = re.findall(r"[\w]+", suffix.group(1), re.UNICODE)
            # A parenthetical with a class, level, or other short code may be
            # part of the credential's identity, so only treat prose notes as
            # optional when comparing labels.
            if note_tokens and all(
                len(token) > 1 and not token.isdigit() for token in note_tokens
            ):
                result.add(normalized(value[: suffix.start()]))
        return result

    return bool(forms(left) & forms(right))


def interview_answer_instruction(
    level: str, keyword: str, selected_answer: str = ""
) -> str:
    """Turn an A/B/C choice into writing guidance instead of copy-ready CV text."""
    clean_keyword = keyword.strip()
    if level == "used":
        detail = selected_answer.strip()
        selected_detail = f" Candidate-confirmed detail: {detail}" if detail else ""
        return (
            f"A — CONFIRMED PRACTICAL EXPERIENCE: The candidate confirms practical use of "
            f"{clean_keyword}.{selected_detail} Use supported details in the summary or the "
            "relevant experience entry. In Skills, use only the clean competency/tool name; "
            "never copy this answer or its sentence into Skills."
        )
    if level == "basic":
        return (
            f"B — CONFIRMED IN A LIMITED SCOPE: The candidate confirms some exposure to "
            f"{clean_keyword}. Use it only to describe a specific action independently "
            "supported by the master CV. Do not copy the selected option. Do not use "
            "'basic', 'indirect', 'limited', or a disclaimer about lack of responsibility. "
            "Do not add it to Skills unless the master CV supports the clean competency name."
        )
    if level == "none":
        return (
            f"C — NO EXPERIENCE: The candidate confirms no experience with {clean_keyword}. "
            "Omit this topic entirely from the CV; do not mention the absence."
        )
    if level == "unknown":
        return (
            f"D — UNCONFIRMED: Do not infer experience with {clean_keyword}. "
            "Use only evidence stated in the master CV."
        )
    raise ValueError(f"Unsupported interview answer level: {level}")


def writer_interview_answers(
    answers: list[dict[str, str]] | None,
) -> list[dict[str, str]]:
    """Prepare answer metadata without exposing raw B/C option text to the writer."""
    prepared: list[dict[str, str]] = []
    for answer in answers or []:
        if answer.get("answer_mode") == "yes_no":
            state = answer.get("answer")
            fact_kind = str(answer.get("fact_kind") or "other")
            prepared.append(
                {
                    "id": str(answer.get("id") or ""),
                    "keyword": str(answer.get("keyword") or "").strip(),
                    "fact_kind": fact_kind,
                    "cv_category": INTERVIEW_FACT_DESTINATIONS.get(fact_kind, ""),
                    "cv_label": (
                        str(answer.get("cv_label") or "").strip()
                        if state == "yes"
                        else ""
                    ),
                    "status": "confirmed" if state == "yes" else "denied",
                }
            )
            continue
        level = str(answer.get("level") or "")
        keyword = str(answer.get("keyword") or "").strip()
        selected_answer = (
            str(answer.get("context") or answer.get("answer") or "")
            if level == "used"
            else ""
        )
        prepared.append(
            {
                "id": str(answer.get("id") or ""),
                "keyword": keyword,
                "level": level,
                "answer": interview_answer_instruction(level, keyword, selected_answer),
            }
        )
    return prepared


def ronaldinho_question_contexts(source: dict[str, Any]) -> list[dict[str, Any]]:
    """Return selectable work, education and project contexts from the CV."""
    contexts: list[dict[str, Any]] = []
    for section, title_keys, detail_keys in (
        ("workExperience", ("title",), ("company", "years")),
        ("education", ("institution", "degree"), ("degree", "years")),
        ("personalProjects", ("name",), ("role", "years")),
    ):
        entries = source.get(section)
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            title = next(
                (
                    str(entry.get(key) or "").strip()
                    for key in title_keys
                    if str(entry.get(key) or "").strip()
                ),
                "",
            )
            if not title:
                continue
            details = [
                str(entry.get(key) or "").strip()
                for key in detail_keys
                if str(entry.get(key) or "").strip()
                and str(entry.get(key) or "").strip() != title
            ]
            contexts.append(
                {
                    "id": f"{section}:{index}",
                    "section": section,
                    "entry_index": index,
                    "label": " · ".join([title, *details]),
                }
            )
    return contexts


def ronaldinho_writer_answers(
    source: dict[str, Any], answers: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Group confirmed quick selections by the CV entries they belong to."""
    contexts = {
        context["id"]: context for context in ronaldinho_question_contexts(source)
    }
    prepared: list[dict[str, Any]] = []
    prepared_by_context: dict[str, dict[str, Any]] = {}

    def action_key(action: str) -> str:
        return re.sub(r"\s+", " ", action).strip().rstrip(".,;:").casefold()

    for answer in answers or []:
        if answer.get("answer_mode") == "options":
            level = answer.get("level")
            if level in {"used", "basic", "none"}:
                prepared.append(
                    {
                        "id": str(answer.get("id") or ""),
                        "keyword": str(answer.get("keyword") or "").strip(),
                        "fact_kind": str(answer.get("fact_kind") or "technical_skill"),
                        "level": level,
                        "context": str(answer.get("context") or "").strip()
                        if level == "used"
                        else "",
                        "instruction": interview_answer_instruction(
                            str(level),
                            str(answer.get("keyword") or ""),
                            str(answer.get("context") or "") if level == "used" else "",
                        ),
                    }
                )
            continue
        if answer.get("answer_mode") == "yes_no":
            state = answer.get("answer")
            fact_kind = str(answer.get("fact_kind") or "other")
            cv_label = str(answer.get("cv_label") or "").strip()
            prepared.append(
                {
                    "id": str(answer.get("id") or ""),
                    "keyword": str(answer.get("keyword") or "").strip(),
                    "fact_kind": fact_kind,
                    "cv_category": INTERVIEW_FACT_DESTINATIONS.get(fact_kind),
                    "cv_label": cv_label if state == "yes" else "",
                    "status": "confirmed" if state == "yes" else "denied",
                    "cv_context": None,
                }
            )
            continue
        actions = answer.get("activities")
        actions = (
            [
                action.strip()
                for action in actions
                if isinstance(action, str) and action.strip()
            ]
            if isinstance(actions, list)
            else []
        )
        raw_context_ids = answer.get("context_ids")
        context_ids = (
            [str(context_id) for context_id in raw_context_ids]
            if isinstance(raw_context_ids, list)
            else ([str(answer["context_id"])] if answer.get("context_id") else [])
        )
        if not actions:
            prepared.append(
                {
                    "id": str(answer.get("id") or ""),
                    "keyword": str(answer.get("keyword") or "").strip(),
                    "confirmed_actions": [],
                    "cv_context": None,
                    "status": "none",
                }
            )
            continue

        keyword = str(answer.get("keyword") or "").strip()
        scoped_context_ids = context_ids or [""]
        for context_id in scoped_context_ids:
            context = contexts.get(context_id) if context_id else None
            if context_id and context is None:
                continue
            grouping_key = context_id or "__unassigned__"
            grouped = prepared_by_context.get(grouping_key)
            if grouped is None:
                grouped = {
                    "cv_context": context,
                    "confirmed_actions": [],
                    "keywords": [],
                    "status": "confirmed",
                }
                prepared_by_context[grouping_key] = grouped
                prepared.append(grouped)

            known_actions = {
                action_key(existing) for existing in grouped["confirmed_actions"]
            }
            for action in actions:
                if action_key(action) not in known_actions:
                    grouped["confirmed_actions"].append(action)
                    known_actions.add(action_key(action))
            if keyword and keyword.casefold() not in {
                existing.casefold() for existing in grouped["keywords"]
            }:
                grouped["keywords"].append(keyword)
    return prepared


def valid_interview_answers(
    source: dict[str, Any],
    questions: list[dict[str, Any]],
    answers: list[dict[str, Any]],
) -> bool:
    """Validate candidate responses against the prepared question contract."""
    if len(answers) > len(questions) or len(answers) > 8:
        return False
    by_id = {str(question.get("id") or ""): question for question in questions}
    if len(by_id) != len(questions):
        return False
    contexts = {item["id"] for item in ronaldinho_question_contexts(source)}
    received: set[str] = set()
    for answer in answers:
        answer_id = str(answer.get("id") or "")
        question = by_id.get(answer_id)
        if question is None or answer_id in received:
            return False
        received.add(answer_id)
        if (
            str(answer.get("keyword") or "").strip().casefold()
            != str(question.get("keyword") or "").strip().casefold()
        ):
            return False
        mode = question.get("answer_mode")
        if answer.get("answer_mode") != mode or answer.get("fact_kind") != question.get(
            "fact_kind"
        ):
            return False
        if answer.get("cv_label", "") != question.get("cv_label", ""):
            return False
        if mode == "yes_no":
            if answer.get("answer") not in {"yes", "no"}:
                return False
            if answer.get("activities") or answer.get("context_ids"):
                return False
        elif mode == "activities":
            actions = answer.get("activities")
            context_ids = answer.get("context_ids")
            none = answer.get("none")
            if (
                not isinstance(actions, list)
                or not isinstance(context_ids, list)
                or not isinstance(none, bool)
                or none != (not actions)
                or len(actions) > 4
                or any(
                    not isinstance(item, str)
                    or item not in question.get("activities", [])
                    for item in actions
                )
                or any(
                    not isinstance(item, str) or item not in contexts
                    for item in context_ids
                )
                or (actions and contexts and not context_ids)
                or (not actions and context_ids)
            ):
                return False
        elif mode == "options":
            if answer.get("level") not in {"used", "basic", "none"}:
                return False
            if answer.get("context") is not None and (
                not isinstance(answer.get("context"), str)
                or len(answer["context"]) > 500
            ):
                return False
        else:
            return False
    return received <= set(by_id)


def apply_confirmed_candidate_facts(
    resume: dict[str, Any], answers: list[dict[str, Any]], language: str
) -> dict[str, Any]:
    """Place affirmed, mapped candidate facts into their structured CV fields."""
    updated = copy.deepcopy(resume)
    additional = updated.setdefault("additional", {})
    custom_sections = updated.setdefault("customSections", {})
    if not isinstance(additional, dict):
        additional = {}
        updated["additional"] = additional
    if not isinstance(custom_sections, dict):
        custom_sections = {}
        updated["customSections"] = custom_sections
    required_sections: set[str] = set()
    for answer in answers:
        if answer.get("answer_mode") != "yes_no" or answer.get("answer") != "yes":
            continue
        fact_kind = str(answer.get("fact_kind") or "")
        destination = INTERVIEW_FACT_DESTINATIONS.get(fact_kind)
        label = str(answer.get("cv_label") or "").strip()
        if not destination or not label:
            continue
        if destination in {"certificationsTraining", "languages"}:
            required_sections.add(destination)
        preset_key = {
            "certificationsTraining": "preset:certificates",
            "languages": "preset:languages",
        }.get(destination)
        custom = custom_sections.get(preset_key) if preset_key else None
        if isinstance(custom, dict) and custom.get("sectionType") == "stringList":
            values = custom.get("strings")
            if not isinstance(values, list):
                values = []
                custom["strings"] = values
        elif isinstance(custom, dict) and custom.get("sectionType") == "itemList":
            entries = custom.get("items")
            if not isinstance(entries, list):
                entries = []
                custom["items"] = entries
            if not any(
                isinstance(entry, dict)
                and (
                    credential_items_match(str(entry.get("title") or "").strip(), label)
                    if destination == "certificationsTraining"
                    else str(entry.get("title") or "").strip().casefold()
                    == label.casefold()
                )
                for entry in entries
            ):
                entries.append({"id": len(entries) + 1, "title": label})
            values = None
        else:
            values = additional.setdefault(destination, [])
        if values is None:
            continue
        if not any(
            isinstance(value, str)
            and (
                credential_items_match(value.strip(), label)
                if destination == "certificationsTraining"
                else value.strip().casefold() == label.casefold()
            )
            for value in values
        ):
            values.append(label)
    if required_sections:
        section_meta = updated.setdefault("sectionMeta", [])
        if not isinstance(section_meta, list):
            section_meta = []
            updated["sectionMeta"] = section_meta
        elif not section_meta:
            section_meta = copy.deepcopy(DEFAULT_SECTION_META)
            updated["sectionMeta"] = section_meta
        base_language = language.split("-")[0].lower()
        section_settings = {
            "certificationsTraining": (
                "preset_certificates",
                "preset:certificates",
                "itemList",
                CERTIFICATE_SECTION_LABELS,
                "Certificates and licenses",
            ),
            "languages": (
                "preset_languages",
                "preset:languages",
                "stringList",
                LANGUAGE_SECTION_LABELS,
                "Languages",
            ),
        }
        for destination in required_sections:
            section_id, section_key, section_type, labels, default_label = (
                section_settings[destination]
            )
            section = next(
                (
                    item
                    for item in section_meta
                    if item.get("key") == section_key or item.get("id") == section_id
                ),
                None,
            )
            if section is None:
                section_meta.append(
                    {
                        "id": section_id,
                        "key": section_key,
                        "displayName": labels.get(base_language, default_label),
                        "sectionType": section_type,
                        "isDefault": False,
                        "isVisible": True,
                        "isDeleted": False,
                        "order": max(
                            (int(item.get("order", 0)) for item in section_meta),
                            default=0,
                        )
                        + 1,
                    }
                )
            else:
                section["isVisible"] = True
                section["isDeleted"] = False
    return updated


def valid_ronaldinho_answers(
    source: dict[str, Any], answers: list[dict[str, Any]]
) -> bool:
    """Validate submitted quick selections and ensure their CV context exists."""
    if len(answers) > 5:
        return False
    contexts = {context["id"] for context in ronaldinho_question_contexts(source)}
    answer_ids: set[str] = set()
    for answer in answers:
        answer_id = str(answer.get("id") or "")
        keyword = answer.get("keyword")
        actions = answer.get("activities")
        raw_context_ids = answer.get("context_ids")
        legacy_context_id = answer.get("context_id")
        if raw_context_ids is not None and legacy_context_id is not None:
            return False
        if raw_context_ids is None:
            context_ids = [legacy_context_id] if legacy_context_id else []
        elif isinstance(raw_context_ids, list):
            context_ids = raw_context_ids
        else:
            return False
        none_selected = answer.get("none")
        if (
            not re.fullmatch(r"q[1-5]", answer_id)
            or answer_id in answer_ids
            or not isinstance(keyword, str)
            or not keyword.strip()
            or not isinstance(actions, list)
            or not isinstance(none_selected, bool)
            or len(actions) > 4
            or any(
                not isinstance(action, str) or not action.strip() or len(action) > 180
                for action in actions
            )
        ):
            return False
        answer_ids.add(answer_id)
        if none_selected != (not actions):
            return False
        if any(not isinstance(context_id, str) for context_id in context_ids):
            return False
        if len(context_ids) != len(set(context_ids)):
            return False
        if (
            actions
            and contexts
            and (
                not context_ids
                or any(context_id not in contexts for context_id in context_ids)
            )
        ):
            return False
        if ((actions and not contexts) or not actions) and context_ids:
            return False
    return all(re.fullmatch(r"q[1-5]", answer_id) for answer_id in answer_ids)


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
    source: dict[str, Any],
    keywords: dict[str, Any],
    language: str = "en",
    confirmed_skills: list[dict[str, Any]] | None = None,
    job_description: str = "",
) -> list[dict[str, str]]:
    """Ask 3–10 questions about offer skills, prioritizing those missing from the CV."""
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
        *(keywords.get("key_responsibilities") or []),
    ]
    requirements.extend(keywords.get("keywords") or [])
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
    confirmed = {
        str(item.get("keyword") or "").strip().casefold()
        for item in confirmed_skills or []
        if item.get("level") in {"used", "basic"}
    }
    seen: set[str] = set()
    missing: list[str] = []
    already_present: list[str] = []
    for requirement in requirements:
        if not isinstance(requirement, str) or not requirement.strip():
            continue
        term = requirement.strip()
        if len(term.split()) > 12:
            continue
        key = term.casefold()
        if key in seen or key in logistics:
            continue
        seen.add(key)
        if key in confirmed or any(
            key == f"{known} ({'podstawy' if language.startswith('pl') else 'basic'})"
            for known in confirmed
        ):
            continue
        if any(ats_term_matches(term, text, source) for text in source_texts):
            already_present.append(term)
        else:
            missing.append(term)

    selected = missing[:10]
    if len(selected) < 3:
        selected.extend(already_present[: 3 - len(selected)])
    if not selected and job_description.strip():
        selected = [_fallback_offer_requirement(job_description, language)]
    questions: list[dict[str, str]] = []
    for term in selected[:10]:
        supported = term in already_present
        questions.append(
            {
                "id": f"q{len(questions) + 1}",
                "keyword": term,
                "question": (
                    (
                        f"W CV widnieje {term}. Podaj przykład sytuacji, w której użyłeś(-aś) tej umiejętności."
                        if supported
                        else f"Czy masz praktyczne doświadczenie z: {term}? Jeśli tak, opisz krótko sytuację."
                    )
                    if language.startswith("pl")
                    else (
                        f"Your resume lists {term}. Give an example of when you used this skill."
                        if supported
                        else f"Have you used {term} in practice? If so, briefly describe the situation."
                    )
                ),
            }
        )
    return questions


def _fallback_offer_requirement(job_description: str, language: str) -> str:
    """Choose one concrete offer phrase when keyword extraction found no skills."""
    lines = [
        line.strip(" \t-*•") for line in job_description.splitlines() if line.strip()
    ]
    preferred_labels = (
        "zakres obowiązków",
        "obowiązki",
        "odpowiedzialności",
        "responsibilities",
        "key responsibilities",
        "duties",
        "tasks",
        "wymagania",
        "requirements",
        "doświadczenie",
        "experience",
        "kwalifikacje",
        "qualifications",
    )
    sections: dict[str, list[str]] = {label: [] for label in preferred_labels}
    current: str | None = None
    for line in lines:
        match = _OFFER_SECTION.match(line)
        if match:
            heading = line.split(":", 1)[0].split("-", 1)[0].strip().casefold()
            current = next(
                (label for label in preferred_labels if label == heading), None
            )
            inline = match.group(1).strip()
            if current and inline:
                sections[current].append(inline)
            continue
        if current:
            sections[current].append(line)

    priority = (
        "zakres obowiązków",
        "obowiązki",
        "odpowiedzialności",
        "responsibilities",
        "key responsibilities",
        "duties",
        "tasks",
        "wymagania",
        "requirements",
        "doświadczenie",
        "experience",
        "kwalifikacje",
        "qualifications",
    )
    candidates = [
        phrase.strip(" \t-*•.")
        for label in priority
        for line in sections[label]
        for phrase in re.split(r"[,;|\n]+", line)
    ]
    candidates.extend(
        phrase.strip(" \t-*•.") for phrase in re.split(r"[,;|\n]+", job_description)
    )
    for candidate in candidates:
        if candidate and not _NON_SKILL_OFFER_TEXT.search(candidate):
            return candidate[:160]
    return (
        "wymagania z oferty"
        if language.startswith("pl")
        else "job requirements in the offer"
    )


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


async def prepare_heavy_plus_interview(
    source: dict[str, Any],
    job_description: str,
    target_language: str,
    company_metadata: dict[str, Any] | None = None,
    *,
    quick_actions: bool = False,
    research_company: bool = True,
    allow_activities: bool = True,
    requirement_categories: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Prepare a shared typed interview, optionally with company research."""
    config = get_llm_config()

    def validate_company_research(value: dict[str, Any]) -> dict[str, Any]:
        for key in (
            "company_profile",
            "company_culture_and_tone",
            "company_relevant_challenges",
        ):
            items = value.get(key)
            if not isinstance(items, list) or not all(
                isinstance(item, str) and item.strip() for item in items
            ):
                raise ValueError(f"Heavy+ research field {key} must be a string list")
        sources = value.get("company_sources")
        if not isinstance(sources, list) or any(
            not isinstance(source, dict)
            or not isinstance(source.get("title"), str)
            or not source["title"].strip()
            or not isinstance(source.get("url"), str)
            or not source["url"].startswith(("https://", "http://"))
            for source in sources
        ):
            raise ValueError("Heavy+ company_sources must contain titled URLs")
        return value

    def validate_interview(value: dict[str, Any]) -> dict[str, Any]:
        analysis = value.get("analysis")
        questions = value.get("questions")
        analysis_keys = {
            "hard_must_have",
            "hard_nice_to_have",
            "soft_skills",
            "responsibilities_and_business_goal",
            "ats_keywords",
            "company_profile",
            "company_culture_and_tone",
            "company_relevant_challenges",
            "resume_strengths",
            "generic_or_weak_copy",
            "irrelevant_or_outdated_content",
            "overlap_points",
            "gaps",
        }
        if not isinstance(analysis, dict) or not isinstance(questions, list):
            raise ValueError("Heavy+ interview must contain analysis and questions")
        if quick_actions:
            if not (0 if allow_activities else 1) <= len(questions) <= 5:
                raise ValueError("Quick interview has an invalid number of questions")
        elif not 1 <= len(questions) <= 8:
            raise ValueError("Heavy+ interview must contain 1 to 8 questions")
        for key in analysis_keys:
            items = analysis.get(key)
            if not isinstance(items, list) or not all(
                isinstance(item, str) and item.strip() for item in items
            ):
                raise ValueError(f"Heavy+ analysis field {key} must be a string list")
        sources = analysis.get("company_sources")
        if not isinstance(sources, list) or any(
            not isinstance(source, dict)
            or not isinstance(source.get("title"), str)
            or not source["title"].strip()
            or not isinstance(source.get("url"), str)
            or not source["url"].startswith(("https://", "http://"))
            for source in sources
        ):
            raise ValueError("Heavy+ company_sources must contain titled URLs")
        for question in questions:
            if not isinstance(question, dict) or not all(
                isinstance(question.get(key), str) and question[key].strip()
                for key in (
                    "keyword",
                    "question",
                    "answer_mode",
                    "fact_kind",
                    "evidence_scope",
                )
            ):
                raise ValueError("Interview question requires a keyword and question")
            mode = question["answer_mode"]
            fact_kind = question["fact_kind"]
            scope = question["evidence_scope"]
            if (
                mode not in INTERVIEW_ANSWER_MODES
                or fact_kind not in INTERVIEW_FACT_KINDS
            ):
                raise ValueError(
                    "Interview question has an unsupported answer or fact type"
                )
            if mode == "yes_no":
                if scope != "candidate" or fact_kind == "experience":
                    raise ValueError(
                        "Yes/no questions must confirm candidate-level facts"
                    )
                cv_label = question.get("cv_label")
                if fact_kind in INTERVIEW_FACT_DESTINATIONS and (
                    not isinstance(cv_label, str)
                    or not cv_label.strip()
                    or len(cv_label) > 100
                ):
                    raise ValueError(
                        "Mapped candidate facts require a concise CV label"
                    )
                if fact_kind not in INTERVIEW_FACT_DESTINATIONS and cv_label:
                    raise ValueError("Unmapped candidate facts cannot have a CV label")
            elif mode == "activities":
                if (
                    not allow_activities
                    or scope != "cv_entry"
                    or fact_kind != "experience"
                ):
                    raise ValueError("Activity questions must be tied to CV experience")
                activities = question.get("activities")
                if (
                    not isinstance(activities, list)
                    or not 2 <= len(activities) <= 4
                    or any(
                        not isinstance(activity, str)
                        or not activity.strip()
                        or len(activity) > 180
                        for activity in activities
                    )
                ):
                    raise ValueError(
                        "RONALDINHO questions require 2 to 4 short activities"
                    )
            elif (
                scope != "candidate"
                or fact_kind not in {"technical_skill", "soft_skill"}
                or not all(
                    isinstance(question.get(key), str) and question[key].strip()
                    for key in ("a", "b", "c")
                )
            ):
                raise ValueError(
                    "Options questions require candidate skill attestations"
                )
        return value

    if research_company:
        company_research = await complete_json(
            prompt=HEAVY_PLUS_COMPANY_RESEARCH_PROMPT.format(
                target_language=target_language,
                company_metadata=json.dumps(company_metadata or {}, ensure_ascii=False),
                job_description=job_description,
            ),
            system_prompt=(
                "Research the hiring company using web search. Do not receive or search "
                "candidate resume data. Return sourced JSON only."
            ),
            max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
            response_validator=validate_company_research,
            schema_type="keywords",
            operation_name="heavy_plus_company_research",
            web_search=True,
        )
        company_research = validate_company_research(company_research)
    else:
        company_research = {
            "company_profile": [],
            "company_culture_and_tone": [],
            "company_relevant_challenges": [],
            "company_sources": [],
        }

    try:
        raw = await complete_json(
            prompt=(
                RONALDINHO_INTERVIEW_PROMPT
                if quick_actions
                else HEAVY_PLUS_INTERVIEW_PROMPT
            ).format(
                target_language=target_language,
                activity_mode_rule=(
                    "Activities questions are allowed when they describe one concrete work or project requirement."
                    if allow_activities
                    else "Do not use activities questions for this mode. Use yes_no for candidate facts and options for skills. Never ask for a CV-entry link."
                ),
                company_metadata=json.dumps(company_metadata or {}, ensure_ascii=False),
                company_research=json.dumps(company_research, ensure_ascii=False),
                job_description=job_description,
                resume_data=json.dumps(source, ensure_ascii=False),
            ),
            system_prompt=(
                "You are a senior recruiter and ATS resume advisor. Prepare the analysis "
                "and interview only; never invent facts. Return JSON only."
            ),
            max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
            schema_type="keywords",
            operation_name="heavy_plus_interview",
        )
        return validate_interview(raw)
    except ValueError:
        # A model can ignore answer-mode instructions. Do not retry the same
        # malformed contract several times or turn a recoverable interview
        # into a failed offer import; use the structured requirement inventory.
        fallback = _typed_requirement_interview(
            requirement_categories or {},
            target_language,
            company_research,
            source,
            quick_actions=quick_actions,
            prefer_substantive=allow_activities,
        )
        return validate_interview(fallback)


def _typed_requirement_interview(
    categories: dict[str, list[str]],
    language: str,
    company_research: dict[str, Any],
    source: dict[str, Any],
    *,
    quick_actions: bool,
    prefer_substantive: bool = False,
) -> dict[str, Any]:
    """Build safe, atomic questions when generated questions break the contract."""
    is_polish = language.casefold().startswith("pl")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(term: str, kind: str, mode: str, question: str) -> None:
        keyword = term.strip()
        key = keyword.casefold()
        if (
            not keyword
            or key in seen
            or len(rows) >= (5 if quick_actions else 8)
            or any(
                ats_term_matches(keyword, text, source)
                for text in _source_texts(source)
            )
        ):
            return
        seen.add(key)
        row: dict[str, Any] = {
            "keyword": keyword,
            "question": question,
            "answer_mode": mode,
            "fact_kind": kind,
            "evidence_scope": "candidate",
        }
        if kind in INTERVIEW_FACT_DESTINATIONS:
            row["cv_label"] = keyword
        if mode == "options":
            row.update(
                {
                    "a": "Używałem/am tego samodzielnie."
                    if is_polish
                    else "I have used this independently.",
                    "b": "Znam podstawy lub używałem/am tego z pomocą."
                    if is_polish
                    else "I know the basics or have used this with support.",
                    "c": "Nie mam jeszcze praktycznego doświadczenia."
                    if is_polish
                    else "I have no practical experience with this yet.",
                }
            )
        rows.append(row)

    def add_logistics() -> None:
        for term in categories.get("logistics_and_conditions", []):
            if isinstance(term, str):
                add(
                    term,
                    "logistics",
                    "yes_no",
                    f"Czy {term.rstrip('.')}?"
                    if is_polish
                    else f"Are you able to meet this condition: {term.rstrip('.')}?",
                )

    if not prefer_substantive:
        add_logistics()

    hard_skills = categories.get("hard_skills_and_tools", [])
    for term in hard_skills:
        if not isinstance(term, str):
            continue
        if re.search(
            r"\b(prawo jazdy|licenc\w*|certyfikat\w*|uprawn\w*|license|licen[cs]e|certification|permit)\b",
            term,
            re.I,
        ):
            kind = "credential"
            question = (
                f"Czy posiadasz: {term}?" if is_polish else f"Do you hold: {term}?"
            )
            mode = "yes_no"
        elif _LANGUAGE_REQUIREMENT.search(term):
            kind = "language"
            question = (
                f"Czy znasz {term}?" if is_polish else f"Do you speak or use {term}?"
            )
            mode = "yes_no"
        else:
            kind = "technical_skill"
            question = (
                f"Jak oceniasz swoją znajomość: {term}?"
                if is_polish
                else f"How would you rate your familiarity with {term}?"
            )
            mode = "options"
        add(term, kind, mode, question)

    for term in categories.get("behavioral_traits", []):
        if isinstance(term, str):
            add(
                term,
                "soft_skill",
                "options",
                f"Jak oceniasz swoje doświadczenie w obszarze: {term}?"
                if is_polish
                else f"How would you rate your experience with {term}?",
            )

    for term in categories.get("responsibilities_and_processes", []):
        if isinstance(term, str):
            add(
                term,
                "other",
                "yes_no",
                f"Czy masz doświadczenie w: {term}?"
                if is_polish
                else f"Do you have experience with: {term}?",
            )

    if prefer_substantive:
        add_logistics()

    analysis: dict[str, Any] = {
        key: []
        for key in (
            "hard_must_have",
            "hard_nice_to_have",
            "soft_skills",
            "responsibilities_and_business_goal",
            "ats_keywords",
            "resume_strengths",
            "generic_or_weak_copy",
            "irrelevant_or_outdated_content",
            "overlap_points",
            "gaps",
        )
    }
    for key in (
        "company_profile",
        "company_culture_and_tone",
        "company_relevant_challenges",
        "company_sources",
    ):
        analysis[key] = company_research.get(key, [])
    if prefer_substantive:
        analysis["ats_keywords"] = [
            term
            for term in categories.get("hard_skills_and_tools", [])
            if isinstance(term, str) and term.strip()
        ][:80]
        analysis["soft_skills"] = [
            term
            for term in categories.get("behavioral_traits", [])
            if isinstance(term, str) and term.strip()
        ][:50]
        analysis["responsibilities_and_business_goal"] = [
            term
            for term in categories.get("responsibilities_and_processes", [])
            if isinstance(term, str) and term.strip()
        ][:50]
    return {"analysis": analysis, "questions": rows}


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
    }
    actions = [
        {"section": section, "entry_id": entry.get("id"), "fact": task}
        for section, section_entries in entries.items()
        for entry in section_entries
        for task in entry["verified_tasks"]
    ]
    return {
        "immutable_anchors": anchors,
        "verified_actions_and_facts": actions,
        "editorial_freedom": "Paraphrase and compress verified actions while preserving anchors and scope.",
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
    target_pages: int | None = None,
) -> dict[str, Any]:
    """Plan offer vocabulary with literal source quotations as bridge evidence."""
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
            target_pages=(
                str(target_pages) if target_pages is not None else "no page limit"
            ),
            user_answers=json.dumps(answers or [], ensure_ascii=False),
        ),
        system_prompt="Classify requirements and quote candidate evidence exactly. Return JSON only.",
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

    bridges: list[dict[str, Any]] = []

    def accept_bridges(rows: Any) -> None:
        """Keep only quoted source evidence and derive unambiguous provenance."""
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
            if not normalized or not any(normalized in text for text in evidence_texts):
                continue
            canonical_phrase = canonical_terms.get(
                phrase.strip().casefold(), phrase.strip()
            )
            if any(
                bridge["offer_phrase"].casefold() == canonical_phrase.casefold()
                for bridge in bridges
            ):
                continue
            section, entry_id = evidence_location(evidence)
            bridges.append(
                {
                    "offer_phrase": canonical_phrase,
                    "verified_cv_evidence": evidence,
                    "section": section,
                    "entry_id": entry_id,
                }
            )

    accept_bridges(raw.get("semantic_bridges"))
    verified_stems = _skill_word_stems(
        " ".join(_source_texts(source) + _source_texts(approved_answers))
    )
    hard_phrases = {phrase.casefold() for phrase in hard}

    def verified_skill_terms(values: Any) -> list[str]:
        if not isinstance(values, list):
            return []
        return list(
            dict.fromkeys(
                term.strip()
                for term in values
                if isinstance(term, str)
                and 1 <= len(term.strip().split()) <= 4
                and term.strip().casefold() not in hard_phrases
                and _skill_word_stems(term) & verified_stems
            )
        )

    technical_skill_terms = verified_skill_terms(
        raw.get("technical_skill_terms")
        if raw.get("technical_skill_terms") is not None
        else raw.get("professional_skill_terms")
    )
    soft_skill_terms = verified_skill_terms(raw.get("soft_skill_terms"))
    professional_skill_terms = list(
        dict.fromkeys([*technical_skill_terms, *soft_skill_terms])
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
    clean_role_title = role_title.strip() if isinstance(role_title, str) else ""
    valid_entries = {
        (section, str(entry.get("id")))
        for section, section_entries in _entry_sections(source)
        for entry in section_entries
    }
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
        "clean_role_title": clean_role_title,
        "ats_score_terms": list(canonical_terms.values()),
        "verifiable_requirements": hard,
        "conceptual_and_transferable": conceptual,
        "semantic_bridges": bridges,
        "entry_budgets": entry_budgets,
        "professional_skill_terms": professional_skill_terms,
        "technical_skill_terms": technical_skill_terms,
        "soft_skill_terms": soft_skill_terms,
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
        if answer_id == entry_id or names_this_entry:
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
    for key in ("additional", "customSections", "personalInfo"):
        if key in result and not isinstance(result[key], dict):
            issues.append(f"{key}: normalized invalid section")
            source_value = source.get(key)
            result[key] = copy.deepcopy(
                source_value if isinstance(source_value, dict) else {}
            )
        elif key not in result and isinstance(source.get(key), dict):
            if source[key]:
                issues.append(f"{key}: restored missing section")
            result[key] = copy.deepcopy(source[key])
    approved_answers = confirmed_answers(answers)
    approved_source = " ".join(_source_texts(source))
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
            raw_rows = entry.get("description")
            rows = raw_rows if isinstance(raw_rows, list) else []
            if not isinstance(raw_rows, list):
                issues.append(
                    f"{section}[{entry.get('id')}].description: normalized invalid rows"
                )
            styles = entry.get("descriptionStyles")
            has_aligned_styles = isinstance(styles, list) and len(styles) == len(rows)
            if "descriptionStyles" in entry and not has_aligned_styles:
                issues.append(
                    f"{section}[{entry.get('id')}].descriptionStyles: normalized style count"
                )
            kept_rows: list[str] = []
            kept_styles: list[str] = []
            for index, row in enumerate(rows):
                if not isinstance(row, str):
                    issues.append(
                        f"{section}[{entry.get('id')}].description[{index}]: invalid row"
                    )
                    continue
                if not row.strip():
                    continue
                novel_numbers = (
                    set(re.findall(r"\d+(?:[.,]\d+)?%?", row)) - source_numbers
                )
                if novel_numbers:
                    issues.append(
                        f"{section}[{entry.get('id')}].description[{index}]: novel number"
                    )
                    originals_rows = original.get("description") or []
                    rows[index] = (
                        originals_rows[index] if index < len(originals_rows) else ""
                    )
                    row = rows[index]
                else:
                    unsupported = [
                        term
                        for term in hard
                        if keyword_in_text(term, row)
                        and not skill_phrase_matches(term, approved_entry)
                        and (
                            term.casefold() in basic_labels
                            or not skill_phrase_matches(term, approved_source)
                        )
                    ]
                    if unsupported:
                        issues.append(
                            f"{section}[{entry.get('id')}].description[{index}]: {', '.join(unsupported)}"
                        )
                        cleaned = row
                        for term in unsupported:
                            cleaned = re.sub(
                                rf"(?<!\w){re.escape(term)}(?!\w)",
                                "",
                                cleaned,
                                flags=re.I,
                            )
                        cleaned = re.sub(r"\s+", " ", cleaned)
                        cleaned = re.sub(r"\s+([,.;:])", r"\1", cleaned).strip(" ,;:-")
                        originals_rows = original.get("description") or []
                        fallback = (
                            originals_rows[index] if index < len(originals_rows) else ""
                        )
                        source_words = set(re.findall(r"\w{4,}", fallback.casefold()))
                        cleaned_words = set(re.findall(r"\w{4,}", cleaned.casefold()))
                        supported_overlap = len(source_words & cleaned_words) / max(
                            len(cleaned_words), 1
                        )
                        row = (
                            cleaned
                            if cleaned and cleaned != row and supported_overlap >= 0.3
                            else fallback
                            if fallback not in rows
                            else ""
                        )
                if not row.strip():
                    continue
                kept_rows.append(row)
                if "descriptionStyles" in entry:
                    style = (
                        styles[index]
                        if has_aligned_styles
                        else styles[index]
                        if isinstance(styles, list) and index < len(styles)
                        else "bullet"
                    )
                    kept_styles.append(
                        style if style in {"bullet", "plain"} else "bullet"
                    )
            entry["description"] = kept_rows
            if "descriptionStyles" in entry:
                entry["descriptionStyles"] = kept_styles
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
    soft_skills: list[str] = []
    raw_soft_skills = additional.get("softSkills", [])
    if not isinstance(raw_soft_skills, list):
        issues.append("invalid soft skills list")
        raw_soft_skills = []
    for skill in raw_soft_skills:
        if not isinstance(skill, str) or not skill.strip() or len(skill.split()) > 4:
            issues.append(f"invalid soft skill: {skill}")
            continue
        skill = skill.strip()
        if not (
            keyword_in_text(skill, approved_global)
            or any(skill_phrase_matches(skill, term) for term in professional_concepts)
            or skill.casefold() in approved_skill_labels
            and _skill_word_stems(skill) <= source_stems
        ):
            issues.append(f"unsupported soft skill: {skill}")
            continue
        if skill.casefold() not in {item.casefold() for item in soft_skills}:
            soft_skills.append(skill)
    if len(soft_skills) > 20:
        issues.append(f"excess soft skill tags: {len(soft_skills) - 20}")
    additional["softSkills"] = soft_skills[:20]
    info = result.setdefault("personalInfo", {})
    original_info = source.get("personalInfo")
    original_title = (
        original_info.get("title", "") if isinstance(original_info, dict) else ""
    )
    previous_title = str(info.get("title") or "")
    if plan and offer_role:
        cleaned_offer = clean_headline(offer_role, offer_role, "")
        current = clean_headline(previous_title, str(original_title), "")
        role_prefix = current[: len(cleaned_offer)]
        trailing = current[len(cleaned_offer) :].strip()
        info["title"] = (
            cleaned_offer
            if current.casefold() == cleaned_offer.casefold()
            or (
                role_prefix.casefold() == cleaned_offer.casefold()
                and trailing.startswith("(")
            )
            else current
            if keyword_in_text(cleaned_offer, current)
            else cleaned_offer
        )
    else:
        info["title"] = clean_headline(previous_title, str(original_title), offer_role)
    if info["title"] != previous_title:
        issues.append("personalInfo.title: normalized headline")
    return result, issues


def scrub_heavy_description_dashes(
    resume: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Normalize dash punctuation without changing numeric ranges."""
    checked = copy.deepcopy(resume)
    issues: list[str] = []
    for section, entries in _entry_sections(checked):
        for entry in entries:
            rows = entry.get("description")
            if not isinstance(rows, list):
                continue
            for index, row in enumerate(rows):
                if not isinstance(row, str):
                    continue
                # The shared writing helper turns both dash glyphs into commas.
                # Protect number-to-number ranges first so e.g. 4—16 stays a range.
                range_safe = re.sub(r"(?<=\d)\s*[—–]\s*(?=\d)", "-", row)
                cleaned = re.sub(
                    r"(?<!\d)–|–(?!\d)", ", ", scrub_em_dashes(range_safe)
                ).replace("–", "-")
                if cleaned != row:
                    rows[index] = cleaned
                    issues.append(
                        f"{section}[{entry.get('id')}].description[{index}]: normalized dash punctuation"
                    )
    return checked, issues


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
                for skill in [
                    *(candidate.get("additional") or {}).get("technicalSkills", []),
                    *(candidate.get("additional") or {}).get("softSkills", []),
                ]
                if isinstance(skill, str)
            },
        )
        code_checked, dash_issues = scrub_heavy_description_dashes(code_checked)
        localized = localize_heavy_section_labels(
            code_checked, str(plan.get("target_language") or "pl")
        )
        if localized != code_checked:
            code_issues.append("sectionMeta: localized standard section labels")
        code_checked = localized
        issues = [*code_issues, *dash_issues]
        return (code_checked, issues) if issues else (candidate, [])
    if not isinstance(raw, dict) or not isinstance(raw.get("resume"), dict):
        raise ValueError("Heavy factual audit did not return a resume")
    checked = validate_heavy_resume(raw["resume"], candidate)
    checked = finalize_ai_resume(
        source,
        checked,
        allow_review_claims=True,
        allow_appended_rows=True,
        allow_restructured_rows=True,
        allow_skill_rewrite=True,
        allow_headline_rewrite=True,
        allow_cross_section_summary_facts=True,
        allow_translated_titles=True,
        target_language=str(plan.get("target_language") or "pl"),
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
            for skill in [
                *(raw["resume"].get("additional") or {}).get("technicalSkills", []),
                *(raw["resume"].get("additional") or {}).get("softSkills", []),
            ]
            if isinstance(skill, str)
        },
    )
    checked, dash_issues = scrub_heavy_description_dashes(checked)
    checked = localize_heavy_section_labels(
        checked, str(plan.get("target_language") or "pl")
    )
    return checked, [*violations, *code_issues, *dash_issues]
