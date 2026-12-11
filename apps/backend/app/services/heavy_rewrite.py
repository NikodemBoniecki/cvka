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
from app.services.ats_matching import (
    ats_term_matches,
    ats_term_matches_with_bridges,
    skill_phrase_matches,
)
from app.services.heavy_grounding import (
    analyze_heavy_offer,
    audit_heavy,
    confirmed_answers,
    fact_base,
    scrub_heavy_description_dashes,
    validate_heavy_resume,
)
from app.services.improver import _sanitize_user_input
from app.services.refiner import (
    _extract_all_text,
    calculate_keyword_match,
    job_keyword_terms,
)
from app.services.resume_preservation import (
    finalize_ai_resume,
    localize_heavy_section_labels,
)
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
    missing = [
        term
        for term in terms
        if not ats_term_matches_with_bridges(term, full_text, data, keywords)
    ]
    missing_in_work = [
        term
        for term in terms
        if not ats_term_matches_with_bridges(term, work_text, {}, keywords)
    ]
    match = calculate_keyword_match(data, keywords)
    score = compute_ats_score(data, keywords, match, missing, [])
    unmatched_bullet_paths = [
        path
        for path, text in bullets
        if not any(
            ats_term_matches_with_bridges(term, text, {}, keywords) for term in terms
        )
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
    *,
    allow_novel_claims: bool = False,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    target_language: str = "pl",
) -> dict[str, Any]:
    """Preserve non-target sections while allowing Heavy fields to be re-authored."""
    result = finalize_ai_resume(
        source,
        candidate,
        allow_review_claims=True,
        allow_appended_rows=True,
        allow_removed_rows=allow_removed_rows,
        allow_removed_entries=allow_removed_entries,
        allow_condensed_changes=allow_condensed_changes,
        allow_restructured_rows=True,
        allow_novel_claims=allow_novel_claims,
        allow_skill_rewrite=True,
        allow_headline_rewrite=True,
        allow_cross_section_summary_facts=True,
        allow_translated_titles=True,
        target_language=target_language,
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
    """Offer separately vetted technical and interpersonal skills to the critic."""
    result = copy.deepcopy(candidate)
    additional = result.setdefault("additional", {})
    skills = additional.setdefault("technicalSkills", [])
    soft_skills = additional.get("softSkills")
    if not isinstance(soft_skills, list):
        soft_skills = []
        additional["softSkills"] = soft_skills
    soft_terms = plan.get("soft_skill_terms")
    if not isinstance(soft_terms, list):
        soft_terms = []
    prioritized_soft = [
        phrase
        for phrase in soft_terms
        if isinstance(phrase, str) and 1 <= len(phrase.split()) <= 4
    ]

    def is_soft_skill(skill: str) -> bool:
        return any(
            skill_phrase_matches(skill, phrase) or skill_phrase_matches(phrase, skill)
            for phrase in prioritized_soft
        )

    technical_terms = plan.get("technical_skill_terms")
    if technical_terms is None:
        technical_terms = plan.get("professional_skill_terms")
    if technical_terms is None:
        technical_terms = [
            bridge.get("offer_phrase")
            for bridge in plan.get("semantic_bridges", [])
            if isinstance(bridge, dict)
            and bridge.get("offer_phrase")
            in plan.get("conceptual_and_transferable", [])
        ]
    prioritized = [
        phrase
        for phrase in technical_terms
        if isinstance(phrase, str)
        and 1 <= len(phrase.split()) <= 4
        and not is_soft_skill(phrase)
    ]
    known: set[str] = set()
    ordered: list[str] = []
    moved_soft_skills: list[str] = []
    for skill in [*prioritized, *skills]:
        if not isinstance(skill, str) or not skill.strip():
            continue
        if is_soft_skill(skill.strip()):
            moved_soft_skills.append(skill.strip())
            continue
        normalized = skill.strip().casefold()
        if normalized in known:
            continue
        ordered.append(skill.strip())
        known.add(normalized)
    # Keep specific database products while removing an umbrella tag that
    # otherwise spends one of the limited slots on the same competency.
    if "sql" in known and any(
        item in known for item in ("postgresql", "sqlite", "mysql")
    ):
        ordered = [skill for skill in ordered if skill.casefold() != "sql"]
    if "erp/pos" in known:
        ordered = [skill for skill in ordered if skill.casefold() != "pos"]
    if "git" in known and "github" in known:
        position = next(
            i for i, skill in enumerate(ordered) if skill.casefold() == "git"
        )
        ordered = [
            skill for skill in ordered if skill.casefold() not in {"git", "github"}
        ]
        ordered.insert(position, "Git/GitHub")
    additional["technicalSkills"] = ordered[:20]

    known_soft: set[str] = set()
    ordered_soft: list[str] = []
    for skill in [*prioritized_soft, *soft_skills, *moved_soft_skills]:
        if not isinstance(skill, str) or not skill.strip():
            continue
        normalized = skill.strip().casefold()
        if normalized in known_soft:
            continue
        ordered_soft.append(skill.strip())
        known_soft.add(normalized)
    additional["softSkills"] = ordered_soft[:20]
    return result


async def rewrite_heavy(
    source: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str,
    *,
    answers: list[dict[str, str]] | None = None,
    strength: str = "safe",  # Legacy API/queue value; writing now uses one mode.
    target_pages: int | None = None,
    fixed_row_sections: tuple[str, ...] = (),
    heavy_plus_analysis: dict[str, Any] | None = None,
    progress: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Write from source evidence; Heavy+ keeps the writer's grounded draft."""
    if progress is not None:
        progress["stage"] = "heavy_plan"
    plan = await analyze_heavy_offer(
        source,
        job_description,
        language,
        answers,
        scored_terms=job_keyword_terms(job_keywords),
        target_pages=target_pages,
    )
    if heavy_plus_analysis is not None:
        # A/B selections are explicit candidate attestations in Heavy+; do not
        # ask a second model to approve or discard those selected statements.
        approved_answers = confirmed_answers(
            [
                {**answer, "_plan_verified": "true"}
                for answer in answers or []
                if answer.get("level") in {"used", "basic"}
            ]
        )
    else:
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
        heavy_plus_analysis=json.dumps(heavy_plus_analysis or {}, ensure_ascii=False),
        job_description=_sanitize_user_input(job_description),
    )
    raw = await complete_json(
        prompt=prompt,
        system_prompt="Write a job-relevant resume using only confirmed candidate facts. Return resume JSON.",
        max_tokens=get_safe_max_tokens(get_model_name(config), config=config),
        response_validator=partial(validate_heavy_resume, fallback=source),
        operation_name="heavy_grounded_rewrite",
    )
    candidate = validate_heavy_resume(raw, source)
    candidate = include_supported_ats_skills(candidate, plan)
    if progress is not None and heavy_plus_analysis is None:
        progress["stage"] = "heavy_fact_check"
    if heavy_plus_analysis is None:
        checked, violations = await audit_heavy(
            source,
            candidate,
            approved_answers,
            plan,
            fixed_row_sections=fixed_row_sections,
        )
        fact_audit = "completed"
    else:
        # Heavy+'s writer already receives the complete CV, approved answers and
        # offer plan. Avoid the second model and entry-local number rejections,
        # which can undo supported cross-section rewrites.
        checked, _formatting_issues = scrub_heavy_description_dashes(candidate)
        checked = localize_heavy_section_labels(checked, plan["target_language"])
        violations = []
        fact_audit = "skipped_for_heavy_plus"
    if warnings is not None and violations:
        warnings.append(f"Fact check applied {len(violations)} correction(s).")
    trace_heavy_decision(
        "heavy_selected",
        corrections=len(violations),
        violations=violations,
        fact_audit=fact_audit,
        **assess_heavy(checked, job_keywords),
    )
    return checked
