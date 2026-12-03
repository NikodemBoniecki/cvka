"""Grounded Heavy rewriting with factual audit and diagnostics."""

import copy
import json
import logging
from functools import partial
from typing import Any

from app.config_cache import load_config
from app.heavy_timing import current_heavy_timing_context
from app.llm import (
    append_heavy_trace,
    complete_json,
    get_llm_config,
    get_model_name,
    get_safe_max_tokens,
)
from app.prompts.heavy import HEAVY_REWRITE_PROMPT
from app.prompts.templates import LANGUAGE_NAMES
from app.services.ats import compute_ats_score
from app.services.ats_matching import ats_term_matches
from app.services.heavy_grounding import (
    analyze_heavy_offer,
    audit_heavy,
    fact_base,
    validate_heavy_resume,
)
from app.services.improver import _sanitize_user_input
from app.services.refiner import (
    _extract_all_text,
    calculate_keyword_match,
    job_keyword_terms,
)
from app.services.resume_preservation import finalize_ai_resume
from app.services.writing_quality import check_writing

logger = logging.getLogger(__name__)


def _experience_project_bullets(data: dict[str, Any]) -> list[tuple[str, str]]:
    """Return rendered work and project bullets with stable feedback paths."""
    bullets: list[tuple[str, str]] = []
    sections: list[tuple[str, Any]] = [
        (section, data.get(section))
        for section in ("workExperience", "personalProjects")
    ]
    for key, custom in (data.get("customSections") or {}).items():
        if isinstance(custom, dict) and custom.get("sectionType") == "itemList":
            sections.append((f"customSections.{key}.items", custom.get("items")))
    for section, entries in sections:
        if not isinstance(entries, list):
            continue
        for entry_index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            rows = entry.get("description")
            styles = entry.get("descriptionStyles")
            if not isinstance(rows, list):
                continue
            for row_index, row in enumerate(rows):
                if (
                    isinstance(row, str)
                    and row.strip()
                    and not (
                        isinstance(styles, list)
                        and row_index < len(styles)
                        and styles[row_index] == "plain"
                    )
                ):
                    bullets.append(
                        (f"{section}[{entry_index}].description[{row_index}]", row)
                    )
    return bullets


def assess_heavy(data: dict[str, Any], keywords: dict[str, Any]) -> dict[str, Any]:
    """Evaluate global ATS match and keyword evidence in work and project bullets."""
    terms = job_keyword_terms(keywords)
    full_text = _extract_all_text(data)
    bullets = _experience_project_bullets(data)
    work_text = "\n".join(text for _, text in bullets)
    missing = [term for term in terms if not ats_term_matches(term, full_text, data)]
    missing_in_work = [
        term for term in terms if not ats_term_matches(term, work_text, {})
    ]
    match = calculate_keyword_match(data, keywords)
    score = compute_ats_score(data, keywords, match, missing, [])
    unmatched_bullet_paths = [
        path
        for path, text in bullets
        if not any(ats_term_matches(term, text, {}) for term in terms)
    ]
    matched_bullets = len(bullets) - len(unmatched_bullet_paths)
    required_skills = [
        skill
        for field in ("required_skills", "preferred_skills")
        for skill in keywords.get(field, []) or []
        if isinstance(skill, str) and skill.strip()
    ]
    return {
        "overall_score": score["overall_score"],
        "keyword_match": match,
        "skills_coverage": score["sub_scores"]["skills_coverage"],
        "missing_keywords": missing,
        "experience_keyword_coverage": (
            (len(terms) - len(missing_in_work)) / len(terms) * 100 if terms else 100.0
        ),
        "missing_in_experience_and_projects": missing_in_work,
        "matched_bullet_count": matched_bullets,
        "total_bullet_count": len(bullets),
        "experience_bullet_coverage": (
            matched_bullets / len(bullets) * 100 if bullets and terms else 0.0
        ),
        "unmatched_bullet_paths": unmatched_bullet_paths if terms else [],
        "missing_required_skills": [
            skill
            for skill in required_skills
            if not ats_term_matches(skill, full_text, data)
        ],
    }


def heavy_writing_diagnostics(data: dict[str, Any], language: str) -> dict[str, Any]:
    """Return compact hard-finding details suitable for a private trace."""
    hard_findings = [
        finding
        for finding in check_writing(data, language)
        if finding.severity == "hard"
    ]
    return {
        "hard_writing_findings": len(hard_findings),
        "hard_writing_details": [
            {"path": finding.path, "rule": finding.rule} for finding in hard_findings
        ],
    }


def heavy_bullet_revision_diagnostics(
    source: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    """Point revision prompts to repeated and overloaded bullets without vetoing them."""
    source_bullets = dict(_experience_project_bullets(source))
    candidate_bullets = _experience_project_bullets(candidate)
    return {
        "unchanged_bullet_paths": [
            path
            for path, bullet in candidate_bullets
            if source_bullets.get(path, "").strip().casefold()
            == bullet.strip().casefold()
        ],
        "overlong_bullet_paths": [
            path for path, bullet in candidate_bullets if len(bullet.split()) > 45
        ],
    }


def trace_heavy_decision(stage: str, **details: Any) -> None:
    """Record decisions without exposing document text in ordinary server logs."""
    logger.info(
        "Heavy decision stage=%s decision=%s",
        stage,
        details.get("decision", "evaluated"),
    )
    context = current_heavy_timing_context()
    if context:
        try:
            append_heavy_trace(
                context[0],
                {
                    "event": "heavy_decision",
                    "progress_id": context[0],
                    "stage": stage,
                    **details,
                },
            )
        except OSError:
            logger.warning("Could not append heavy pipeline decision", exc_info=True)


def preserve_heavy(
    source: dict[str, Any],
    candidate: dict[str, Any],
    fixed_row_sections: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Preserve non-target sections while allowing Heavy fields to be re-authored."""
    result = finalize_ai_resume(
        source,
        candidate,
        allow_review_claims=True,
        allow_appended_rows=True,
        allow_restructured_rows=True,
        allow_novel_claims=False,
        allow_skill_rewrite=True,
        allow_headline_rewrite=True,
        fixed_row_sections=fixed_row_sections,
    )
    # Formal qualifications are not inferred by a narrative rewrite.
    for key in ("languages", "certificationsTraining", "awards"):
        if key in source.get("additional", {}):
            result.setdefault("additional", {})[key] = copy.deepcopy(
                source["additional"][key]
            )
    return result


def include_supported_ats_skills(
    candidate: dict[str, Any], plan: dict[str, Any]
) -> dict[str, Any]:
    """Offer only vetted professional skill terms to the independent critic."""
    result = copy.deepcopy(candidate)
    additional = result.setdefault("additional", {})
    skills = additional.setdefault("technicalSkills", [])
    professional_terms = plan.get("professional_skill_terms")
    if professional_terms is None:
        professional_terms = [
            bridge.get("offer_phrase")
            for bridge in plan.get("semantic_bridges", [])
            if isinstance(bridge, dict)
            and bridge.get("offer_phrase")
            in plan.get("conceptual_and_transferable", [])
        ]
    prioritized = [
        phrase
        for phrase in professional_terms
        if isinstance(phrase, str) and 1 <= len(phrase.split()) <= 4
    ]
    known: set[str] = set()
    ordered: list[str] = []
    for skill in [*prioritized, *skills]:
        if isinstance(skill, str) and skill.casefold() not in known:
            ordered.append(skill)
            known.add(skill.casefold())
    additional["technicalSkills"] = ordered[:20]
    return result


async def _expand_underedited_heavy_entries(
    *,
    source: dict[str, Any],
    candidate: dict[str, Any],
    facts: dict[str, Any],
    plan: dict[str, Any],
    job_description: str,
    strength: str,
    config: Any,
    force: bool = False,
) -> dict[str, Any]:
    """Use one targeted pass when relevant experience or projects barely changed."""
    diag = heavy_bullet_revision_diagnostics(source, candidate)
    source_bullets = _experience_project_bullets(source)
    candidate_bullets = _experience_project_bullets(candidate)
    if not source_bullets:
        return candidate
    unchanged_ratio = len(diag["unchanged_bullet_paths"]) / max(
        len(candidate_bullets), 1
    )
    work_text = "\n".join(text for _, text in candidate_bullets)
    missing_supported_terms = [
        bridge["offer_phrase"]
        for bridge in plan.get("semantic_bridges", [])
        if isinstance(bridge, dict)
        and isinstance(bridge.get("offer_phrase"), str)
        and not ats_term_matches(bridge["offer_phrase"], work_text, {})
    ]
    needs_expansion = (
        force
        or unchanged_ratio > 0.25
        or (strength == "strong" and len(candidate_bullets) <= len(source_bullets))
        or bool(missing_supported_terms)
    )
    if not needs_expansion:
        return candidate

    trace_heavy_decision(
        "heavy_targeted_expansion",
        unchanged_bullet_paths=diag["unchanged_bullet_paths"],
        overlong_bullet_paths=diag["overlong_bullet_paths"],
        missing_supported_terms=missing_supported_terms,
        strength=strength,
    )
    expansion_prompt = (
        f"TARGET_LANGUAGE: {plan['target_language']}\n"
        f"STRENGTH: {strength}\n"
        "You left too many workExperience and personalProjects bullets unchanged or brief.\n"
        f"UNCHANGED_PATHS: {json.dumps(diag['unchanged_bullet_paths'], ensure_ascii=False)}\n"
        f"MISSING_SUPPORTED_TERMS: {json.dumps(missing_supported_terms, ensure_ascii=False)}\n"
        "Rewrite and decompose relevant entries so the strongest entries have 4-6 "
        "distinct, ATS-aligned bullets when verified facts support that many. "
        "Preserve all source identities, dates and sections. Use only facts from "
        "FACT_BASE, and never imply a tool was used in a specific role solely "
        "because it appears elsewhere in the CV. Return the full CV JSON.\n\n"
        "Place each supported missing term, exact or grammatically inflected, in at least one "
        "relevant experience or project bullet backed by its quoted evidence. Do not place "
        "it only in summary or skills. Never use em or en dashes inside bullet prose.\n\n"
        f"FACT_BASE:\n{json.dumps(facts, ensure_ascii=False)}\n\n"
        f"ATS_PLAN:\n{json.dumps(plan, ensure_ascii=False)}\n\n"
        f"JOB_OFFER:\n{job_description}\n\n"
        f"CURRENT_DRAFT:\n{json.dumps(candidate, ensure_ascii=False)}"
    )
    refined = await complete_json(
        prompt=expansion_prompt,
        system_prompt=(
            "Deeply rewrite relevant experience and project bullets using only "
            "confirmed facts. Return resume JSON."
        ),
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        response_validator=partial(validate_heavy_resume, fallback=candidate),
        operation_name="heavy_targeted_expansion",
    )
    return validate_heavy_resume(refined, candidate)


async def rewrite_heavy(
    source: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str,
    *,
    answers: list[dict[str, str]] | None = None,
    strength: str = "safe",
    fixed_row_sections: tuple[str, ...] = (),
    progress: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Write once from source evidence, then independently audit before release."""
    plan = await analyze_heavy_offer(
        source,
        job_description,
        language,
        answers,
        scored_terms=job_keyword_terms(job_keywords),
    )
    approved_ids = set(plan.get("confirmed_answer_ids", []))
    approved_answers = [
        {**answer, "_plan_verified": "true"}
        for answer in answers or []
        if answer.get("id") in approved_ids
    ]
    facts = fact_base(source, approved_answers)
    if plan["clean_role_title"]:
        job_keywords["clean_role_title"] = plan["clean_role_title"]
    job_keywords["semantic_bridges"] = plan.get("semantic_bridges", [])
    if progress is not None:
        progress["stage"] = "heavy_generate"
    config = get_llm_config()
    output_language = (
        language if "content_language" in load_config() else plan["target_language"]
    )
    plan["target_language"] = LANGUAGE_NAMES.get(output_language, output_language)
    prompt = HEAVY_REWRITE_PROMPT.format(
        target_language=plan["target_language"],
        fact_base=json.dumps(facts, ensure_ascii=False),
        ats_plan=json.dumps(plan, ensure_ascii=False),
        strength=strength,
        job_description=_sanitize_user_input(job_description),
        source=json.dumps(source, ensure_ascii=False),
    )
    raw = await complete_json(
        prompt=prompt,
        system_prompt="Write a job-relevant resume using only confirmed candidate facts. Return resume JSON.",
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        response_validator=partial(validate_heavy_resume, fallback=source),
        operation_name="heavy_grounded_rewrite",
    )
    candidate = validate_heavy_resume(raw, source)
    candidate = await _expand_underedited_heavy_entries(
        source=source,
        candidate=candidate,
        facts=facts,
        plan=plan,
        job_description=_sanitize_user_input(job_description),
        strength=strength,
        config=config,
    )
    candidate = include_supported_ats_skills(candidate, plan)
    if progress is not None:
        progress["stage"] = "heavy_fact_check"
    checked, violations = await audit_heavy(
        source,
        candidate,
        approved_answers,
        plan,
        fixed_row_sections=fixed_row_sections,
    )
    before_audit = heavy_bullet_revision_diagnostics(source, candidate)
    after_audit = heavy_bullet_revision_diagnostics(source, checked)
    before_coverage = assess_heavy(candidate, job_keywords)
    after_coverage = assess_heavy(checked, job_keywords)
    audit_regressed = len(after_audit["unchanged_bullet_paths"]) > len(
        before_audit["unchanged_bullet_paths"]
    ) or len(after_coverage["missing_in_experience_and_projects"]) > len(
        before_coverage["missing_in_experience_and_projects"]
    )
    if audit_regressed:
        repaired = await _expand_underedited_heavy_entries(
            source=source,
            candidate=checked,
            facts=facts,
            plan=plan,
            job_description=_sanitize_user_input(job_description),
            strength=strength,
            config=config,
            force=True,
        )
        repaired = include_supported_ats_skills(repaired, plan)
        if progress is not None:
            progress["stage"] = "heavy_fact_check"
        checked, repair_violations = await audit_heavy(
            source,
            repaired,
            approved_answers,
            plan,
            fixed_row_sections=fixed_row_sections,
        )
        violations.extend(repair_violations)
    if warnings is not None and violations:
        warnings.append(f"Fact check corrected {len(violations)} unsupported claim(s).")
    trace_heavy_decision(
        "heavy_selected",
        corrections=len(violations),
        violations=violations,
        **assess_heavy(checked, job_keywords),
    )
    return checked
