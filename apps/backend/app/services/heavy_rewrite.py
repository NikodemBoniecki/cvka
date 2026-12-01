"""Full-document heavy rewriting with bounded, score-guided candidate selection."""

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
from app.services.improver import _sanitize_user_input, _validate_resume_result
from app.services.refiner import (
    _extract_all_text,
    calculate_keyword_match,
    job_keyword_terms,
)
from app.services.resume_preservation import finalize_ai_resume
from app.services.writing_quality import check_writing

logger = logging.getLogger(__name__)


def assess_heavy(data: dict[str, Any], keywords: dict[str, Any]) -> dict[str, Any]:
    """Evaluate the actual preserved candidate with the same ATS scorer as the UI."""
    missing = [
        term
        for term in job_keyword_terms(keywords)
        if not ats_term_matches(term, _extract_all_text(data), data)
    ]
    match = calculate_keyword_match(data, keywords)
    score = compute_ats_score(data, keywords, match, missing, [])
    return {
        "overall_score": score["overall_score"],
        "keyword_match": match,
        "missing_keywords": missing,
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
) -> dict[str, Any]:
    """Protect identity while allowing narrative structure to change."""
    result = finalize_ai_resume(
        source,
        candidate,
        allow_review_claims=True,
        allow_appended_rows=True,
        allow_restructured_rows=True,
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
    """Generate and revise up to three drafts; keep the best valid candidate."""
    best = copy.deepcopy(source)
    role = job_keywords.get("role")
    if isinstance(role, str) and role.strip():
        best.setdefault("personalInfo", {})["title"] = role.strip()
    best_assessment = assess_heavy(best, job_keywords)
    best_writing = heavy_writing_diagnostics(best, language)
    best_hard = best_writing["hard_writing_findings"]
    feedback: dict[str, Any] = {
        "instruction": "Write a complete new draft.",
        **best_assessment,
        **best_writing,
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
                "Keep the selected bullet count in each work/project entry; rewrite their contents freely."
                if fixed_row_sections
                else "You may change the number and order of bullets in each existing entry."
            ),
            feedback=json.dumps(feedback, ensure_ascii=False),
            job_description=_sanitize_user_input(job_description),
            job_keywords=json.dumps(job_keywords, ensure_ascii=False),
            source=json.dumps(source, ensure_ascii=False),
            draft=json.dumps(best, ensure_ascii=False),
        )
        try:
            async with asyncio.timeout(max(1, remaining_timeout() - 10)):
                raw = await complete_json(
                    prompt=prompt,
                    system_prompt="You write complete job-targeted resumes. Return only resume JSON.",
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
        # Match the headline used by the final UI scorer before comparing drafts.
        title = job_keywords.get("role")
        if isinstance(title, str) and title.strip():
            candidate.setdefault("personalInfo", {})["title"] = title.strip()
        assessment = assess_heavy(candidate, job_keywords)
        candidate_writing = heavy_writing_diagnostics(candidate, language)
        hard = candidate_writing["hard_writing_findings"]
        same_as_best = candidate == best
        accepted = hard <= best_hard and (assessment["overall_score"], -hard) > (
            best_assessment["overall_score"],
            -best_hard,
        )
        if same_as_best:
            decision_reason = "candidate_identical_to_best"
        elif hard > best_hard:
            decision_reason = "hard_writing_regression"
        elif accepted:
            decision_reason = "score_and_writing_quality"
        else:
            decision_reason = "no_objective_improvement"
        trace_heavy_decision(
            stage,
            attempt=attempt,
            decision=(
                "accepted" if accepted else "stopped" if same_as_best else "rejected"
            ),
            reason=decision_reason,
            previous=best_assessment,
            candidate=assessment,
            previous_hard_writing_findings=best_hard,
            hard_writing_findings=hard,
            hard_writing_details=candidate_writing["hard_writing_details"],
            same_as_best=same_as_best,
            repaired_paths=changed_paths(raw, candidate),
        )
        if accepted:
            best, best_assessment, best_hard, best_writing = (
                candidate,
                assessment,
                hard,
                candidate_writing,
            )
        feedback = {
            **best_assessment,
            "last_candidate": assessment,
            "last_candidate_accepted": accepted,
            "last_candidate_decision": decision_reason,
            **candidate_writing,
        }
        if attempt >= 2 and not best_assessment["missing_keywords"] and best_hard == 0:
            break
        if same_as_best:
            break
    if not successful_drafts:
        raise ValueError("No valid heavy rewrite draft was generated")
    trace_heavy_decision("heavy_selected", **best_assessment, **best_writing)
    return best
