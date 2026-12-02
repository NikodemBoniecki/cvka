"""Full-document heavy rewriting with diagnostics that never veto valid drafts."""

import asyncio
import copy
import json
import logging
from typing import Any

from app.ai_budget import AIOperationDeadlineExceeded, remaining_timeout
from app.ai_limits import PromptSizeError
from app.heavy_timing import current_heavy_timing_context
from app.llm import (
    append_heavy_trace,
    complete_json,
    get_llm_config,
    get_model_name,
    get_safe_max_tokens,
)
from app.prompts import get_language_name
from app.prompts.heavy import HEAVY_REWRITE_PROMPT
from app.services.ats import compute_ats_score
from app.services.ats_matching import ats_term_matches
from app.services.bullet_scoring import score_bullets
from app.services.bullet_selector import bullet_path
from app.services.improver import _sanitize_user_input, _validate_resume_result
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
    for section in ("workExperience", "personalProjects"):
        entries = data.get(section)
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


def _experience_projects_changed(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Return whether any work or project description changed."""

    def descriptions(data: dict[str, Any], section: str) -> list[Any]:
        entries = data.get(section)
        if not isinstance(entries, list):
            return []
        return [
            entry.get("description") for entry in entries if isinstance(entry, dict)
        ]

    return any(
        descriptions(before, section) != descriptions(after, section)
        for section in ("workExperience", "personalProjects")
    )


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


def heavy_identity_template(source: dict[str, Any]) -> dict[str, Any]:
    """Keep the source schema and identity while removing narrative anchors."""
    template = copy.deepcopy(source)
    template["summary"] = ""
    for section in ("workExperience", "personalProjects"):
        for entry in template.get(section, []):
            if isinstance(entry, dict):
                entry["description"] = []
                if "descriptionStyles" in entry:
                    entry["descriptionStyles"] = []
    additional = template.get("additional")
    if isinstance(additional, dict):
        additional["technicalSkills"] = []
    return template


async def heavy_relevance_diagnostics(
    data: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    assessment: dict[str, Any],
) -> dict[str, Any]:
    """Score whether rendered bullets show concrete job evidence, not just terms."""
    bullets = _experience_project_bullets(data)
    if not bullets:
        return {
            "relevant_bullet_count": 0,
            "semantic_bullet_score": 0.0,
            "low_relevance_bullet_paths": [],
            "relevance_source": "none",
        }
    try:
        relevance_budget = remaining_timeout() - 30
        if relevance_budget < 5:
            raise TimeoutError("reserve finalization time")
        async with asyncio.timeout(min(20, relevance_budget)):
            scores, source = await score_bullets(data, job_description, job_keywords)
    except (AIOperationDeadlineExceeded, PromptSizeError, TimeoutError):
        scores, source = {}, "keyword_fallback"
    if source == "keyword_fallback":
        return {
            "relevant_bullet_count": assessment["matched_bullet_count"],
            "semantic_bullet_score": assessment["experience_bullet_coverage"],
            "low_relevance_bullet_paths": assessment["unmatched_bullet_paths"],
            "relevance_source": source,
        }
    by_path = {bullet_path(*key): score for key, score in scores.items()}
    relevant = [path for path, _ in bullets if by_path.get(path, 0) >= 50]
    low = [path for path, _ in bullets if by_path.get(path, 0) < 50]
    return {
        "relevant_bullet_count": len(relevant),
        "semantic_bullet_score": round(
            sum(by_path.get(path, 0) for path, _ in bullets) / len(bullets), 1
        ),
        "low_relevance_bullet_paths": low,
        "relevance_source": source,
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
        allow_novel_claims=True,
        allow_skill_rewrite=True,
        fixed_row_sections=fixed_row_sections,
    )
    # Formal qualifications are not inferred by a narrative rewrite.
    for key in ("languages", "certificationsTraining", "awards"):
        if key in source.get("additional", {}):
            result.setdefault("additional", {})[key] = copy.deepcopy(
                source["additional"][key]
            )
    return result


def changed_paths(before: Any, after: Any, path: str = "") -> list[str]:
    """Return audit paths for repairs, without logging personal values."""
    if isinstance(before, dict) and isinstance(after, dict):
        return [
            p
            for key in sorted(before.keys() | after.keys())
            for p in changed_paths(
                before.get(key), after.get(key), f"{path}.{key}".lstrip(".")
            )
        ]
    if before != after:
        return [path]
    return []


async def rewrite_heavy(
    source: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str,
    *,
    fixed_row_sections: tuple[str, ...] = (),
    progress: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Generate and revise up to three drafts; return the latest valid candidate."""
    best = copy.deepcopy(source)
    role = job_keywords.get("role")
    if isinstance(role, str) and role.strip():
        best.setdefault("personalInfo", {})["title"] = role.strip()
    best_assessment = assess_heavy(best, job_keywords)
    best_writing = heavy_writing_diagnostics(best, language)
    best_hard = best_writing["hard_writing_findings"]
    feedback: dict[str, Any] = {
        "instruction": "Write a complete new draft with substantially new work and project narratives.",
        **best_assessment,
        **best_writing,
        **heavy_bullet_revision_diagnostics(source, best),
    }
    config = get_llm_config()
    trace_heavy_decision("heavy_baseline", **best_assessment, **best_writing)
    successful_drafts = 0
    for attempt in range(1, 4):
        if attempt > 1 and remaining_timeout() < 30:
            trace_heavy_decision(
                "heavy_budget", decision="stopped", reason="reserve_finalization_time"
            )
            break
        stage = "heavy_generate" if attempt == 1 else "heavy_optimize"
        if progress is not None:
            progress["stage"] = stage
        prompt = HEAVY_REWRITE_PROMPT.format(
            language=get_language_name(language),
            row_rule=(
                "the selected bullet count in each work/project entry; replace their contents completely."
                if fixed_row_sections
                else "the strongest presentation for each entry."
            ),
            feedback=json.dumps(feedback, ensure_ascii=False),
            job_description=_sanitize_user_input(job_description),
            job_keywords=json.dumps(job_keywords, ensure_ascii=False),
            source=json.dumps(heavy_identity_template(source), ensure_ascii=False),
            draft=(
                "None (first draft: author all work and project bullets from scratch)."
                if attempt == 1
                else json.dumps(best, ensure_ascii=False)
            ),
        )
        try:
            async with asyncio.timeout(max(1, remaining_timeout() - 10)):
                raw = await complete_json(
                    prompt=prompt,
                    system_prompt=(
                        "You reauthor complete resumes for a target job. Keep only the "
                        "candidate's identity facts fixed; rewrite all work and project "
                        "narratives around the job requirements. Return only resume JSON."
                    ),
                    max_tokens=get_safe_max_tokens(
                        get_model_name(config), config=config
                    ),
                    response_validator=_validate_resume_result,
                    operation_name="heavy_full_rewrite",
                )
            candidate = preserve_heavy(
                source, _validate_resume_result(raw), fixed_row_sections
            )
        except PromptSizeError:
            raise
        except (AIOperationDeadlineExceeded, TimeoutError):
            if successful_drafts:
                trace_heavy_decision(
                    stage, decision="stopped", reason="revision_timeout"
                )
                break
            raise
        except Exception as exc:
            logger.warning("Heavy draft %d failed (%s)", attempt, type(exc).__name__)
            trace_heavy_decision(
                stage, attempt=attempt, decision="rejected", reason=type(exc).__name__
            )
            if warnings is not None:
                warnings.append(
                    "Heavy rewrite draft failed; retained the best valid version."
                )
            continue
        successful_drafts += 1
        # Match the headline used by the final UI scorer before recording diagnostics.
        title = job_keywords.get("role")
        if isinstance(title, str) and title.strip():
            candidate.setdefault("personalInfo", {})["title"] = title.strip()
        assessment = assess_heavy(candidate, job_keywords)
        candidate_writing = heavy_writing_diagnostics(candidate, language)
        hard = candidate_writing["hard_writing_findings"]
        trace_heavy_decision(
            stage,
            attempt=attempt,
            decision="accepted",
            reason="latest_valid_draft",
            previous=best_assessment,
            candidate=assessment,
            previous_hard_writing_findings=best_hard,
            hard_writing_findings=hard,
            hard_writing_details=candidate_writing["hard_writing_details"],
            same_as_best=candidate == best,
            repaired_paths=changed_paths(raw, candidate),
        )
        best, best_assessment, best_hard, best_writing = (
            candidate,
            assessment,
            hard,
            candidate_writing,
        )
        feedback = {
            **best_assessment,
            **candidate_writing,
            **heavy_bullet_revision_diagnostics(source, best),
            "instruction": (
                "Keep strong job evidence already present. Revise bullets that miss job "
                "requirements, exactly repeat the source, or become overloaded. "
                "Distribute missing requirements across coherent work and project tasks."
            ),
        }
    if not successful_drafts:
        raise ValueError("No valid heavy rewrite draft was generated")
    trace_heavy_decision("heavy_selected", **best_assessment, **best_writing)
    return best
