"""Resume management endpoints."""

import asyncio
import copy
import hashlib
import json
import logging
import re
import unicodedata
from collections.abc import Awaitable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import ValidationError

from app.ai_budget import (
    AIOperationDeadlineExceeded,
    AIOperationRoute,
    remaining_timeout,
)
from app.ai_limits import MAX_JOB_CHARACTERS, PromptSizeError, require_source_size
from app.config import settings
from app.config_cache import get_content_language
from app.config_cache import load_config as _load_config
from app.database import (
    DatabaseBusyError,
    MasterResumeLimitError,
    ProcessingFinishOutcome,
    ResumeNotFoundError,
    db,
)
from app.pdf import PRINT_ERROR_SELECTOR, PDFRenderError, render_resume_pdf
from app.preview import (
    PreviewBusyError,
    PreviewClaim,
    PreviewConflictError,
    PreviewValidationError,
    job_fingerprint,
    resume_fingerprint,
)
from app.prompts import ACTIVE_IMPROVE_PROMPT_IDS, DEFAULT_IMPROVE_PROMPT_ID
from app.routers.auth import SESSION_COOKIE_NAME
from app.schemas import (
    ATSScore,
    ATSScoreRecord,
    ATSSubScores,
    BackgroundTheme,
    DuplicateResumeResponse,
    GenerateContentResponse,
    GenerateInterviewPrepResponse,
    ImproveResumeConfirmRequest,
    ImproveResumeData,
    ImproveResumeRequest,
    ImproveResumeResponse,
    InterviewPrepData,
    PageFitSettings,
    RawResume,
    RefinementStats,
    ResumeData,
    ResumeDiffSummary,
    ResumeFetchData,
    ResumeFetchResponse,
    ResumeFieldDiff,
    ResumeListResponse,
    ResumeSummary,
    ResumeUploadResponse,
    SetDefaultMasterResponse,
    TemplateSettings,
    UpdateCoverLetterRequest,
    UpdateOutreachMessageRequest,
    UpdateTitleRequest,
    normalize_resume_data,
)
from app.schemas.models import HeavyPrepareTextRequest, ResumeTemplate
from app.schemas.refinement import RefinementConfig
from app.schemas.writing import ApplyKeywordsRequest
from app.schemas.writing_report import WritingReport
from app.services.ats import compute_ats_score
from app.services.ats_matching import ats_term_matches, skill_phrase_matches
from app.services.billing import (
    BillingLimitError,
    require_request_ai_access,
    reserve_match,
    settle_match,
)
from app.services.cover_letter import (
    generate_cover_letter,
    generate_outreach_message,
    generate_resume_title,
)
from app.services.heavy_grounding import (
    apply_confirmed_candidate_facts,
    get_original_resume_data,
    is_heavy_prompt,
    missing_heavy_questions,
    prepare_heavy_plus_interview,
    requires_interview,
    ronaldinho_question_contexts,
    source_fingerprint,
    source_with_confirmed_skills,
    uses_direct_writer,
    valid_interview_answers,
    valid_ronaldinho_answers,
)
from app.services.heavy_plus_rewrite import (
    rewrite_heavy_plus,
    rewrite_ronaldinho,
)
from app.services.heavy_rewrite import (
    assess_heavy,
    heavy_writing_diagnostics,
    preserve_heavy,
    rewrite_heavy,
    trace_heavy_decision,
)
from app.services.improver import (
    MONTH_PATTERN,
    apply_diffs,
    complete_heavy_skill_evidence,
    extract_job_keywords,
    generate_improvements,
    generate_resume_diffs,
    generate_skill_target_plan,
    improve_resume,
    is_fixed_row_append,
    verify_diff_result,
    verify_skill_target_plan,
)
from app.services.interview_prep import generate_interview_prep
from app.services.keyword_forcing import force_keywords, keyword_placements
from app.services.match_preparation import (
    MatchPreparationInProgressError,
    begin_match_preparation,
    cancel_match_preparation,
    fail_match_preparation,
    finish_match_preparation,
    transfer_match_preparation,
)
from app.services.model_usage import finish_model_usage
from app.services.page_fit import render_drafts, resume_print_url
from app.services.parser import (
    MAX_EXTRACTED_TEXT_BYTES,
    MAX_PDF_PREFLIGHT_PAGES,
    MAX_UNPACKED_DOCUMENT_BYTES,
    DocumentPageLimitError,
    DocumentPasswordError,
    DocumentResourceLimitError,
    has_meaningful_resume_content,
    parse_document,
    parse_resume_to_json,
    restore_dates_from_markdown,
)
from app.services.pdf_metadata import prepare_pdf_resume
from app.services.progress import progress_events, tracked_progress
from app.services.refiner import (
    _extract_all_text,
    analyze_keyword_gaps,
    calculate_keyword_match,
    count_retained_keywords,
    job_keyword_terms,
    refine_resume,
)
from app.services.resume_photo import extract_resume_photo
from app.services.resume_preservation import (
    finalize_ai_resume,
    grounding_review_warnings,
    validate_confirmed_resume,
)
from app.services.resume_quota import ResumeCreationLimitError
from app.services.tailor_selection import (
    PAGE_FIT_FINAL_OVER_WARNING,
    run_bullet_selection,
)
from app.services.text_match import keyword_in_text
from app.services.writing_loop import finalized_writing_report, run_writing_loop
from app.tenancy import current_tenant_id

logger = logging.getLogger(__name__)
_PROCESSING_CLEANUP_TIMEOUT_SECONDS = 5.0
_PROCESSING_RETIREMENT_MAX_ATTEMPTS = 3
_PROCESSING_RETIREMENT_INITIAL_BACKOFF_SECONDS = 0.1
_PROCESSING_RETIREMENT_MAX_BACKOFF_SECONDS = 0.5
_PROCESSING_SHUTDOWN_GRACE_SECONDS = 1.0
_PROCESSING_CLEANUP_TASKS: set[asyncio.Task[Any]] = set()
REFINEMENT_FAILED_WARNING = "REFINEMENT_FAILED: Resume refinement was unavailable; the previous result was kept."
DIFF_UNAVAILABLE_WARNING = "DIFF_UNAVAILABLE: Resume changes could not be calculated."


async def _auto_create_tracker_application(
    *,
    job_id: str,
    tailored_resume_id: str,
    master_resume_id: str,
    job: dict[str, Any] | None,
    title: str | None,
) -> None:
    """Best-effort: drop an ``applied`` card on the tracker after a tailoring.

    Company/role come from the cached job (zero extra LLM call). Wrapped so a
    tracker failure can never break the tailoring flow.
    """
    try:
        if title is None:
            saved_resume = await db.get_resume(tailored_resume_id)
            title = (saved_resume or {}).get("title")
        company = (job or {}).get("company")
        role = title or (job or {}).get("role")
        await db.create_application(
            job_id=job_id,
            resume_id=tailored_resume_id,
            master_resume_id=master_resume_id,
            status="applied",
            company=company,
            role=role,
        )
    except Exception as e:  # noqa: BLE001 - tracker is non-critical
        logger.warning("Failed to auto-create tracker application: %s", e)


def _get_default_prompt_id() -> str:
    """Get configured default prompt id from config file."""
    config = _load_config()
    prompt_id = config.get("default_prompt_id", DEFAULT_IMPROVE_PROMPT_ID)
    return (
        prompt_id
        if prompt_id in ACTIVE_IMPROVE_PROMPT_IDS
        else DEFAULT_IMPROVE_PROMPT_ID
    )


def _hash_job_content(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _interview_requirement_categories(keywords: dict[str, Any]) -> dict[str, list[str]]:
    """Use the canonical inventory, with legacy extractor fields as a fallback."""
    categories = keywords.get("requirement_categories")
    if isinstance(categories, dict):
        return {
            key: [item for item in (categories.get(key) or []) if isinstance(item, str)]
            for key in (
                "hard_skills_and_tools",
                "responsibilities_and_processes",
                "behavioral_traits",
                "logistics_and_conditions",
            )
        }
    return {
        "hard_skills_and_tools": [
            item
            for item in [
                *(keywords.get("required_skills") or []),
                *(keywords.get("preferred_skills") or []),
            ]
            if isinstance(item, str)
        ],
        "responsibilities_and_processes": [
            item
            for item in [
                *(keywords.get("key_responsibilities") or []),
                *(keywords.get("keywords") or []),
            ]
            if isinstance(item, str)
        ],
        "behavioral_traits": [],
        "logistics_and_conditions": [],
    }


async def _cache_job_keywords(
    job_id: str, content_hash: str, job_keywords: dict[str, Any]
) -> dict[str, Any] | None:
    """Best-effort: cache extracted keywords on the job with its content hash.

    The hash gives basic invalidation, and ATS recalculation reads this cache.
    Company/role are also surfaced to the job's top level so the tracker's
    auto-create-on-confirm path can read them without an extra LLM call.
    Returns the updated job, or None when it could not be persisted.
    """
    cache_updates: dict[str, Any] = {
        "job_keywords": job_keywords,
        "job_keywords_hash": content_hash,
    }
    # LLM output isn't guaranteed to be a string — guard before .strip().
    raw_company = job_keywords.get("company")
    raw_role = job_keywords.get("role")
    company = raw_company.strip() if isinstance(raw_company, str) else ""
    role = raw_role.strip() if isinstance(raw_role, str) else ""
    if company:
        cache_updates["company"] = company
    if role:
        cache_updates["role"] = role
    try:
        updated_job = await db.update_job(job_id, cache_updates)
        if not updated_job:
            logger.warning("Failed to persist job keywords for job %s.", job_id)
        return updated_job
    except Exception as e:
        logger.warning("Failed to persist job keywords for job %s: %s", job_id, e)
        return None


def _normalize_payload(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalize_payload(item) for item in value]
    if isinstance(value, dict):
        normalized: dict[Any, Any] = {}
        for key, val in value.items():
            normalized_key = (
                unicodedata.normalize("NFC", key) if isinstance(key, str) else key
            )
            normalized[normalized_key] = _normalize_payload(val)
        return normalized
    return value


def _serialize_interview_prep(interview_prep: InterviewPrepData | None) -> str | None:
    if interview_prep is None:
        return None
    return json.dumps(interview_prep.model_dump(mode="json"), ensure_ascii=False)


def _parse_interview_prep(
    raw: Any,
    *,
    resume_id: str | None = None,
) -> InterviewPrepData | None:
    if raw in (None, ""):
        return None
    try:
        payload = json.loads(raw) if isinstance(raw, str) else raw
        return InterviewPrepData.model_validate(payload)
    except (TypeError, json.JSONDecodeError, ValidationError, ValueError) as e:
        logger.warning(
            "Invalid interview_prep payload for resume %s: %s",
            resume_id or "<unknown>",
            e,
        )
        return None


def _hash_improved_data(data: dict[str, Any]) -> str:
    """Hash canonicalized improved data for preview/confirm validation.

    Canonicalize through ``ResumeData`` first so a payload that merely omits
    optional fields (which the schema defaults) hashes identically to its
    schema-complete form. Without this, ``improve/preview`` (which hashes the
    raw ``improved_data`` dict) and ``improve/confirm`` (which hashes the
    ``ResumeData`` round-trip, ``request.improved_data.model_dump()``) disagree
    for any stored resume whose ``processed_data`` is not schema-complete, and a
    valid tailoring is rejected with 400 ("preview hash mismatch").
    """
    try:
        canonical: dict[str, Any] = ResumeData.model_validate(data).model_dump()
    except ValidationError:
        canonical = data  # not a full resume payload; hash as-is
    normalized = _normalize_payload(canonical)
    serialized = json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,  # Preserve original behavior for hash stability
        default=str,  # Handle non-serializable types gracefully
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _normalize_personal_info_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value).strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    normalized = _normalize_payload(value)
    return json.dumps(
        normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _normalize_personal_info_custom_fields(value: Any) -> Any:
    """Expand schema defaults so older resumes compare equal at confirmation."""
    if value is None:
        return []
    if not isinstance(value, list):
        return value
    normalized: list[Any] = []
    for item in value:
        if isinstance(item, dict):
            custom_field = dict(item)
            for key in ("id", "label", "value"):
                custom_field.setdefault(key, "")
            normalized.append(custom_field)
        else:
            normalized.append(item)
    return normalized


def _raise_improve_error(
    action: str,
    stage: str,
    error: Exception,
    detail: str,
) -> NoReturn:
    logger.error("Resume %s failed during %s: %s", action, stage, error)
    error_text = str(error).lower()
    provider_unavailable_markers = (
        "ratelimit",
        "rate limit",
        "429",
        "insufficient_quota",
        "quota exceeded",
        "free-models-per-day",
        "no deployments available",
        "service unavailable",
        "serviceunavailable",
        "internal server error",
        "502",
        "503",
        "504",
    )
    if any(marker in error_text for marker in provider_unavailable_markers):
        raise HTTPException(
            status_code=503,
            detail=(
                "AI providers are temporarily unavailable or rate-limited. "
                "Please try again later."
            ),
        ) from error
    raise HTTPException(status_code=500, detail=detail)


def _validate_ai_sources(
    resume: dict[str, Any], job: dict[str, Any] | None = None
) -> None:
    """Check all stored inputs before starting expensive AI work."""
    for field in ("content", "original_markdown", "processed_data"):
        value = resume.get(field)
        if value:
            require_source_size(value)
    if job is not None:
        require_source_size(job.get("content", ""), MAX_JOB_CHARACTERS)


def _get_original_resume_data(resume: dict[str, Any]) -> dict[str, Any] | None:
    return get_original_resume_data(resume)


def _heavy_answers_cover_questions(
    questions: list[dict[str, str]], answers: list[dict[str, str]]
) -> bool:
    """Validate submitted answers while leaving unanswered items unknown."""
    expected = {
        question["id"]: question["keyword"].casefold() for question in questions
    }
    received = {str(answer.get("id") or ""): answer for answer in answers}
    if len(received) != len(answers) or not set(received) <= set(expected):
        return False
    return all(
        isinstance(answer.get("keyword"), str)
        and answer["keyword"].strip().casefold() == expected[answer_id]
        and answer.get("level") in {"used", "basic", "none"}
        and len(answer.get("context", "")) <= 240
        for answer_id, answer in received.items()
    )


def _heavy_rewrite_required_paths(
    data: dict[str, Any], skill_targets: list[dict[str, Any]] | None = None
) -> list[str]:
    """Return the summary and evidence-backed paths selected for heavy rewrite."""
    paths: list[str] = []
    summary = data.get("summary")
    if isinstance(summary, str) and summary.strip():
        paths.append("summary")
    for target in skill_targets or []:
        evidence_paths = target.get("evidence_paths", [])
        if not isinstance(evidence_paths, list):
            continue
        for path in evidence_paths:
            if not isinstance(path, str) or path == "summary":
                continue
            match = re.fullmatch(
                r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
                path,
            )
            if not match:
                continue
            section, entry_index, row_index = match.groups()
            entries = data.get(section)
            if not isinstance(entries, list) or int(entry_index) >= len(entries):
                continue
            entry = entries[int(entry_index)]
            rows = entry.get("description") if isinstance(entry, dict) else None
            index = int(row_index)
            if not isinstance(rows, list) or index >= len(rows):
                continue
            row = rows[index]
            styles = entry.get("descriptionStyles")
            if not isinstance(row, str) or not row.strip():
                continue
            if isinstance(styles, list) and index < len(styles):
                if styles[index] == "plain":
                    continue
            paths.append(path)
    return list(dict.fromkeys(paths))


def _missing_heavy_rewrite_paths(
    required_paths: list[str],
    applied_changes: list[Any],
    *,
    improved_data: dict[str, Any] | None = None,
    skill_targets: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Find lines not rewritten or still missing their mapped Heavy target."""
    replaced = {
        change.path
        for change in applied_changes
        if change.action == "replace"
        and isinstance(change.original, str)
        and isinstance(change.value, str)
        and change.original.strip() != change.value.strip()
    }
    condensed_entries = {
        change.path
        for change in applied_changes
        if change.action == "condense" and isinstance(change.path, str)
    }
    missing = {
        path
        for path in required_paths
        if path not in replaced
        and not any(
            path.startswith(f"{entry_path}[") for entry_path in condensed_entries
        )
    }

    # A changed line is not complete if it still omits the skill the planner
    # mapped to it. Otherwise a generic paraphrase can satisfy the completion
    # check while leaving the actual keyword gap untouched.
    if improved_data is not None:
        targets_by_path: dict[str, list[tuple[str, str]]] = {}
        for target in skill_targets or []:
            skill = str(target.get("skill", "")).strip()
            label = str(target.get("resume_label", skill)).strip() or skill
            for path in target.get("evidence_paths", []):
                if isinstance(path, str) and path in required_paths and skill:
                    targets_by_path.setdefault(path, []).append((skill, label))

        for path, targets in targets_by_path.items():
            value: Any = improved_data.get("summary") if path == "summary" else None
            match = re.fullmatch(
                r"(workExperience|personalProjects)\[(\d+)\]\.description\[(\d+)\]",
                path,
            )
            if match:
                entries = improved_data.get(match.group(1), [])
                entry_index, row_index = int(match.group(2)), int(match.group(3))
                if isinstance(entries, list) and entry_index < len(entries):
                    rows = entries[entry_index].get("description", [])
                    if isinstance(rows, list) and row_index < len(rows):
                        value = rows[row_index]
            if not isinstance(value, str):
                missing.add(path)
                continue
            for skill, label in targets:
                covered_at_path = skill_phrase_matches(
                    skill, value
                ) or skill_phrase_matches(label, value)
                language_covered_elsewhere = (
                    path == "summary"
                    and bool(re.search(r"\b(?:english|angielski\w*)\b", skill, re.I))
                    and ats_term_matches(
                        skill, _extract_all_text(improved_data), improved_data
                    )
                )
                if not covered_at_path and not language_covered_elsewhere:
                    missing.add(path)

    return [path for path in required_paths if path in missing]


async def _plan_skill_targets(
    *,
    original_resume_data: dict[str, Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str,
    prompt_id: str,
    response_warnings: list[str],
    job_id: str | None = None,
    progress: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Select and verify job-relevant skills before generating resume diffs."""
    skill_targets: list[dict[str, Any]] = []
    try:
        if progress is not None:
            progress["stage"] = "plan_skill_targets"
        raw_skill_plan = await generate_skill_target_plan(
            original_resume_data=original_resume_data,
            job_description=job_description,
            job_keywords=job_keywords,
            language=language,
        )
        verified_skill_plan = verify_skill_target_plan(
            raw_skill_plan,
            original_resume_data=original_resume_data,
            job_keywords=job_keywords,
            job_description=job_description,
            require_experience_evidence=is_heavy_prompt(prompt_id),
        )
        accepted_targets = verified_skill_plan.get("accepted", [])
        if isinstance(accepted_targets, list):
            skill_targets = [
                target for target in accepted_targets if isinstance(target, dict)
            ]
        rejected_targets = verified_skill_plan.get("rejected", [])
        if is_heavy_prompt(prompt_id):
            logger.info(
                "Heavy skill plan verified: %d accepted, %d rejected; targets=%s",
                len(skill_targets),
                len(rejected_targets) if isinstance(rejected_targets, list) else 0,
                [target.get("skill") for target in skill_targets],
            )
        if isinstance(rejected_targets, list) and rejected_targets:
            reasons = [
                f"{target.get('skill', 'target')}: {target.get('reason', 'unsupported evidence')}"
                for target in rejected_targets
                if isinstance(target, dict)
            ]
            response_warnings.append(
                "Unsupported skill targets were skipped: " + "; ".join(reasons)
                if reasons
                else f"{len(rejected_targets)} unsupported skill target(s) skipped"
            )
    except (AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.warning(
            "Tailoring job=%s skill_target_planning failed; continuing without it "
            "(error_type=%s)",
            job_id or "unknown",
            type(e).__name__,
        )
        response_warnings.append("Skill target planning failed")

    return skill_targets


async def _complete_heavy_rewrite(
    *,
    original_data: dict[str, Any],
    improved_data: dict[str, Any],
    applied_changes: list[Any],
    rejected_changes: list[Any],
    job_description: str,
    job_keywords: dict[str, Any],
    language: str,
    response_warnings: list[str],
    skill_targets: list[dict[str, Any]] | None = None,
    fixed_row_sections: tuple[str, ...] = (),
    progress: dict[str, str] | None = None,
) -> tuple[dict[str, Any], list[Any], list[Any]]:
    """Rewrite any summary or work/project bullets a heavy pass left untouched."""
    required_paths = _heavy_rewrite_required_paths(original_data, skill_targets)
    missing_paths = _missing_heavy_rewrite_paths(
        required_paths,
        applied_changes,
        improved_data=improved_data,
        skill_targets=skill_targets,
    )
    if not missing_paths:
        return improved_data, applied_changes, rejected_changes

    if progress is not None:
        progress["stage"] = "complete_heavy_rewrite"
    # Keep each completion response small. A single request with every missed
    # bullet can be truncated on long resumes, leaving the summary rewritten
    # while most experience rows stay untouched.
    completion_batch_size = 4
    for start in range(0, len(missing_paths), completion_batch_size):
        batch_paths = missing_paths[start : start + completion_batch_size]
        try:
            completion = await generate_resume_diffs(
                original_resume=json.dumps(improved_data, ensure_ascii=False),
                job_description=job_description,
                job_keywords=job_keywords,
                language=language,
                prompt_id="heavy",
                original_resume_data=improved_data,
                skill_targets=skill_targets or [],
                fixed_row_sections=fixed_row_sections,
                required_paths=batch_paths,
            )
            improved_data, completion_applied, completion_rejected = apply_diffs(
                original=improved_data,
                changes=completion.changes,
                allowed_skill_targets=skill_targets or [],
                fixed_row_sections=fixed_row_sections,
                require_skill_evidence=True,
            )
            applied_changes.extend(completion_applied)
            rejected_changes.extend(completion_rejected)
        except (AIOperationDeadlineExceeded, PromptSizeError):
            raise
        except Exception as e:
            logger.warning("Heavy rewrite completion pass failed: %s", e)
            response_warnings.append("Heavy rewrite completion pass failed")

    still_missing = _missing_heavy_rewrite_paths(
        required_paths,
        applied_changes,
        improved_data=improved_data,
        skill_targets=skill_targets,
    )
    if still_missing:
        logger.warning(
            "Heavy rewrite incomplete: %d mapped skill target(s) remain absent from their evidence lines",
            len(still_missing),
        )
        response_warnings.append(
            f"Heavy rewrite incomplete: {len(still_missing)} mapped skill target(s) "
            "remain absent from their evidence lines"
        )
    return improved_data, applied_changes, rejected_changes


async def _grounding_master_data(resume: dict[str, Any]) -> dict[str, Any] | None:
    """Truth source for refinement: the source master, its parent master, else the default."""
    if resume.get("is_master", False):
        return _get_original_resume_data(resume)
    parent_id = resume.get("parent_id")
    parent = await db.get_resume(parent_id) if parent_id else None
    if parent and parent.get("is_master", False):
        return _get_original_resume_data(parent)
    master_resume = await db.get_master_resume()
    if master_resume:
        return _get_original_resume_data(master_resume)
    return _get_original_resume_data(resume)


def _get_original_markdown(resume: dict[str, Any]) -> str | None:
    """Get the original markdown content from a resume.

    Checks ``original_markdown`` first (persisted at upload), then
    falls back to ``content`` if it's still in markdown format.
    """
    md = resume.get("original_markdown")
    if md and isinstance(md, str):
        return md
    if resume.get("content_type") == "md":
        content = resume.get("content", "")
        if content and isinstance(content, str):
            return content
    return None


def _has_month(date_str: str) -> bool:
    """Return True if the date string contains a month name."""
    return bool(MONTH_PATTERN.search(date_str))


def _restore_original_dates(
    original_data: dict[str, Any] | None,
    improved_data: dict[str, Any],
) -> dict[str, Any]:
    """Restore original date/years values that the LLM may have truncated.

    Compares each entry's ``years`` field in the tailored resume against
    the corresponding entry in the original.  If the original has more
    date precision (e.g. includes a month) and the tailored version lost
    it, the original value is restored.
    """
    if not original_data:
        return improved_data

    result = copy.deepcopy(improved_data)

    for section_key in ("workExperience", "education", "personalProjects"):
        orig_entries = original_data.get(section_key, [])
        result_entries = result.get(section_key, [])
        for idx, orig_entry in enumerate(orig_entries):
            if idx >= len(result_entries):
                break
            if not isinstance(orig_entry, dict) or not isinstance(
                result_entries[idx], dict
            ):
                continue
            orig_years = orig_entry.get("years", "")
            result_years = result_entries[idx].get("years", "")
            if (
                isinstance(orig_years, str)
                and isinstance(result_years, str)
                and orig_years
                and orig_years != result_years
                and _has_month(orig_years)
                and not _has_month(result_years)
            ):
                logger.info(
                    "Restoring date in %s[%d]: %r → %r",
                    section_key,
                    idx,
                    result_years,
                    orig_years,
                )
                result_entries[idx]["years"] = orig_years

    # Custom sections (itemList)
    orig_custom = original_data.get("customSections", {})
    result_custom = result.get("customSections", {})
    if isinstance(orig_custom, dict) and isinstance(result_custom, dict):
        for section_key, orig_section in orig_custom.items():
            if not isinstance(orig_section, dict):
                continue
            result_section = result_custom.get(section_key)
            if not isinstance(result_section, dict):
                continue
            if orig_section.get("sectionType") != "itemList":
                continue
            orig_items = orig_section.get("items", [])
            result_items = result_section.get("items", [])
            for idx, orig_item in enumerate(orig_items):
                if idx >= len(result_items):
                    break
                if not isinstance(orig_item, dict) or not isinstance(
                    result_items[idx], dict
                ):
                    continue
                orig_years = orig_item.get("years", "")
                result_years = result_items[idx].get("years", "")
                if (
                    isinstance(orig_years, str)
                    and isinstance(result_years, str)
                    and orig_years
                    and orig_years != result_years
                    and _has_month(orig_years)
                    and not _has_month(result_years)
                ):
                    result_items[idx]["years"] = orig_years

    return result


def _preserve_original_skills(
    original_data: dict[str, Any] | None,
    improved_data: dict[str, Any],
    *,
    preserve_technical_skills: bool = True,
) -> dict[str, Any]:
    """Restore protected skills, certs, languages, or awards dropped by the LLM.

    Heavy can opt out of restoring technical skills while keeping the other
    original lists. Dropped protected items are appended to the improved list.
    """
    if not original_data:
        return improved_data

    result = copy.deepcopy(improved_data)

    orig_additional = original_data.get("additional", {})
    if not isinstance(orig_additional, dict):
        return result
    result_additional = result.setdefault("additional", {})

    list_fields = ["certificationsTraining", "languages", "awards"]
    if preserve_technical_skills:
        list_fields.insert(0, "technicalSkills")
    for field in list_fields:
        orig_items = orig_additional.get(field, [])
        if not isinstance(orig_items, list) or not orig_items:
            continue
        current_items = result_additional.get(field, [])
        if not isinstance(current_items, list):
            current_items = []

        # Build a case-insensitive index of what the LLM kept
        current_lower = {
            item.casefold() for item in current_items if isinstance(item, str)
        }

        # Append any originals that were dropped
        restored = 0
        for item in orig_items:
            if isinstance(item, str) and item.casefold() not in current_lower:
                current_items.append(item)
                current_lower.add(item.casefold())
                restored += 1

        if restored:
            logger.info("Restored %d dropped items in additional.%s", restored, field)
        result_additional[field] = current_items

    return result


def _protect_custom_sections(
    original_data: dict[str, Any] | None,
    improved_data: dict[str, Any],
) -> dict[str, Any]:
    """Protect custom sections from LLM hallucination.

    - If an item originally had description: [], revert any fabricated descriptions.
    - If the LLM added items that weren't in the original, remove them.
    """
    if not original_data:
        return improved_data

    orig_custom = original_data.get("customSections")
    if not isinstance(orig_custom, dict) or not orig_custom:
        return improved_data

    result = copy.deepcopy(improved_data)
    result_custom = result.get("customSections")
    if not isinstance(result_custom, dict):
        return result

    for section_key, orig_section in orig_custom.items():
        if not isinstance(orig_section, dict):
            continue
        result_section = result_custom.get(section_key)
        if not isinstance(result_section, dict):
            # Section was removed by LLM — restore original
            result_custom[section_key] = copy.deepcopy(orig_section)
            logger.info("Restored missing custom section: %s", section_key)
            continue

        section_type = orig_section.get("sectionType", "")
        if section_type == "itemList":
            orig_items = orig_section.get("items", [])
            result_items = result_section.get("items", [])
            if not isinstance(orig_items, list) or not isinstance(result_items, list):
                continue

            # Trim any items the LLM added beyond the original count
            if len(result_items) > len(orig_items):
                logger.info(
                    "Trimming %d hallucinated items from customSections.%s",
                    len(result_items) - len(orig_items),
                    section_key,
                )
                result_items = result_items[: len(orig_items)]

            # Revert fabricated descriptions on items that had empty descriptions
            for idx, orig_item in enumerate(orig_items):
                if idx >= len(result_items):
                    break
                if not isinstance(orig_item, dict):
                    continue
                orig_desc = orig_item.get("description")
                if isinstance(orig_desc, list) and len(orig_desc) == 0:
                    result_desc = result_items[idx].get("description")
                    if isinstance(result_desc, list) and len(result_desc) > 0:
                        logger.info(
                            "Reverted fabricated description on customSections.%s.items[%d]",
                            section_key,
                            idx,
                        )
                        result_items[idx]["description"] = []

            result_section["items"] = result_items

    result["customSections"] = result_custom
    return result


def _preserve_personal_info(
    original_data: dict[str, Any] | None,
    improved_data: dict[str, Any],
    *,
    allow_headline_rewrite: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Preserve personal info from original, return warnings if unable.

    Uses deep copy to prevent mutation of original data.
    """
    warnings: list[str] = []

    if not original_data:
        warnings.append(
            "Original resume data unavailable - personal info may be AI-generated"
        )
        return improved_data, warnings

    original_info = original_data.get("personalInfo")
    if not isinstance(original_info, dict):
        warnings.append("Original personal info missing or invalid")
        return improved_data, warnings

    # SVC-001: Use deep copy to prevent any mutation of original data
    result = copy.deepcopy(improved_data)
    headline = (
        result.get("personalInfo", {}).get("title")
        if isinstance(result.get("personalInfo"), dict)
        else None
    )
    result["personalInfo"] = copy.deepcopy(original_info)
    if allow_headline_rewrite and isinstance(headline, str) and headline.strip():
        result["personalInfo"]["title"] = headline
    return result, warnings


def _set_tailored_headline(
    resume_data: dict[str, Any], prompt_id: str, job_keywords: dict[str, Any]
) -> dict[str, Any]:
    """Keep the audited Heavy headline and fill it from the cleaned role if absent."""
    if is_heavy_prompt(prompt_id):
        info = resume_data.get("personalInfo")
        if isinstance(info, dict) and not str(info.get("title") or "").strip():
            info["title"] = str(job_keywords.get("clean_role_title") or "")
    return resume_data


def _offer_content_language(job_keywords: dict[str, Any], fallback: str) -> str:
    """Use the language detected from the offer for the tailored CV content."""
    target_language = job_keywords.get("target_language")
    if isinstance(target_language, str) and re.fullmatch(
        r"[a-z]{2}", target_language.strip().lower()
    ):
        return target_language.strip().lower()
    return fallback


def _finalized_refinement_stats(
    stats: RefinementStats,
    applied_keywords: list[str],
    finalized_data: dict[str, Any],
    job_keywords: dict[str, Any],
) -> RefinementStats:
    """Report only keyword changes retained in the finalized resume."""
    return stats.model_copy(
        update={
            "keywords_injected": count_retained_keywords(
                applied_keywords, finalized_data
            ),
            "final_match_percentage": calculate_keyword_match(
                finalized_data, job_keywords
            ),
        }
    )


def _build_ats_score(
    improved_data: dict[str, Any],
    job_keywords: dict[str, Any],
    refinement_result: Any,
    refinement_successful: bool,
) -> ATSScore | None:
    """Build ATSScore from refinement result and resume data."""
    return _ats_score_model(
        improved_data,
        job_keywords,
        refinement_result.keyword_analysis
        if refinement_successful and refinement_result is not None
        else None,
    )


def _ats_score_model(
    improved_data: dict[str, Any],
    job_keywords: dict[str, Any],
    kw_analysis: Any,
) -> ATSScore | None:
    """ATSScore for ``improved_data``; keyword lists come from ``kw_analysis``."""
    try:
        final_match = calculate_keyword_match(improved_data, job_keywords)
        ats_raw = compute_ats_score(
            refined_resume=improved_data,
            job_keywords=job_keywords,
            keyword_match_percentage=final_match,
            missing_keywords=kw_analysis.non_injectable_keywords if kw_analysis else [],
            injectable_keywords=kw_analysis.injectable_keywords if kw_analysis else [],
            language=get_content_language(),
        )
        return ATSScore(
            overall_score=ats_raw["overall_score"],
            sub_scores=ATSSubScores(**ats_raw["sub_scores"]),
            missing_keywords=ats_raw["missing_keywords"],
            injectable_keywords=ats_raw["injectable_keywords"],
            recommendations=ats_raw["recommendations"],
        )
    except Exception:
        logger.warning("ATS score computation failed", exc_info=True)
        return None


def _calculate_diff_from_resume(
    resume: dict[str, Any],
    improved_data: dict[str, Any],
    original_data: dict[str, Any] | None = None,
) -> tuple[ResumeDiffSummary | None, list[ResumeFieldDiff] | None, str | None]:
    """Calculate resume diffs when structured data is available.

    ``original_data`` overrides the stored resume as the diff baseline (used when
    tailoring from a condensed source). Returns (summary, changes, error_reason).
    Error reason is None on success, or a string describing why diff calculation
    failed.
    """
    original_data = original_data or _get_original_resume_data(resume)
    if not original_data:
        return None, None, "original_data_missing"
    from app.services.improver import calculate_resume_diff

    try:
        summary, changes = calculate_resume_diff(original_data, improved_data)
        return summary, changes, None
    except Exception as e:
        logger.warning("Skipping resume diff due to calculation failure: %s", e)
        return None, None, "calculation_error"


def _validate_confirm_payload(
    original_data: dict[str, Any] | None,
    improved_data: dict[str, Any],
    *,
    allow_appended_rows: bool = False,
    allow_removed_rows: bool = False,
    allow_removed_entries: bool = False,
    allow_condensed_changes: bool = False,
    allow_restructured_rows: bool = False,
    allow_skill_rewrite: bool = False,
    allow_headline_rewrite: bool = False,
    allow_translated_titles: bool = False,
) -> None:
    if not original_data:
        logger.warning(
            "Skipping confirm payload validation; structured resume data unavailable."
        )
        return
    original_info = original_data.get("personalInfo")
    improved_info = improved_data.get("personalInfo")
    # JSON-008: Explicit null checks with clear error messages
    if original_info is None:
        raise ValueError("Original resume missing personalInfo")
    if improved_info is None:
        raise ValueError("Improved resume missing personalInfo")
    if not isinstance(original_info, dict):
        raise ValueError(
            f"Original personalInfo is not a dict: {type(original_info).__name__}"
        )
    if not isinstance(improved_info, dict):
        raise ValueError(
            f"Improved personalInfo is not a dict: {type(improved_info).__name__}"
        )
    fields = set(original_info.keys()) | set(improved_info.keys())
    mismatches = [
        field
        for field in sorted(fields)
        if not (allow_headline_rewrite and field == "title")
        and _normalize_personal_info_value(
            _normalize_personal_info_custom_fields(original_info.get(field))
            if field == "customFields"
            else original_info.get(field)
        )
        != _normalize_personal_info_value(
            _normalize_personal_info_custom_fields(improved_info.get(field))
            if field == "customFields"
            else improved_info.get(field)
        )
    ]
    if mismatches:
        raise ValueError(f"personalInfo fields changed: {', '.join(mismatches)}")
    preservation_violations = validate_confirmed_resume(
        original_data,
        improved_data,
        allow_appended_rows=allow_appended_rows,
        allow_removed_rows=allow_removed_rows,
        allow_removed_entries=allow_removed_entries,
        allow_condensed_changes=allow_condensed_changes,
        allow_restructured_rows=allow_restructured_rows,
        allow_skill_rewrite=allow_skill_rewrite,
        allow_translated_titles=allow_translated_titles,
    )
    if preservation_violations:
        raise ValueError(
            "source preservation failed: " + ", ".join(preservation_violations)
        )


async def _generate_auxiliary_messages(
    improved_data: dict[str, Any],
    job_content: str,
    language: str,
    enable_cover_letter: bool,
    enable_outreach: bool,
    enable_interview_prep: bool,
    forced_keywords: list[str] | None = None,
) -> tuple[str | None, str | None, str | None, InterviewPrepData | None, list[str]]:
    """Generate cover letter, outreach, interview prep, and resume title.

    Returns (cover_letter, outreach_message, title, interview_prep, warnings).
    """
    cover_letter = None
    outreach_message = None
    title = None
    interview_prep = None
    warnings: list[str] = []
    # Finish optional work before the operation deadline so successful outputs
    # can still be persisted if one provider call stalls. The remaining slice is
    # reserved for the resume/improvement transaction.
    generation_timeout = max(0.001, remaining_timeout() * 0.8)
    generation_tasks: list[Awaitable[str | InterviewPrepData]] = []
    task_labels: list[str] = []

    # Title generation is always on (no feature flag)
    generation_tasks.append(generate_resume_title(job_content, language))
    task_labels.append("title")

    if enable_cover_letter:
        generation_tasks.append(
            generate_cover_letter(improved_data, job_content, language)
        )
        task_labels.append("cover_letter")
    if enable_outreach:
        generation_tasks.append(
            generate_outreach_message(improved_data, job_content, language)
        )
        task_labels.append("outreach")
    if enable_interview_prep:
        generation_tasks.append(
            generate_interview_prep(
                improved_data, job_content, language, forced_keywords=forced_keywords
            )
        )
        task_labels.append("interview_prep")

    async def bounded_generation(
        generation: Awaitable[str | InterviewPrepData],
    ) -> str | InterviewPrepData:
        return await asyncio.wait_for(generation, timeout=generation_timeout)

    results = await asyncio.gather(
        *(bounded_generation(task) for task in generation_tasks),
        return_exceptions=True,
    )
    for label, result in zip(task_labels, results):
        if isinstance(result, (AIOperationDeadlineExceeded, PromptSizeError)):
            raise result
        if isinstance(result, Exception):
            logger.warning(
                "%s generation failed: %s",
                label,
                result,
                exc_info=result,
            )
            warnings.append(f"{label.replace('_', ' ').title()} generation failed")
        else:
            if label != "interview_prep" and (
                not isinstance(result, str) or not result.strip()
            ):
                logger.warning("%s generation returned empty output", label)
                warnings.append(f"{label.replace('_', ' ').title()} generation failed")
                continue
            if label == "title":
                title = result.strip()
            elif label == "cover_letter":
                cover_letter = result.strip()
            elif label == "outreach":
                outreach_message = result.strip()
            elif label == "interview_prep":
                interview_prep = result

    return cover_letter, outreach_message, title, interview_prep, warnings


router = APIRouter(route_class=AIOperationRoute, prefix="/resumes", tags=["Resumes"])

# Legacy binary .doc is not listed: the document converter cannot read it, so
# it is refused here with a clear message instead of failing after upload.
ALLOWED_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
DOCUMENT_TYPES_BY_EXTENSION = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
LEGACY_DOC_DETAIL = (
    "Legacy Word .doc files are not supported. Save the file as DOCX or PDF "
    "and upload it again."
)
UNPARSED_RESUME_PDF_DETAIL = (
    "This resume has not been processed yet, so there is nothing to put in a PDF. "
    "Retry processing it from the dashboard, then download again."
)
PASSWORD_PDF_DETAIL = (
    "This PDF is password-protected. Remove the password (or print it to a new "
    "PDF) and upload it again."
)
# Browsers report "" or application/octet-stream when the OS has no MIME
# mapping for the extension (e.g. .docx on Windows without Office).
UNKNOWN_CONTENT_TYPES = {None, "", "application/octet-stream"}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB
MAX_RESUME_PDF_BYTES = 2_000_000  # PRACUJ.PL upload limit (decimal MB)
UPLOAD_READ_CHUNK_SIZE = 64 * 1024
MASTER_LIMIT_DETAIL = (
    "You can keep up to 5 master resumes. Delete one before adding another."
)


def _has_renderable_resume_data(resume: dict[str, Any]) -> bool:
    """Whether the print page can render this resume (mirrors its data lookup)."""
    if resume.get("processed_data"):
        return True
    try:
        # Builder saves store the structured resume as JSON in ``content``.
        return isinstance(json.loads(resume.get("content") or ""), dict)
    except ValueError:
        return False


def _validate_upload_type(file: UploadFile) -> None:
    """Require the declared MIME type to match a supported filename extension."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix == ".doc" or file.content_type == "application/msword":
        raise HTTPException(status_code=400, detail=LEGACY_DOC_DETAIL)
    content_type = file.content_type
    if content_type in UNKNOWN_CONTENT_TYPES and suffix in DOCUMENT_TYPES_BY_EXTENSION:
        # The container preflight still validates the bytes by this suffix.
        content_type = DOCUMENT_TYPES_BY_EXTENSION[suffix]
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file type: {content_type}. Allowed: PDF, DOCX",
        )

    if DOCUMENT_TYPES_BY_EXTENSION.get(suffix) != content_type:
        raise HTTPException(
            status_code=400,
            detail="Upload a valid PDF or DOCX file.",
        )


async def _read_upload_content(file: UploadFile) -> bytes:
    """Read at most one byte beyond the raw upload limit in bounded chunks."""
    content = bytearray()
    while len(content) <= MAX_FILE_SIZE:
        read_size = min(UPLOAD_READ_CHUNK_SIZE, MAX_FILE_SIZE - len(content) + 1)
        chunk = await file.read(read_size)
        if not chunk:
            return bytes(content)
        content.extend(chunk)
    raise HTTPException(
        status_code=413,
        detail=f"File too large. Maximum size: {MAX_FILE_SIZE // (1024 * 1024)}MB",
    )


def _require_processing_commit(
    outcome: ProcessingFinishOutcome,
    *,
    deleted_detail: str,
) -> None:
    """Map a compare-and-set miss to an intentional client outcome."""
    if outcome == "committed":
        return
    if outcome == "missing":
        raise HTTPException(status_code=404, detail=deleted_detail)
    raise HTTPException(
        status_code=409,
        detail="Resume processing was superseded by a newer attempt.",
    )


async def _await_processing_cleanup(task: asyncio.Task[Any]) -> Any:
    """Bound caller waiting while a tracked task retains database ownership."""
    _PROCESSING_CLEANUP_TASKS.add(task)

    def finished(cleanup: asyncio.Task[Any]) -> None:
        _PROCESSING_CLEANUP_TASKS.discard(cleanup)
        if not cleanup.cancelled():
            error = cleanup.exception()
            if error is not None:
                logger.error(
                    "Owned processing cleanup failed",
                    exc_info=(type(error), error, error.__traceback__),
                )

    task.add_done_callback(finished)
    deadline = asyncio.get_running_loop().time() + _PROCESSING_CLEANUP_TIMEOUT_SECONDS
    while not task.done():
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError("Processing cleanup continues in the background")
        try:
            # Unlike wait_for, cancellation or timeout of this waiter never
            # cancels the owned transaction/retirement task.
            await asyncio.wait({task}, timeout=remaining)
        except asyncio.CancelledError:
            continue
    return task.result()


async def _retire_processing_attempt(
    resume_id: str, processing_token: str | None
) -> None:
    """Retire an attempt after bounded contention retries."""
    retry_delay = _PROCESSING_RETIREMENT_INITIAL_BACKOFF_SECONDS
    for attempt in range(1, _PROCESSING_RETIREMENT_MAX_ATTEMPTS + 1):
        try:
            await db.finish_resume_processing(
                resume_id, processing_token, processing_status="failed"
            )
            return
        except DatabaseBusyError:
            if attempt == _PROCESSING_RETIREMENT_MAX_ATTEMPTS:
                logger.error(
                    "Processing retirement exhausted %d attempts for resume %s; "
                    "the processing row remains retryable",
                    attempt,
                    resume_id,
                )
                raise
            # Each failed reservation closes its session. Back off without
            # holding a transaction; the tracked task still owns retirement.
            await asyncio.sleep(retry_delay)
            retry_delay = min(
                retry_delay * 2,
                _PROCESSING_RETIREMENT_MAX_BACKOFF_SECONDS,
            )


async def drain_processing_cleanup_tasks() -> None:
    """Settle tracked processing cleanup before the database is disposed."""
    cleanup_tasks = set(_PROCESSING_CLEANUP_TASKS)
    if not cleanup_tasks:
        return

    _, pending = await asyncio.wait(
        cleanup_tasks,
        timeout=_PROCESSING_SHUTDOWN_GRACE_SECONDS,
    )
    if pending:
        logger.warning(
            "Cancelling %d processing cleanup task(s) during shutdown",
            len(pending),
        )
        for task in pending:
            task.cancel()

    # Do not wrap this gather in wait_for: an in-flight SQLite operation must
    # finish unwinding and release its connection before db.close() runs.
    await asyncio.gather(*cleanup_tasks, return_exceptions=True)


async def _finish_cancelled_processing(
    resume_id: str, processing_token: str | None
) -> None:
    """Retire only this attempt, deferring a stalled cleanup after a bounded wait."""
    cleanup = asyncio.create_task(
        _retire_processing_attempt(resume_id, processing_token)
    )
    try:
        await _await_processing_cleanup(cleanup)
    except TimeoutError:
        logger.warning("Processing retirement continues for resume %s", resume_id)
    except Exception:
        logger.exception("Failed to retire cancelled processing for %s", resume_id)


async def _claim_processing(
    resume_id: str, *, allow_ready_at: str | None = None
) -> str | None:
    """Recover ownership when cancellation arrives during a committed claim."""
    claim = asyncio.create_task(
        db.claim_resume_processing(resume_id, allow_ready_at=allow_ready_at)
    )
    try:
        return await asyncio.shield(claim)
    except asyncio.CancelledError:

        async def retire_claim() -> None:
            token = await claim
            if token is not None:
                await _retire_processing_attempt(resume_id, token)

        retirement = asyncio.create_task(retire_claim())
        try:
            await _await_processing_cleanup(retirement)
        except TimeoutError:
            logger.warning(
                "Processing claim retirement continues for resume %s", resume_id
            )
        except Exception:
            logger.exception(
                "Failed to settle cancelled processing claim for %s", resume_id
            )
        raise


@router.post(
    "/upload",
    response_model=ResumeUploadResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def upload_resume(
    request: Request, file: UploadFile = File(...)
) -> ResumeUploadResponse:
    """Upload and process a resume file (PDF/DOCX).

    Converts the file to Markdown and stores it in the database.
    Optionally parses to structured JSON if LLM is configured.
    """
    await db.ensure_resume_creation_available()
    _validate_upload_type(file)

    content = await _read_upload_content(file)

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    # Convert to markdown
    try:
        markdown_content = await parse_document(content, file.filename or "resume.pdf")
    except DocumentPageLimitError as e:
        logger.warning("PDF page limit exceeded for %s: %s", file.filename, e)
        raise HTTPException(
            status_code=413,
            detail=(
                f"PDF has more than {MAX_PDF_PREFLIGHT_PAGES} pages. "
                "Please upload a shorter document."
            ),
        )
    except DocumentResourceLimitError as e:
        logger.warning("Document resource limit exceeded for %s: %s", file.filename, e)
        raise HTTPException(
            status_code=413,
            detail=(
                "Document content is too large to process. "
                f"Maximum expanded size is {MAX_UNPACKED_DOCUMENT_BYTES // (1024 * 1024)}MB "
                f"and extracted text is {MAX_EXTRACTED_TEXT_BYTES // (1024 * 1024)}MB."
            ),
        )
    except DocumentPasswordError as e:
        logger.info("Password-protected PDF refused: %s", file.filename)
        raise HTTPException(status_code=422, detail=PASSWORD_PDF_DETAIL) from e
    except TimeoutError as e:
        logger.warning("Document conversion exceeded its deadline")
        raise HTTPException(
            status_code=504,
            detail="Document conversion timed out. Please try a simpler document.",
        ) from e
    except (DatabaseBusyError, PromptSizeError):
        raise
    except Exception:
        logger.exception("Document parsing failed")
        raise HTTPException(
            status_code=422,
            detail="Failed to parse document. Please upload a valid PDF or DOCX file.",
        )

    # Validate extracted text is not empty (image-based PDFs / scanned documents)
    if not markdown_content or not markdown_content.strip():
        raise HTTPException(
            status_code=422,
            detail=(
                "Could not extract text from the uploaded file. The document may be "
                "image-based or scanned. Please upload a text-based PDF or DOCX "
                "with selectable text, or run OCR first."
            ),
        )

    # Store in database first with "processing" status (atomic master assignment)
    # original_markdown is preserved permanently for date reference even after
    # builder saves overwrite `content` with JSON.
    require_source_size(markdown_content)
    photo_settings = await asyncio.to_thread(
        extract_resume_photo, content, file.filename or "resume.pdf"
    )
    try:
        resume = await db.create_resume_atomic_master(
            content=markdown_content,
            content_type="md",
            filename=file.filename,
            processed_data=None,
            processing_status="processing",
            original_markdown=markdown_content,
            template_settings={"photo": photo_settings} if photo_settings else None,
        )
    except MasterResumeLimitError as e:
        logger.info("Upload rejected: %s", e)
        raise HTTPException(status_code=409, detail=MASTER_LIMIT_DETAIL) from e

    # Preserve acknowledgement of this request's committed insert even if its
    # parse fails or the outer operation timer cancels the handler. A status
    # snapshot would be misleading while retirement/newer work is still pending.
    request.state.uploaded_resume = (
        resume["resume_id"],
        resume.get("is_master", False),
    )

    try:
        processing_token = await _claim_processing(resume["resume_id"])
    except DatabaseBusyError:
        # This request created the row, but no claim was installed. Retire it
        # only while its token is still NULL; a concurrent owner/save wins.
        await _finish_cancelled_processing(resume["resume_id"], None)
        raise
    except ResumeNotFoundError as e:
        raise HTTPException(
            status_code=404, detail="Resume was deleted during upload processing."
        ) from e
    if processing_token is None:
        raise HTTPException(
            status_code=409,
            detail="Resume processing was superseded by a newer attempt.",
        )

    try:
        # Try to parse to structured JSON (optional, may fail if LLM not configured)
        try:
            processed_data = await parse_resume_to_json(markdown_content)
        except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
            raise
        except Exception as e:
            logger.warning(f"Resume parsing to JSON failed for {file.filename}: {e}")
            outcome = await db.finish_resume_processing(
                resume["resume_id"],
                processing_token,
                processing_status="failed",
            )
            _require_processing_commit(
                outcome,
                deleted_detail="Resume was deleted during upload processing.",
            )
            resume["processing_status"] = "failed"
        else:
            outcome = await db.finish_resume_processing(
                resume["resume_id"],
                processing_token,
                processing_status="ready",
                processed_data=processed_data,
            )
            _require_processing_commit(
                outcome,
                deleted_detail="Resume was deleted during upload processing.",
            )
            resume["processed_data"] = processed_data
            resume["processing_status"] = "ready"

        # Return accurate status to client (API-001 fix)
        return ResumeUploadResponse(
            message=(
                f"File {file.filename} uploaded successfully"
                if resume["processing_status"] == "ready"
                else f"File {file.filename} uploaded but parsing failed"
            ),
            request_id=str(uuid4()),
            resume_id=resume["resume_id"],
            processing_status=resume["processing_status"],
            is_master=resume.get("is_master", False),
            is_default_master=resume.get("is_default_master", False),
        )
    except (
        asyncio.CancelledError,
        AIOperationDeadlineExceeded,
        PromptSizeError,
        DatabaseBusyError,
    ):
        await _finish_cancelled_processing(resume["resume_id"], processing_token)
        raise


@router.get("/creation-quota")
async def get_resume_creation_quota() -> dict[str, Any]:
    """Return this account's current provider-specific resume creation quota."""
    return await db.get_resume_creation_quota()


@router.get("", response_model=ResumeFetchResponse)
async def get_resume(resume_id: str = Query(...)) -> ResumeFetchResponse:
    """Fetch resume details by ID.

    Returns both raw markdown and structured data (if available),
    plus cover letter and outreach message if they exist.
    Applies lazy migration for section metadata if needed.
    """
    resume = await db.get_resume(resume_id)

    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    # Get processing status (default to "pending" for old records)
    processing_status = resume.get("processing_status", "pending")

    # Build response
    raw_resume = RawResume(
        id=None,  # TinyDB doesn't have numeric IDs like SQL
        content=resume["content"],
        content_type=resume["content_type"],
        created_at=resume["created_at"],
        processing_status=processing_status,
    )

    # Get processed data if available (no more on-demand parsing)
    processed_data = resume.get("processed_data")

    # Apply lazy migration - add section metadata to old resumes
    if processed_data:
        processed_data = normalize_resume_data(processed_data)

    processed_resume = (
        ResumeData.model_validate(processed_data) if processed_data else None
    )

    return ResumeFetchResponse(
        request_id=str(uuid4()),
        data=ResumeFetchData(
            resume_id=resume_id,
            raw_resume=raw_resume,
            processed_resume=processed_resume,
            cover_letter=resume.get("cover_letter"),
            outreach_message=resume.get("outreach_message"),
            interview_prep=_parse_interview_prep(
                resume.get("interview_prep"),
                resume_id=resume_id,
            ),
            parent_id=resume.get("parent_id"),
            prompt_id=resume.get("prompt_id"),
            title=resume.get("title"),
            is_master=resume.get("is_master", False),
            is_default_master=resume.get("is_default_master", False),
            template_settings=resume.get("template_settings"),
        ),
    )


@router.get("/list", response_model=ResumeListResponse)
async def list_resumes(include_master: bool = Query(False)) -> ResumeListResponse:
    """List resumes, optionally including the master resume."""
    resumes = await db.list_resumes()
    if not include_master:
        resumes = [resume for resume in resumes if not resume.get("is_master", False)]

    resumes.sort(key=lambda item: item.get("updated_at", ""), reverse=True)

    summaries = [
        ResumeSummary(
            resume_id=resume["resume_id"],
            filename=resume.get("filename"),
            is_master=resume.get("is_master", False),
            is_default_master=resume.get("is_default_master", False),
            parent_id=resume.get("parent_id"),
            prompt_id=resume.get("prompt_id"),
            processing_status=resume.get("processing_status", "pending"),
            created_at=resume.get("created_at", ""),
            updated_at=resume.get("updated_at", ""),
            title=resume.get("title"),
            template_settings=resume.get("template_settings"),
        )
        for resume in resumes
    ]

    return ResumeListResponse(request_id=str(uuid4()), data=summaries)


@router.get("/render-drafts/{token}")
async def get_render_draft(token: str) -> dict[str, Any]:
    """Serve a short-lived unsaved draft to the print route for page measurement."""
    data = render_drafts.get(token)
    if data is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return {"data": {"processed_resume": data}}


@router.post("/improve/heavy/prepare")
async def prepare_heavy(request: ImproveResumeRequest) -> dict[str, Any]:
    """Return offer-skill questions grounded in this exact resume and job."""
    request = request.model_copy(
        update={"prompt_id": request.prompt_id or DEFAULT_IMPROVE_PROMPT_ID}
    )
    await db.ensure_resume_creation_available()
    resume = await db.get_resume(request.resume_id)
    job = await db.get_job(request.job_id)
    if not resume or not job:
        raise HTTPException(status_code=404, detail="Resume or job not found")
    _validate_ai_sources(resume, job)
    source = _get_original_resume_data(resume)
    if not source:
        raise HTTPException(status_code=409, detail="Resume has no structured data")
    fingerprint = source_fingerprint(source, job["content"])
    billing_operation_id = request.progress_id or str(uuid4())
    billing_user_id = current_tenant_id() or "local"
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    cached = await _begin_preparation(
        billing_user_id, billing_operation_id, fingerprint
    )
    if cached is not None:
        return cached

    try:
        result = await _prepare_saved_job_questions(
            request,
            resume,
            job,
            source,
            fingerprint,
            billing_operation_id,
        )
        result["match_operation_id"] = billing_operation_id
        await _finish_preparation(billing_user_id, billing_operation_id, result)
        return result
    except BaseException:
        await _fail_preparation(billing_user_id, billing_operation_id)
        await settle_match(db, billing_user_id, billing_operation_id, success=False)
        raise


async def _begin_preparation(
    user_id: str, operation_id: str, fingerprint: str
) -> dict[str, Any] | None:
    try:
        return await begin_match_preparation(db, user_id, operation_id, fingerprint)
    except MatchPreparationInProgressError as error:
        raise HTTPException(
            status_code=409, detail="This preparation is already in progress"
        ) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


async def _finish_preparation(
    user_id: str, operation_id: str, payload: dict[str, Any]
) -> None:
    await finish_match_preparation(db, user_id, operation_id, payload)


async def _fail_preparation(user_id: str, operation_id: str) -> None:
    await fail_match_preparation(db, user_id, operation_id)


async def _prepare_saved_job_questions(
    request: ImproveResumeRequest,
    resume: dict[str, Any],
    job: dict[str, Any],
    source: dict[str, Any],
    fingerprint: str,
    billing_operation_id: str,
) -> dict[str, Any]:
    analysis = None
    if requires_interview(request.prompt_id):
        with tracked_progress(billing_operation_id, "prepare_questions", timed=True):
            keywords = await extract_job_keywords(job["content"])
            target_language = _offer_content_language(keywords, get_content_language())
            direct_writer = uses_direct_writer(request.prompt_id)
            interview_source = source_with_confirmed_skills(
                source, resume.get("confirmed_skills"), target_language
            )
            interview = await prepare_heavy_plus_interview(
                interview_source,
                job["content"],
                target_language,
                {"company": job.get("company"), "role": job.get("role")},
                quick_actions=request.prompt_id in {"heavy", "ronaldinho"},
                research_company=direct_writer,
                allow_activities=request.prompt_id == "ronaldinho",
                requirement_categories=_interview_requirement_categories(keywords),
            )
            questions = []
            for index, question in enumerate(interview["questions"], start=1):
                prepared_question = {
                    "id": f"q{index}",
                    "keyword": question["keyword"],
                    "question": question["question"],
                    "answer_mode": question["answer_mode"],
                    "fact_kind": question["fact_kind"],
                    "evidence_scope": question["evidence_scope"],
                }
                if question["answer_mode"] == "activities":
                    prepared_question["activities"] = question["activities"]
                elif question["answer_mode"] == "options":
                    prepared_question["options"] = {
                        key: question[key] for key in ("a", "b", "c")
                    }
                elif question.get("cv_label"):
                    prepared_question["cv_label"] = question["cv_label"]
                questions.append(prepared_question)
            analysis = interview["analysis"] if direct_writer else {}
            analysis["interview_questions"] = questions
            await _cache_job_keywords(
                request.job_id, _hash_job_content(job["content"]), keywords
            )
    else:
        source = source_with_confirmed_skills(
            source, resume.get("confirmed_skills"), get_content_language()
        )
        keywords = await extract_job_keywords(job["content"])
        questions = missing_heavy_questions(
            source,
            keywords,
            get_content_language(),
            confirmed_skills=resume.get("confirmed_skills"),
            job_description=job["content"],
        )
        await _cache_job_keywords(
            request.job_id, _hash_job_content(job["content"]), keywords
        )
    return {
        "fingerprint": fingerprint,
        "questions": questions,
        "ats_plan": None,
        "analysis": analysis,
        **(
            {"contexts": ronaldinho_question_contexts(source)}
            if any(
                question.get("evidence_scope") == "cv_entry" for question in questions
            )
            else {}
        ),
    }


@router.post("/improve/heavy/prepare-text")
async def prepare_heavy_text(request: HeavyPrepareTextRequest) -> dict[str, Any]:
    """Prepare offer-skill questions for an offer not yet saved as a job."""
    from app.services.job_import import trim_pracuj_application_tail

    await db.ensure_resume_creation_available()

    require_source_size(request.job_description.strip(), MAX_JOB_CHARACTERS)
    description = trim_pracuj_application_tail(request.job_description.strip())
    if not description:
        raise HTTPException(status_code=400, detail="Job description cannot be empty")
    resume = await db.get_resume(request.resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    _validate_ai_sources(resume)
    source = _get_original_resume_data(resume)
    if not source:
        raise HTTPException(status_code=409, detail="Resume has no structured data")
    fingerprint = source_fingerprint(source, description)
    billing_operation_id = request.progress_id or str(uuid4())
    billing_user_id = current_tenant_id() or "local"
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    cached = await _begin_preparation(
        billing_user_id, billing_operation_id, fingerprint
    )
    if cached is not None:
        return cached

    try:
        result = await _prepare_pasted_job_questions(
            request,
            resume,
            source,
            description,
            fingerprint,
            billing_operation_id,
        )
        result["match_operation_id"] = billing_operation_id
        await _finish_preparation(billing_user_id, billing_operation_id, result)
        return result
    except BaseException:
        await _fail_preparation(billing_user_id, billing_operation_id)
        await settle_match(db, billing_user_id, billing_operation_id, success=False)
        raise


async def _prepare_pasted_job_questions(
    request: HeavyPrepareTextRequest,
    resume: dict[str, Any],
    source: dict[str, Any],
    description: str,
    fingerprint: str,
    billing_operation_id: str,
) -> dict[str, Any]:
    grounded_source = (
        source
        if uses_direct_writer(request.prompt_id)
        else source_with_confirmed_skills(
            source, resume.get("confirmed_skills"), get_content_language()
        )
    )
    with tracked_progress(
        billing_operation_id,
        "prepare_questions",
        timed=requires_interview(request.prompt_id),
    ) as progress:
        _set_pipeline_stage(progress, "extract_job_keywords")
        keywords = await extract_job_keywords(description)
        language = _offer_content_language(keywords, get_content_language())
        _set_pipeline_stage(progress, "plan_skill_targets")
        analysis = None
        direct_writer = uses_direct_writer(request.prompt_id)
        if requires_interview(request.prompt_id):
            interview = await prepare_heavy_plus_interview(
                grounded_source,
                description,
                language,
                {"company": request.company, "role": request.role},
                quick_actions=request.prompt_id in {"heavy", "ronaldinho"},
                research_company=direct_writer,
                allow_activities=request.prompt_id == "ronaldinho",
                requirement_categories=_interview_requirement_categories(keywords),
            )
            questions = []
            for index, question in enumerate(interview["questions"], start=1):
                prepared_question = {
                    "id": f"q{index}",
                    "keyword": question["keyword"],
                    "question": question["question"],
                    "answer_mode": question["answer_mode"],
                    "fact_kind": question["fact_kind"],
                    "evidence_scope": question["evidence_scope"],
                }
                if question["answer_mode"] == "activities":
                    prepared_question["activities"] = question["activities"]
                elif question["answer_mode"] == "options":
                    prepared_question["options"] = {
                        key: question[key] for key in ("a", "b", "c")
                    }
                elif question.get("cv_label"):
                    prepared_question["cv_label"] = question["cv_label"]
                questions.append(prepared_question)
            analysis = interview["analysis"] if direct_writer else {}
            analysis["interview_questions"] = questions
        else:
            questions = missing_heavy_questions(
                grounded_source,
                keywords,
                language,
                confirmed_skills=resume.get("confirmed_skills"),
                job_description=description,
            )
    return {
        "fingerprint": fingerprint,
        "questions": questions,
        "analysis": analysis,
        **(
            {"contexts": ronaldinho_question_contexts(source)}
            if any(
                question.get("evidence_scope") == "cv_entry" for question in questions
            )
            else {}
        ),
    }


@router.post("/improve/heavy/prepare/{operation_id}/cancel")
async def cancel_heavy_preparation(operation_id: str) -> dict[str, Any]:
    """Cancel an unqueued prepared match and return its reserved credit."""
    cancelled = await cancel_match_preparation(
        db, current_tenant_id() or "local", operation_id
    )
    if not cancelled:
        raise HTTPException(
            status_code=409,
            detail="Preparation is missing, already transferred, or already cancelled",
        )
    return {"cancelled": True, "match_operation_id": operation_id}


@router.post("/improve/preview", response_model=ImproveResumeResponse)
async def improve_resume_preview_endpoint(
    request: ImproveResumeRequest,
) -> ImproveResumeResponse:
    """Preview a tailored resume without persisting it.

    The response includes resume_preview data but leaves resume_id null.
    """
    await db.ensure_resume_creation_available()
    resume = await db.get_resume(request.resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    job = await db.get_job(request.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job description not found")

    _validate_ai_sources(resume, job)
    language = get_content_language()
    prompt_id = request.prompt_id or _get_default_prompt_id()
    billing_user_id = current_tenant_id() or "local"
    billing_operation_id = request.progress_id or str(uuid4())
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error

    prepared_request = request.model_copy(update={"progress_id": billing_operation_id})
    detail = "Failed to preview resume. Please try again."
    billing_success = False
    try:
        with tracked_progress(
            billing_operation_id,
            "load_job_keywords",
            timed=requires_interview(prompt_id),
        ) as progress:
            result = await _run_preview_with_progress(
                prepared_request, resume, job, language, prompt_id, progress, detail
            )
        await transfer_match_preparation(db, billing_user_id, billing_operation_id)
        billing_success = True
        return result
    finally:
        if not billing_success:
            await settle_match(
                db,
                billing_user_id,
                billing_operation_id,
                success=False,
            )
            finish_model_usage(billing_operation_id, status="failed")


async def _run_preview_with_progress(
    request: ImproveResumeRequest,
    resume: dict[str, Any],
    job: dict[str, Any],
    language: str,
    prompt_id: str,
    progress: dict[str, str],
    detail: str,
) -> ImproveResumeResponse:
    try:
        return await asyncio.wait_for(
            _improve_preview_flow(
                request=request,
                resume=resume,
                job=job,
                language=language,
                prompt_id=prompt_id,
                progress=progress,
            ),
            timeout=remaining_timeout(),
        )
    except PreviewConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except asyncio.CancelledError:
        logger.info("Improve preview cancelled at stage=%s", progress["stage"])
        raise
    except asyncio.TimeoutError:
        logger.error(
            "Improve preview timed out at stage=%s after %ss for resume %s / job %s",
            progress["stage"],
            settings.request_timeout_seconds,
            request.resume_id,
            request.job_id,
        )
        raise HTTPException(
            status_code=504,
            detail=(
                f"Resume tailoring timed out after {settings.request_timeout_seconds}s. "
                "If you are running a local LLM, raise REQUEST_TIMEOUT_SECONDS (and the "
                "matching frontend NEXT_PUBLIC_REQUEST_TIMEOUT_MS); otherwise try a shorter "
                "job description or a simpler prompt."
            ),
        )
    except (DatabaseBusyError, PromptSizeError):
        raise
    except Exception as e:
        _raise_improve_error("preview", progress["stage"], e, detail)


async def _improve_preview_flow(
    *,
    request: ImproveResumeRequest,
    resume: dict[str, Any],
    job: dict[str, Any],
    language: str,
    prompt_id: str,
    progress: dict[str, str] | None = None,
) -> ImproveResumeResponse:
    """Inner flow for improve/preview, extracted so it can be wrapped in wait_for."""
    if progress is None:
        progress = {}
    progress["stage"] = "load_job_keywords"
    job_keywords = job.get("job_keywords")
    job_keywords_hash = job.get("job_keywords_hash")
    content_hash = _hash_job_content(job["content"])
    if (
        not job_keywords
        or job_keywords_hash != content_hash
        or not job_keywords.get("target_language")
    ):
        job_keywords = await extract_job_keywords(job["content"])
        await _cache_job_keywords(request.job_id, content_hash, job_keywords)
    language = _offer_content_language(job_keywords, language)
    progress["stage"] = "load_original_resume"
    original_resume_data = _get_original_resume_data(resume)
    if requires_interview(prompt_id):
        if not original_resume_data:
            raise PreviewConflictError(
                "Heavy tailoring requires a structured master CV"
            )
        if request.heavy_source_fingerprint != source_fingerprint(
            original_resume_data, job["content"]
        ):
            raise PreviewConflictError(
                "Please answer every Heavy clarification question"
            )
        if uses_direct_writer(prompt_id):
            if not request.heavy_plus_analysis:
                raise PreviewConflictError(
                    "This mode requires its prepared offer and resume analysis"
                )
            answers = request.heavy_answers
            prepared_questions = (request.heavy_plus_analysis or {}).get(
                "interview_questions"
            )
            valid = (
                valid_interview_answers(
                    original_resume_data, prepared_questions, answers
                )
                if isinstance(prepared_questions, list) and prepared_questions
                else valid_ronaldinho_answers(original_resume_data, answers)
                if prompt_id == "ronaldinho"
                else 5 <= len(answers) <= 8
                and len({str(answer.get("id") or "") for answer in answers})
                == len(answers)
                and not any(
                    not re.fullmatch(r"q[1-8]", str(answer.get("id") or ""))
                    or not isinstance(answer.get("keyword"), str)
                    or not answer["keyword"].strip()
                    or answer.get("level") not in {"used", "basic", "none"}
                    or len(answer.get("context", "")) > 500
                    for answer in answers
                )
            )
            if not valid:
                raise PreviewConflictError(
                    "This mode requires one answer to each interview question"
                )
        else:
            prepared_questions = (request.heavy_plus_analysis or {}).get(
                "_interview_questions"
            )
            valid = (
                valid_interview_answers(
                    original_resume_data, prepared_questions, request.heavy_answers
                )
                if isinstance(prepared_questions, list) and prepared_questions
                else _heavy_answers_cover_questions(
                    missing_heavy_questions(
                        original_resume_data,
                        job_keywords,
                        language,
                        confirmed_skills=resume.get("confirmed_skills"),
                        job_description=job["content"],
                    ),
                    request.heavy_answers,
                )
            )
            if not valid:
                raise PreviewConflictError(
                    "Please answer every Heavy clarification question"
                )
    elif request.heavy_answers:
        if (
            not original_resume_data
            or request.heavy_source_fingerprint
            != source_fingerprint(original_resume_data, job["content"])
        ):
            raise PreviewConflictError(
                "Resume or offer changed after questions were prepared"
            )
        if any(
            not re.fullmatch(r"q[1-9]\d*", str(answer.get("id") or ""))
            or not isinstance(answer.get("keyword"), str)
            or not answer["keyword"].strip()
            or answer.get("level", "used") not in {"used", "basic"}
            or len(answer.get("context", "")) > 240
            for answer in request.heavy_answers
        ):
            raise PreviewConflictError("Unknown clarification answer")
    selected_skills = [
        {
            "keyword": answer["keyword"],
            "level": answer["level"],
            "context": answer.get("context", ""),
        }
        for answer in request.heavy_answers
        if answer.get("level") in {"used", "basic"} and answer.get("keyword")
    ]
    verified_answers = [
        answer
        for answer in request.heavy_answers
        if answer.get("level") in {"used", "basic"} and answer.get("keyword")
    ]
    if original_resume_data and not uses_direct_writer(prompt_id):
        original_resume_data = source_with_confirmed_skills(
            original_resume_data,
            [*(resume.get("confirmed_skills") or []), *selected_skills],
            language,
        )
        original_resume_data = apply_confirmed_candidate_facts(
            original_resume_data, request.heavy_answers, language
        )
    # Collect warnings throughout the process
    response_warnings: list[str] = []
    allow_appended_rows = False

    bullet_selection = None
    source_content = resume["content"]
    # Page selection is used by content-fitting modes only; direct writers receive
    # the user's optional page target inside their generation prompt.
    fixed_row_sections: tuple[str, ...] = ()

    # Heavy is a full-document author; other modes retain verified diffs.
    if original_resume_data and prompt_id == "heavy_plus":
        improved_data = await rewrite_heavy_plus(
            original_resume_data,
            job["content"],
            request.heavy_plus_analysis or {},
            request.heavy_answers,
            language,
            request.max_pages,
            progress,
        )
        await _cache_job_keywords(request.job_id, content_hash, job_keywords)
    elif original_resume_data and prompt_id == "ronaldinho":
        improved_data = await rewrite_ronaldinho(
            original_resume_data,
            job["content"],
            request.heavy_plus_analysis or {},
            request.heavy_answers,
            language,
            request.max_pages,
            progress,
        )
        await _cache_job_keywords(request.job_id, content_hash, job_keywords)
    elif original_resume_data and prompt_id == "heavy":
        improved_data = await rewrite_heavy(
            original_resume_data,
            job["content"],
            job_keywords,
            language,
            answers=verified_answers,
            strength=request.heavy_strength,
            target_pages=request.max_pages,
            progress=progress,
            warnings=response_warnings,
            fixed_row_sections=fixed_row_sections,
        )
        await _cache_job_keywords(request.job_id, content_hash, job_keywords)
        allow_appended_rows = True
    elif original_resume_data:
        skill_targets = await _plan_skill_targets(
            original_resume_data=original_resume_data,
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=prompt_id,
            response_warnings=response_warnings,
            progress=progress,
        )

        progress["stage"] = "generate_resume_diffs"
        diff_result = await generate_resume_diffs(
            original_resume=source_content,
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=prompt_id,
            original_resume_data=original_resume_data,
            skill_targets=skill_targets,
            fixed_row_sections=fixed_row_sections,
        )

        progress["stage"] = "apply_resume_diffs"
        improved_data, applied_changes, rejected_changes = apply_diffs(
            original=original_resume_data,
            changes=(
                [
                    change
                    for change in diff_result.changes
                    if change.action != "add_skill"
                ]
                if is_heavy_prompt(prompt_id)
                else diff_result.changes
            ),
            allowed_skill_targets=skill_targets,
            fixed_row_sections=fixed_row_sections,
            allow_bullet_reorder=is_heavy_prompt(prompt_id),
            allow_work_title_rewrite=True,
            require_skill_evidence=is_heavy_prompt(prompt_id),
        )

        if is_heavy_prompt(prompt_id):
            (
                improved_data,
                applied_changes,
                rejected_changes,
            ) = await _complete_heavy_rewrite(
                original_data=original_resume_data,
                improved_data=improved_data,
                applied_changes=applied_changes,
                rejected_changes=rejected_changes,
                job_description=job["content"],
                job_keywords=job_keywords,
                language=language,
                response_warnings=response_warnings,
                skill_targets=skill_targets,
                fixed_row_sections=fixed_row_sections,
                progress=progress,
            )
            (
                improved_data,
                evidence_applied,
                evidence_rejected,
            ) = complete_heavy_skill_evidence(
                improved_data,
                skill_targets,
                fixed_row_sections=fixed_row_sections,
                condensed_entries={
                    change.path
                    for change in applied_changes
                    if change.action == "condense"
                },
            )
            applied_changes.extend(evidence_applied)
            rejected_changes.extend(evidence_rejected)
        allow_appended_rows = any(
            change.action == "append" for change in applied_changes
        )

        diff_warnings = verify_diff_result(
            original=original_resume_data,
            result=improved_data,
            applied_changes=applied_changes,
            job_keywords=job_keywords,
            allow_work_title_rewrite=True,
        )
        response_warnings.extend(diff_warnings)

        # An append refused on a harness-chosen bullet set is expected (and logged by
        # apply_diffs); only other rejections are worth a user-facing warning.
        unexpected_rejections = [
            change
            for change in rejected_changes
            if not is_fixed_row_append(change, fixed_row_sections)
        ]
        if unexpected_rejections:
            response_warnings.append(
                f"{len(unexpected_rejections)} change(s) rejected during verification"
            )

        logger.info(
            "Diff-based improve: %d applied, %d rejected, %d warnings",
            len(applied_changes),
            len(rejected_changes),
            len(diff_warnings),
        )
    else:
        # Fallback to full-output mode when no structured data available
        progress["stage"] = "generate_resume"
        improved_data = await improve_resume(
            original_resume=resume["content"],
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=prompt_id,
            original_resume_data=original_resume_data,
        )

    progress["stage"] = "preserve_source_fields"
    # Safety nets (defense in depth — should rarely activate with diff-based flow)
    if not uses_direct_writer(prompt_id):
        improved_data, preserve_warnings = _preserve_personal_info(
            original_resume_data,
            improved_data,
            allow_headline_rewrite=is_heavy_prompt(prompt_id),
        )
        response_warnings.extend(preserve_warnings)

    if not is_heavy_prompt(prompt_id) and not uses_direct_writer(prompt_id):
        improved_data = _restore_original_dates(original_resume_data, improved_data)
        original_markdown = _get_original_markdown(resume)
        if original_markdown:
            improved_data = restore_dates_from_markdown(
                improved_data, original_markdown
            )
    if not uses_direct_writer(prompt_id):
        improved_data = _preserve_original_skills(
            original_resume_data,
            improved_data,
            preserve_technical_skills=not is_heavy_prompt(prompt_id),
        )
        improved_data = _protect_custom_sections(original_resume_data, improved_data)

    # Multi-pass refinement: keyword injection, AI phrase removal, alignment validation
    refinement_stats: RefinementStats | None = None
    refinement_result = None
    refinement_attempted = False
    refinement_successful = False
    master_data = None
    try:
        # Get master resume for alignment validation
        if not uses_direct_writer(prompt_id):
            master_data = await _grounding_master_data(resume)
        if master_data and not is_heavy_prompt(prompt_id):
            initial_match = calculate_keyword_match(improved_data, job_keywords)
            refinement_attempted = True
            progress["stage"] = "refine_resume"
            refinement_result = await refine_resume(
                initial_tailored=improved_data,
                master_resume=master_data,
                job_description=job["content"],
                job_keywords=job_keywords,
                config=RefinementConfig(
                    enable_master_alignment_check=not is_heavy_prompt(prompt_id)
                ),
                fixed_row_sections=fixed_row_sections,
            )
            improved_data = refinement_result.refined_data
            refinement_stats = refinement_result.to_stats(initial_match)
            refinement_successful = True
            logger.info(
                "Refinement completed: %d passes, %d AI phrases removed",
                refinement_result.passes_completed,
                len(refinement_result.ai_phrases_removed),
            )
    except (AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.warning("Refinement failed, using unrefined result: %s", e)
        if refinement_attempted:
            response_warnings.append(REFINEMENT_FAILED_WARNING)

    writing = None
    if not is_heavy_prompt(prompt_id) and not uses_direct_writer(prompt_id):
        improved_data, writing = await _run_tailor_writing_loop(
            improved_data, language, prompt_id, progress
        )

    if original_resume_data and not uses_direct_writer(prompt_id):
        improved_data = finalize_ai_resume(
            original_resume_data,
            improved_data,
            allow_review_claims=True,
            allow_appended_rows=allow_appended_rows,
            allow_restructured_rows=is_heavy_prompt(prompt_id),
            allow_novel_claims=prompt_id == "heavy_plus",
            allow_skill_rewrite=is_heavy_prompt(prompt_id),
            allow_headline_rewrite=is_heavy_prompt(prompt_id),
            allow_cross_section_summary_facts=is_heavy_prompt(prompt_id),
            allow_translated_titles=True,
            target_language=language,
            fixed_row_sections=fixed_row_sections,
        )
        response_warnings.extend(
            grounding_review_warnings(original_resume_data, improved_data)
        )
        if refinement_stats is not None and refinement_result is not None:
            refinement_stats = _finalized_refinement_stats(
                refinement_stats,
                refinement_result.keywords_applied,
                improved_data,
                job_keywords,
            )

    if not uses_direct_writer(prompt_id):
        improved_data = _set_tailored_headline(improved_data, prompt_id, job_keywords)

    if (
        not uses_direct_writer(prompt_id)
        and original_resume_data
        and request.page_fit is not None
    ):
        progress["stage"] = "select_bullets"
        selection = await run_bullet_selection(
            source_data=improved_data,
            job_description=job["content"],
            job_keywords=job_keywords,
            max_per_entry=None,
            page_fit=request.page_fit,
            max_pages=request.max_pages,
        )
        improved_data = selection.data
        bullet_selection = selection.summary
        bullet_selection.final_check = (
            "skipped" if selection.summary.page_fit == "unavailable" else "ok"
        )
        response_warnings.extend(selection.warnings)
        if selection.summary.page_fit == "over":
            response_warnings.append(PAGE_FIT_FINAL_OVER_WARNING)

    if prompt_id == "heavy":
        trace_heavy_decision(
            "heavy_final",
            resume=improved_data,
            **heavy_writing_diagnostics(improved_data, language),
            **assess_heavy(improved_data, job_keywords),
        )

    if selected_skills and not uses_direct_writer(prompt_id):
        await db.save_confirmed_skills(request.resume_id, selected_skills)

    progress["stage"] = "register_preview"
    improved_text = json.dumps(improved_data, indent=2)
    preview_hash = _hash_improved_data(improved_data)
    improvements = generate_improvements(job_keywords, language=get_content_language())
    registered_preview = await db.register_preview(
        source_id=request.resume_id,
        job_id=request.job_id,
        payload_hash=preview_hash,
        source_hash=resume_fingerprint(
            resume["content"],
            resume.get("processed_data"),
            resume.get("original_markdown"),
        ),
        job_hash=job_fingerprint(job["content"]),
        prompt_id=prompt_id,
        ttl_seconds=settings.preview_ttl_seconds,
        improvements=improvements,
        billing_operation_id=request.progress_id,
        source_data=(
            original_resume_data
            if bullet_selection is not None
            or requires_interview(prompt_id)
            or selected_skills
            else None
        ),
    )
    progress["stage"] = "calculate_diff"
    diff_summary, detailed_changes, diff_error = _calculate_diff_from_resume(
        resume,
        improved_data,
        original_resume_data,
    )
    if diff_error:
        response_warnings.append(DIFF_UNAVAILABLE_WARNING)

    request_id = str(uuid4())
    progress["stage"] = "serialize_preview"
    return ImproveResumeResponse(
        request_id=request_id,
        data=ImproveResumeData(
            request_id=request_id,
            resume_id=None,
            preview_id=registered_preview["preview_id"],
            preview_expires_at=registered_preview["expires_at"],
            job_id=request.job_id,
            resume_preview=ResumeData.model_validate(improved_data),
            improvements=[
                {
                    "suggestion": imp["suggestion"],
                    "lineNumber": imp.get("lineNumber"),
                }
                for imp in improvements
            ],
            markdownOriginal=resume["content"],
            markdownImproved=improved_text,
            cover_letter=None,
            outreach_message=None,
            interview_prep=None,
            diff_summary=diff_summary,
            detailed_changes=detailed_changes,
            refinement_stats=refinement_stats,
            ats_score=_ats_score_model(
                improved_data,
                job_keywords,
                refinement_result.keyword_analysis
                if refinement_successful and refinement_result is not None
                else analyze_keyword_gaps(
                    job_keywords,
                    improved_data,
                    master_data or original_resume_data or improved_data,
                ),
            ),
            bullet_selection=bullet_selection,
            writing=finalized_writing_report(
                writing, improved_data, language, original_resume_data
            ),
            warnings=response_warnings,
            refinement_attempted=refinement_attempted,
            refinement_successful=refinement_successful,
        ),
    )


async def _run_tailor_writing_loop(
    improved_data: dict[str, Any],
    language: str,
    prompt_id: str,
    progress: dict[str, str] | None = None,
) -> tuple[dict[str, Any], WritingReport | None]:
    """Critique the tailored resume; rewrite hard findings unless Light nudge.

    A failure keeps the tailored resume as it was (the report is then None).
    """
    try:
        loop = await run_writing_loop(
            improved_data,
            language=language,
            rewrite=prompt_id != "nudge",
            heavy=is_heavy_prompt(prompt_id),
            progress=progress,
        )
        return loop.data, loop.report
    except (AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.warning("Writing loop failed, keeping the tailored text: %s", e)
        return improved_data, None


@router.get("/improve/progress/{progress_id}")
async def improve_progress_stream(progress_id: str) -> StreamingResponse:
    """Stream the live stages of a preview or writing run (server-sent events)."""
    if not progress_id or len(progress_id) > 64:
        raise HTTPException(status_code=404, detail="Unknown progress id")
    return StreamingResponse(
        progress_events(progress_id, settings.request_timeout_seconds + 30),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


def _clean_keywords(values: list[str]) -> list[str]:
    """Trimmed, de-duplicated (case-insensitive) keyword strings."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for value in values:
        keyword = value.strip()[:80] if isinstance(value, str) else ""
        if keyword and keyword.casefold() not in seen:
            seen.add(keyword.casefold())
            cleaned.append(keyword)
    return cleaned


async def _add_master_skills(master_id: str, keywords: list[str]) -> None:
    """Add confirmed keywords to the master's skills list (best effort).

    The tailored resume is already saved; a failure here only means the next
    tailoring asks about the keyword again, so it is logged, not raised.
    """
    if not keywords:
        return
    try:
        await db.add_resume_skills(master_id, keywords)
    except Exception:
        logger.warning(
            "Adding confirmed skills to master %s failed", master_id, exc_info=True
        )


@router.post("/improve/apply-keywords", response_model=ImproveResumeResponse)
async def apply_keywords_endpoint(
    request: ApplyKeywordsRequest,
) -> ImproveResumeResponse:
    """Work chosen job keywords into a preview; the result is a new preview.

    A keyword the master does not show is applied only with ``attested``.
    Nothing is saved until the new preview is confirmed.
    """
    resume = await db.get_resume(request.resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    job = await db.get_job(request.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job description not found")
    _validate_ai_sources(resume, job)

    current = request.improved_data.model_dump()
    preview = await db.get_preview(request.preview_id)
    if (
        preview is None
        or preview["source_id"] != request.resume_id
        or preview["job_id"] != request.job_id
        or preview["result_resume_id"] is not None
        or preview["expires_at"] <= datetime.now(timezone.utc).isoformat()
        or preview["payload_hash"] != _hash_improved_data(current)
    ):
        raise HTTPException(
            status_code=409,
            detail="Preview expired or changed. Please generate a new preview.",
        )
    billing_user_id = current_tenant_id() or "local"
    billing_operation_id = preview.get("billing_operation_id") or request.preview_id
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    job_keywords = _scorable_job_keywords(job)
    if not job_keywords:
        raise HTTPException(
            status_code=409,
            detail="This job has no keywords. Please generate a new preview.",
        )
    source = preview["source_data"] or _get_original_resume_data(resume)
    if source is None:
        raise HTTPException(status_code=400, detail="Resume has no structured data.")
    master = await _grounding_master_data(resume) or source
    master_text = _extract_all_text(master)
    terms = {term.casefold(): term for term in job_keyword_terms(job_keywords)}

    keywords: list[str] = []
    attested_keywords: set[str] = set()
    for item in request.keywords:
        term = terms.get(item.keyword.strip().casefold())
        if term is None:
            raise HTTPException(
                status_code=400, detail="Only keywords from this job can be applied."
            )
        if not item.attested and not keyword_in_text(term, master_text):
            raise HTTPException(
                status_code=400,
                detail="Confirm each keyword your master resume does not show.",
            )
        if term not in keywords:
            keywords.append(term)
        if item.attested:
            # The UI's "Mam tę umiejętność" action is an explicit claim that
            # this missing job term belongs in the candidate's skills list.
            attested_keywords.add(term.casefold())

    language = _offer_content_language(job_keywords, get_content_language())
    job_skill_terms = {
        term.strip().casefold()
        for field in ("required_skills", "preferred_skills")
        for term in job_keywords.get(field, [])
        if isinstance(term, str) and term.strip()
    }
    selected_skills = [
        keyword
        for keyword in keywords
        if keyword.casefold() in job_skill_terms
        or keyword.casefold() in attested_keywords
    ]
    try:
        forced = await asyncio.wait_for(
            force_keywords(
                current,
                keywords,
                job["content"],
                language,
                skill_keywords=selected_skills,
            ),
            timeout=remaining_timeout(),
        )
    except asyncio.TimeoutError as e:
        await settle_match(db, billing_user_id, billing_operation_id, success=False)
        raise HTTPException(
            status_code=504, detail="Applying keywords timed out. Please try again."
        ) from e
    except BaseException:
        await settle_match(db, billing_user_id, billing_operation_id, success=False)
        raise
    direct_writer = uses_direct_writer(preview["prompt_id"])
    if direct_writer:
        final = ResumeData.model_validate(forced).model_dump()
    elif is_heavy_prompt(preview["prompt_id"]):
        final = ResumeData.model_validate(
            preserve_heavy(
                source,
                forced,
                allow_removed_rows=True,
                allow_removed_entries=True,
                allow_condensed_changes=True,
                target_language=language,
            )
        ).model_dump()
    else:
        final = ResumeData.model_validate(
            finalize_ai_resume(
                source,
                forced,
                allow_appended_rows=True,
                allow_removed_rows=True,
                allow_removed_entries=True,
                allow_condensed_changes=True,
                allow_translated_titles=True,
                target_language=language,
            )
        ).model_dump()
    if not direct_writer:
        final = _set_tailored_headline(final, preview["prompt_id"] or "", job_keywords)
    placements = keyword_placements(current, final, keywords)

    # The replacement keeps the original preview's input fingerprints, so
    # register_preview (which re-checks them in its write transaction) refuses
    # it when the master or the job changed since the first preview.
    try:
        registered = await db.register_preview(
            source_id=request.resume_id,
            job_id=request.job_id,
            payload_hash=_hash_improved_data(final),
            source_hash=preview["source_hash"],
            job_hash=preview["job_hash"],
            prompt_id=preview["prompt_id"],
            ttl_seconds=settings.preview_ttl_seconds,
            improvements=preview["improvements"],
            source_data=preview["source_data"],
            billing_operation_id=billing_operation_id,
        )
    except PreviewConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    response_warnings: list[str] = []
    diff_summary, detailed_changes, diff_error = _calculate_diff_from_resume(
        resume, final, source
    )
    if diff_error:
        response_warnings.append(DIFF_UNAVAILABLE_WARNING)
    request_id = str(uuid4())
    return ImproveResumeResponse(
        request_id=request_id,
        data=ImproveResumeData(
            request_id=request_id,
            resume_id=None,
            preview_id=registered["preview_id"],
            preview_expires_at=registered["expires_at"],
            job_id=request.job_id,
            resume_preview=ResumeData.model_validate(final),
            improvements=[
                {"suggestion": imp["suggestion"], "lineNumber": imp.get("lineNumber")}
                for imp in preview["improvements"]
            ],
            markdownOriginal=resume["content"],
            markdownImproved=json.dumps(final, indent=2),
            diff_summary=diff_summary,
            detailed_changes=detailed_changes,
            ats_score=_ats_score_model(
                final, job_keywords, analyze_keyword_gaps(job_keywords, final, master)
            ),
            writing=finalized_writing_report(None, final, language, source),
            keyword_placements=placements,
            forced_keywords=[p.keyword for p in placements if p.paths],
            warnings=response_warnings,
        ),
    )


@router.post("/improve/confirm", response_model=ImproveResumeResponse)
async def improve_resume_confirm_endpoint(
    request: ImproveResumeConfirmRequest,
) -> ImproveResumeResponse:
    """Confirm an accepted input snapshot once, with durable replay semantics."""
    resume = await db.get_resume(request.resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    job = await db.get_job(request.job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job description not found")

    _validate_ai_sources(resume, job)
    billing_user_id = current_tenant_id() or "local"
    stored_preview = await db.get_preview(request.preview_id)
    billing_operation_id = (
        stored_preview.get("billing_operation_id")
        if stored_preview and stored_preview.get("billing_operation_id")
        else request.preview_id
    )
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    billing_success = False
    stage = "claim_preview"
    detail = "Failed to confirm resume. Please try again."
    claim: PreviewClaim | None = None
    try:
        improved_data = request.improved_data.model_dump()
        claim = await db.claim_preview(
            preview_id=request.preview_id,
            source_id=request.resume_id,
            job_id=request.job_id,
            payload_hash=_hash_improved_data(improved_data),
            lease_seconds=settings.request_timeout_seconds + 15,
        )
        if claim.response is not None:
            data = ImproveResumeData.model_validate(claim.response)
            if data.resume_id:
                await _auto_create_tracker_application(
                    job_id=request.job_id,
                    tailored_resume_id=data.resume_id,
                    master_resume_id=request.resume_id,
                    job=job,
                    title=None,
                )
            billing_success = True
            return ImproveResumeResponse(request_id=data.request_id, data=data)

        # A concurrent request may have used the last slot while this preview was
        # open. Check before generating cover letter/interview materials; the
        # database transaction checks again when the CV is committed.
        await db.ensure_resume_creation_available()

        job_keywords = job.get("job_keywords") or {}
        language = _offer_content_language(job_keywords, get_content_language())
        forced_keywords = _clean_keywords(request.forced_keywords)

        try:
            original = claim.source_data or _get_original_resume_data(resume)
            if original is None:
                raise ValueError(
                    "Original resume data is unavailable; process the source before preview"
                )
            heavy = is_heavy_prompt(claim.prompt_id)
            direct_writer = uses_direct_writer(claim.prompt_id)
            validation_source = copy.deepcopy(original)
            if direct_writer:
                canonical = ResumeData.model_validate(improved_data).model_dump()
            elif heavy:
                canonical = ResumeData.model_validate(
                    preserve_heavy(
                        validation_source,
                        improved_data,
                        allow_removed_rows=True,
                        allow_removed_entries=True,
                        allow_condensed_changes=True,
                        target_language=language,
                    )
                ).model_dump()
            else:
                canonical = ResumeData.model_validate(
                    finalize_ai_resume(
                        original,
                        improved_data,
                        allow_appended_rows=True,
                        allow_removed_rows=True,
                        allow_removed_entries=True,
                        allow_condensed_changes=True,
                        allow_translated_titles=True,
                        target_language=language,
                    )
                ).model_dump()
            if not direct_writer and canonical != improved_data:
                raise ValueError(
                    "Registered preview no longer satisfies preservation rules"
                )
            if not direct_writer:
                _validate_confirm_payload(
                    validation_source,
                    improved_data,
                    allow_appended_rows=True,
                    allow_removed_rows=True,
                    allow_removed_entries=True,
                    allow_condensed_changes=True,
                    allow_restructured_rows=heavy,
                    allow_skill_rewrite=heavy,
                    allow_headline_rewrite=heavy,
                    allow_translated_titles=True,
                )
        except ValueError as e:
            logger.warning("Resume confirm rejected: %s", e)
            raise HTTPException(
                status_code=400,
                detail="Invalid improved resume data. Please retry preview.",
            ) from e

        stage = "calculate_diff"
        response_warnings: list[str] = []
        diff_summary, detailed_changes, diff_error = _calculate_diff_from_resume(
            resume, improved_data, original
        )
        if diff_error:
            response_warnings.append(DIFF_UNAVAILABLE_WARNING)
        if original and not uses_direct_writer(claim.prompt_id):
            response_warnings.extend(grounding_review_warnings(original, improved_data))

        # The durable claim lasts longer than the bounded external work. Other
        # workers return a retryable conflict instead of duplicating generation.
        stage = "generate_auxiliary_messages"
        (
            cover_letter,
            outreach_message,
            title,
            interview_prep,
            aux_warnings,
        ) = await asyncio.wait_for(
            _generate_auxiliary_messages(
                improved_data,
                job["content"],
                language,
                False,
                False,
                False,
                forced_keywords=forced_keywords,
            ),
            timeout=remaining_timeout(),
        )
        response_warnings.extend(aux_warnings)
        improved_text = json.dumps(improved_data, indent=2)
        request_id = str(uuid4())
        response = ImproveResumeData(
            request_id=request_id,
            resume_id=None,
            job_id=request.job_id,
            resume_preview=request.improved_data,
            improvements=claim.improvements or [],
            markdownOriginal=resume["content"],
            markdownImproved=improved_text,
            cover_letter=cover_letter,
            outreach_message=outreach_message,
            interview_prep=interview_prep,
            diff_summary=diff_summary,
            detailed_changes=detailed_changes,
            forced_keywords=forced_keywords,
            warnings=response_warnings,
        )
        ats_record: dict[str, Any] | None = None
        job_keywords = _cached_job_keywords(job)
        if job_keywords is not None:
            try:
                ats_record = _score_tailored_data(
                    improved_data,
                    job_keywords,
                    await _grounding_master_data(resume) or improved_data,
                )
            except Exception:
                logger.warning("ATS score at confirmation failed", exc_info=True)
        stage = "commit_confirmation"
        result = await db.complete_preview(
            claim=claim,
            resume_fields={
                "content": improved_text,
                "content_type": "json",
                "filename": f"tailored_{resume.get('filename', 'resume')}",
                "is_master": False,
                "parent_id": request.resume_id,
                "prompt_id": claim.prompt_id,
                "processed_data": improved_data,
                "processing_status": "ready",
                "cover_letter": cover_letter,
                "outreach_message": outreach_message,
                "interview_prep": _serialize_interview_prep(interview_prep),
                "title": title,
                "template_settings": copy.deepcopy(resume.get("template_settings")),
            },
            response_data=response.model_dump(mode="json"),
            improvements=claim.improvements or [],
            ats_score=ats_record,
            forced_keywords=forced_keywords,
        )
        claim = None  # The transaction committed; there is no lease to release.
        await _add_master_skills(
            request.resume_id,
            [
                keyword
                for keyword in _clean_keywords(request.master_skills_to_add)
                if keyword in forced_keywords
            ],
        )
        data = ImproveResumeData.model_validate(result)
        if data.resume_id:
            await _auto_create_tracker_application(
                job_id=request.job_id,
                tailored_resume_id=data.resume_id,
                master_resume_id=request.resume_id,
                job=job,
                title=None,
            )
        billing_success = True
        return ImproveResumeResponse(request_id=data.request_id, data=data)
    except PreviewBusyError as e:
        raise HTTPException(
            status_code=409, detail=str(e), headers={"Retry-After": "1"}
        ) from e
    except PreviewConflictError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except PreviewValidationError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except asyncio.TimeoutError as e:
        logger.error(
            "Confirmation auxiliary generation timed out for preview %s",
            claim.preview_id if claim else None,
        )
        raise HTTPException(
            status_code=504, detail="Confirmation timed out. Please try again."
        ) from e
    except HTTPException:
        raise
    except (DatabaseBusyError, PromptSizeError, ResumeCreationLimitError):
        raise
    except Exception as e:
        _raise_improve_error("confirm", stage, e, detail)
    finally:
        await settle_match(
            db,
            billing_user_id,
            billing_operation_id,
            success=billing_success,
        )
        finish_model_usage(
            billing_operation_id,
            status="completed" if billing_success else "failed",
        )
        if claim is not None and claim.token is not None:
            try:
                await asyncio.shield(db.release_preview_claim(claim))
            except Exception:
                logger.exception(
                    "Failed to release confirmation claim for %s", claim.preview_id
                )


@router.post("/improve/preview/{preview_id}/cancel")
async def cancel_tailoring_preview(preview_id: str) -> dict[str, Any]:
    """Cancel an unconfirmed tailoring preview and return its reserved match."""
    preview = await db.get_preview(preview_id)
    if preview is None:
        raise HTTPException(status_code=404, detail="Preview not found")
    if preview.get("result_resume_id") is not None:
        raise HTTPException(status_code=409, detail="Preview is already confirmed")
    operation_id = preview.get("billing_operation_id") or preview_id
    await settle_match(
        db,
        current_tenant_id() or "local",
        operation_id,
        success=False,
    )
    finish_model_usage(operation_id, status="cancelled")
    return {"cancelled": True, "preview_id": preview_id}


async def execute_tailoring_pipeline(
    resume_id: str,
    job_id: str,
    prompt_id: str | None = None,
    max_pages: int | None = None,
    heavy_strength: str = "safe",
    heavy_answers: list[dict[str, Any]] | None = None,
    heavy_plus_analysis: dict[str, Any] | None = None,
    progress_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], str, dict[str, Any]]:
    """Run the tailoring pipeline and time heavy rewrites end to end."""
    effective_prompt_id = prompt_id or _get_default_prompt_id()
    # Queue items expose this registered stage through /jobs/queue polling.
    # Interactive calls retain the existing job-id progress contract.
    with tracked_progress(
        progress_id or job_id,
        "load_resume",
        timed=requires_interview(effective_prompt_id),
    ) as progress:
        return await _execute_tailoring_pipeline_inner(
            resume_id=resume_id,
            job_id=job_id,
            prompt_id=effective_prompt_id,
            max_pages=max_pages,
            **(
                {
                    "heavy_strength": heavy_strength,
                    "heavy_answers": heavy_answers,
                    "heavy_plus_analysis": heavy_plus_analysis,
                }
                if requires_interview(effective_prompt_id)
                else {}
            ),
            progress=progress,
        )


def _set_pipeline_stage(progress: dict[str, str] | None, stage: str) -> None:
    if progress is not None:
        progress["stage"] = stage


async def _execute_tailoring_pipeline_inner(
    resume_id: str,
    job_id: str,
    prompt_id: str,
    max_pages: int | None = None,
    progress: dict[str, str] | None = None,
    heavy_strength: str = "safe",
    heavy_answers: list[dict[str, Any]] | None = None,
    heavy_plus_analysis: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], str, dict[str, Any]]:
    """Core tailoring pipeline for a single resume and job description.

    Returns:
        (tailored_resume, improved_data, improvements, request_id, extra_meta)
    """
    _set_pipeline_stage(progress, "load_resume")
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    _set_pipeline_stage(progress, "load_job")
    job = await db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job description not found")

    _validate_ai_sources(resume, job)
    language = get_content_language()

    # Extract keywords from job description; the cache lets the ATS score be
    # recalculated from the builder later.
    _set_pipeline_stage(progress, "extract_job_keywords")
    logger.info("Tailoring job=%s stage=extract_job_keywords started", job_id)
    job_keywords = await extract_job_keywords(job["content"])
    language = _offer_content_language(job_keywords, language)
    logger.info("Tailoring job=%s stage=extract_job_keywords completed", job_id)
    # The refreshed job carries the extracted company/role for the tracker card.
    job = (
        await _cache_job_keywords(
            job_id, _hash_job_content(job["content"]), job_keywords
        )
        or job
    )

    effective_prompt_id = prompt_id or _get_default_prompt_id()
    original_resume_data = _get_original_resume_data(resume)
    response_warnings: list[str] = []
    allow_appended_rows = False
    verified_queue_answers = [
        answer
        for answer in heavy_answers or []
        if answer.get("level") in {"used", "basic"} and answer.get("keyword")
    ]

    if requires_interview(effective_prompt_id):
        if not original_resume_data:
            raise HTTPException(
                status_code=409,
                detail="Heavy tailoring requires a structured master CV",
            )
        if uses_direct_writer(effective_prompt_id) and not heavy_plus_analysis:
            raise HTTPException(
                status_code=409,
                detail="This mode requires its prepared offer and resume analysis",
            )
        prepared_questions = (heavy_plus_analysis or {}).get("interview_questions")
        if isinstance(prepared_questions, list) and prepared_questions:
            valid = valid_interview_answers(
                original_resume_data, prepared_questions, heavy_answers or []
            )
        else:
            valid = effective_prompt_id != "ronaldinho" or valid_ronaldinho_answers(
                original_resume_data, heavy_answers or []
            )
        if not valid:
            raise HTTPException(
                status_code=409,
                detail="This interview item has invalid answers for its prepared questions",
            )

    # Heavy+ receives the original profile and selected interview answers as
    # separate evidence. Do not merge the app's saved keyword pool into it.
    if original_resume_data and not uses_direct_writer(effective_prompt_id):
        original_resume_data = source_with_confirmed_skills(
            original_resume_data,
            [*(resume.get("confirmed_skills") or []), *(heavy_answers or [])],
            language,
        )
        original_resume_data = apply_confirmed_candidate_facts(
            original_resume_data, heavy_answers or [], language
        )

    if original_resume_data and effective_prompt_id == "heavy_plus":
        improved_data = await rewrite_heavy_plus(
            original_resume_data,
            job["content"],
            heavy_plus_analysis or {},
            heavy_answers or [],
            language,
            max_pages,
            progress=progress,
        )
        job = (
            await _cache_job_keywords(
                job_id, _hash_job_content(job["content"]), job_keywords
            )
            or job
        )
    elif original_resume_data and effective_prompt_id == "ronaldinho":
        improved_data = await rewrite_ronaldinho(
            original_resume_data,
            job["content"],
            heavy_plus_analysis or {},
            heavy_answers or [],
            language,
            max_pages,
            progress=progress,
        )
        job = (
            await _cache_job_keywords(
                job_id, _hash_job_content(job["content"]), job_keywords
            )
            or job
        )
    elif original_resume_data and effective_prompt_id == "heavy":
        improved_data = await rewrite_heavy(
            original_resume_data,
            job["content"],
            job_keywords,
            language,
            strength=heavy_strength,
            target_pages=max_pages,
            answers=verified_queue_answers,
            progress=progress,
            warnings=response_warnings,
        )
        job = (
            await _cache_job_keywords(
                job_id, _hash_job_content(job["content"]), job_keywords
            )
            or job
        )
        allow_appended_rows = True
    elif original_resume_data:
        _set_pipeline_stage(progress, "plan_skill_targets")
        logger.info("Tailoring job=%s stage=plan_skill_targets started", job_id)
        skill_targets = await _plan_skill_targets(
            original_resume_data=original_resume_data,
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=effective_prompt_id,
            response_warnings=response_warnings,
            job_id=job_id,
        )
        logger.info(
            "Tailoring job=%s stage=plan_skill_targets completed targets=%d warnings=%d",
            job_id,
            len(skill_targets),
            len(response_warnings),
        )
        _set_pipeline_stage(progress, "generate_resume_diffs")
        logger.info("Tailoring job=%s stage=generate_resume_diffs started", job_id)
        diff_result = await generate_resume_diffs(
            original_resume=resume["content"],
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=effective_prompt_id,
            original_resume_data=original_resume_data,
            skill_targets=skill_targets,
        )
        logger.info(
            "Tailoring job=%s stage=generate_resume_diffs completed changes=%d",
            job_id,
            len(diff_result.changes),
        )

        _set_pipeline_stage(progress, "apply_resume_diffs")
        logger.info("Tailoring job=%s stage=apply_resume_diffs started", job_id)
        improved_data, applied_changes, rejected_changes = apply_diffs(
            original=original_resume_data,
            changes=(
                [
                    change
                    for change in diff_result.changes
                    if change.action != "add_skill"
                ]
                if is_heavy_prompt(effective_prompt_id)
                else diff_result.changes
            ),
            allowed_skill_targets=skill_targets,
            allow_bullet_reorder=is_heavy_prompt(effective_prompt_id),
            allow_work_title_rewrite=True,
            require_skill_evidence=is_heavy_prompt(effective_prompt_id),
        )
        logger.info(
            "Tailoring job=%s stage=apply_resume_diffs completed applied=%d rejected=%d",
            job_id,
            len(applied_changes),
            len(rejected_changes),
        )
        if is_heavy_prompt(effective_prompt_id):
            _set_pipeline_stage(progress, "complete_heavy_rewrite")
            logger.info("Tailoring job=%s stage=complete_heavy_rewrite started", job_id)
            (
                improved_data,
                applied_changes,
                rejected_changes,
            ) = await _complete_heavy_rewrite(
                original_data=original_resume_data,
                improved_data=improved_data,
                applied_changes=applied_changes,
                rejected_changes=rejected_changes,
                job_description=job["content"],
                job_keywords=job_keywords,
                language=language,
                response_warnings=response_warnings,
                skill_targets=skill_targets,
                progress=progress,
            )
            logger.info(
                "Tailoring job=%s stage=complete_heavy_rewrite completed", job_id
            )
            (
                improved_data,
                evidence_applied,
                evidence_rejected,
            ) = complete_heavy_skill_evidence(
                improved_data,
                skill_targets,
                condensed_entries={
                    change.path
                    for change in applied_changes
                    if change.action == "condense"
                },
            )
            applied_changes.extend(evidence_applied)
            rejected_changes.extend(evidence_rejected)
        allow_appended_rows = any(
            change.action == "append" for change in applied_changes
        )

        _set_pipeline_stage(progress, "verify_resume_diffs")
        diff_warnings = verify_diff_result(
            original=original_resume_data,
            result=improved_data,
            applied_changes=applied_changes,
            job_keywords=job_keywords,
            allow_work_title_rewrite=True,
        )
        response_warnings.extend(diff_warnings)

        if rejected_changes:
            response_warnings.append(
                f"{len(rejected_changes)} change(s) rejected during verification"
            )

        logger.info(
            "Diff-based improve: %d applied, %d rejected, %d warnings",
            len(applied_changes),
            len(rejected_changes),
            len(diff_warnings),
        )
    else:
        # Fallback to full-output mode when no structured data available
        _set_pipeline_stage(progress, "generate_resume")
        improved_data = await improve_resume(
            original_resume=resume["content"],
            job_description=job["content"],
            job_keywords=job_keywords,
            language=language,
            prompt_id=effective_prompt_id,
            original_resume_data=original_resume_data,
        )

    # Direct-writer modes only validate the app schema after generation.
    # The other pipelines retain their existing content-preservation helpers.
    if not uses_direct_writer(effective_prompt_id):
        _set_pipeline_stage(progress, "preserve_source_fields")
        improved_data, preserve_warnings = _preserve_personal_info(
            original_resume_data,
            improved_data,
            allow_headline_rewrite=is_heavy_prompt(effective_prompt_id),
        )
        response_warnings.extend(preserve_warnings)

    if not requires_interview(effective_prompt_id):
        improved_data = _restore_original_dates(original_resume_data, improved_data)
        original_markdown = _get_original_markdown(resume)
        if original_markdown:
            improved_data = restore_dates_from_markdown(
                improved_data, original_markdown
            )
    if not uses_direct_writer(effective_prompt_id):
        improved_data = _preserve_original_skills(
            original_resume_data,
            improved_data,
            preserve_technical_skills=not is_heavy_prompt(effective_prompt_id),
        )
        improved_data = _protect_custom_sections(original_resume_data, improved_data)

    # Multi-pass refinement: keyword injection, AI phrase removal, alignment validation
    refinement_stats: RefinementStats | None = None
    refinement_result = None
    refinement_attempted = False
    refinement_successful = False
    master_data = None
    try:
        if not uses_direct_writer(effective_prompt_id):
            _set_pipeline_stage(progress, "refine_resume")
            master_data = await _grounding_master_data(resume)
        if master_data and not is_heavy_prompt(effective_prompt_id):
            initial_match = calculate_keyword_match(improved_data, job_keywords)
            refinement_attempted = True
            refinement_result = await refine_resume(
                initial_tailored=improved_data,
                master_resume=master_data,
                job_description=job["content"],
                job_keywords=job_keywords,
                config=RefinementConfig(
                    enable_master_alignment_check=not is_heavy_prompt(
                        effective_prompt_id
                    )
                ),
            )
            improved_data = refinement_result.refined_data
            refinement_stats = refinement_result.to_stats(initial_match)
            refinement_successful = True
            logger.info(
                "Refinement completed: %d passes, %d AI phrases removed",
                refinement_result.passes_completed,
                len(refinement_result.ai_phrases_removed),
            )
    except (
        DatabaseBusyError,
        AIOperationDeadlineExceeded,
        PromptSizeError,
        ResumeCreationLimitError,
    ):
        raise
    except Exception as e:
        logger.warning("Refinement failed, using unrefined result: %s", e)
        if refinement_attempted:
            response_warnings.append(REFINEMENT_FAILED_WARNING)

    if not requires_interview(effective_prompt_id):
        improved_data, _writing = await _run_tailor_writing_loop(
            improved_data, language, effective_prompt_id, progress=progress
        )

    _set_pipeline_stage(progress, "finalize_resume")
    if original_resume_data and not uses_direct_writer(effective_prompt_id):
        improved_data = finalize_ai_resume(
            original_resume_data,
            improved_data,
            allow_review_claims=is_heavy_prompt(effective_prompt_id),
            allow_appended_rows=allow_appended_rows,
            allow_restructured_rows=is_heavy_prompt(effective_prompt_id),
            allow_novel_claims=effective_prompt_id == "heavy_plus",
            allow_skill_rewrite=is_heavy_prompt(effective_prompt_id),
            allow_headline_rewrite=is_heavy_prompt(effective_prompt_id),
            allow_cross_section_summary_facts=is_heavy_prompt(effective_prompt_id),
            allow_translated_titles=True,
            target_language=language,
        )
        response_warnings.extend(
            grounding_review_warnings(original_resume_data, improved_data)
        )
        if refinement_stats is not None and refinement_result is not None:
            refinement_stats = _finalized_refinement_stats(
                refinement_stats,
                refinement_result.keywords_applied,
                improved_data,
                job_keywords,
            )

    if not uses_direct_writer(effective_prompt_id):
        improved_data = _set_tailored_headline(
            improved_data, effective_prompt_id, job_keywords
        )

    # Apply page fitting when a page limit was supplied. Ronaldinho is a direct
    # writer, but its generated content still needs the same measured page cap.
    if (
        max_pages is not None
        and original_resume_data
        and (
            not uses_direct_writer(effective_prompt_id)
            or effective_prompt_id == "ronaldinho"
        )
    ):
        _set_pipeline_stage(progress, "fit_resume_pages")
        saved_settings = resume.get("template_settings") or {}
        if not isinstance(saved_settings, dict):
            saved_settings = {}
        margins = saved_settings.get("margins") or {}
        spacing = saved_settings.get("spacing") or {}
        font_size = saved_settings.get("fontSize") or {}
        if not isinstance(margins, dict):
            margins = {}
        if not isinstance(spacing, dict):
            spacing = {}
        if not isinstance(font_size, dict):
            font_size = {}
        page_fit = PageFitSettings.model_validate(
            {
                "template": saved_settings.get("template", "harvard-classic"),
                "pageSize": saved_settings.get("pageSize", "A4"),
                "marginTop": margins.get("top", 15),
                "marginBottom": margins.get("bottom", 15),
                "marginLeft": margins.get("left", 15),
                "marginRight": margins.get("right", 15),
                "sectionSpacing": spacing.get("section", 3),
                "itemSpacing": spacing.get("item", 2),
                "lineHeight": spacing.get("lineHeight", 3),
                "fontSize": font_size.get("base", 3),
                "headerScale": font_size.get("headerScale", 3),
                "headerFont": font_size.get("headerFont", "serif"),
                "bodyFont": font_size.get("bodyFont", "sans-serif"),
                "compactMode": saved_settings.get("compactMode", False),
                "showContactIcons": saved_settings.get("showContactIcons", False),
                "accentColor": saved_settings.get("accentColor", "blue"),
                "backgroundTheme": saved_settings.get("backgroundTheme"),
                "lang": language,
            }
        )
        fitted = await run_bullet_selection(
            source_data=improved_data,
            job_description=job["content"],
            job_keywords=job_keywords,
            max_per_entry=None,
            page_fit=page_fit,
            max_pages=max_pages,
        )
        improved_data = fitted.data
        response_warnings.extend(fitted.warnings)
        if fitted.summary.page_fit == "over":
            response_warnings.append(PAGE_FIT_FINAL_OVER_WARNING)

    if effective_prompt_id == "heavy":
        trace_heavy_decision(
            "heavy_final",
            resume=improved_data,
            **heavy_writing_diagnostics(improved_data, language),
            **assess_heavy(improved_data, job_keywords),
        )

    _set_pipeline_stage(progress, "calculate_diff")
    improved_text = json.dumps(improved_data, indent=2)

    diff_summary, detailed_changes, diff_error = _calculate_diff_from_resume(
        resume,
        improved_data,
    )
    if diff_error:
        response_warnings.append(DIFF_UNAVAILABLE_WARNING)

    improvements = generate_improvements(job_keywords, language=get_content_language())

    _set_pipeline_stage(progress, "generate_auxiliary_messages")
    (
        cover_letter,
        outreach_message,
        title,
        interview_prep,
        aux_warnings,
    ) = await _generate_auxiliary_messages(
        improved_data,
        job["content"],
        language,
        False,
        False,
        False,
    )
    response_warnings.extend(aux_warnings)

    # Stored as the builder's last ATS score, as at preview confirmation.
    ats_record: dict[str, Any] | None = None
    try:
        _set_pipeline_stage(progress, "calculate_ats_score")
        ats_record = _score_tailored_data(
            improved_data,
            job_keywords,
            await _grounding_master_data(resume) or improved_data,
        )
    except Exception:
        logger.warning("ATS score at tailoring failed", exc_info=True)

    request_id = str(uuid4())
    _set_pipeline_stage(progress, "save_tailored_resume")
    tailored_template_settings = copy.deepcopy(resume.get("template_settings"))
    tailored_resume = await db.create_tailored_resume(
        request_id=request_id,
        original_resume_id=resume_id,
        job_id=job_id,
        resume_fields={
            "content": improved_text,
            "content_type": "json",
            "filename": f"tailored_{resume.get('filename', 'resume')}",
            "is_master": False,
            "parent_id": resume_id,
            "prompt_id": effective_prompt_id,
            "processed_data": improved_data,
            "processing_status": "ready",
            "cover_letter": cover_letter,
            "outreach_message": outreach_message,
            "interview_prep": _serialize_interview_prep(interview_prep),
            "title": title,
            "template_settings": tailored_template_settings,
        },
        improvements=improvements,
        ats_score=ats_record,
    )

    ats_score = _build_ats_score(
        improved_data,
        job_keywords,
        refinement_result,
        refinement_successful,
    )

    extra_meta = {
        "title": title,
        "cover_letter": cover_letter,
        "outreach_message": outreach_message,
        "interview_prep": interview_prep,
        "diff_summary": diff_summary,
        "detailed_changes": detailed_changes,
        "refinement_stats": refinement_stats,
        "ats_score": ats_score,
        "response_warnings": response_warnings,
        "refinement_attempted": refinement_attempted,
        "refinement_successful": refinement_successful,
        "improved_text": improved_text,
        "original_content": resume.get("content", ""),
    }

    _set_pipeline_stage(progress, "complete")
    return tailored_resume, improved_data, improvements, request_id, extra_meta


@router.post("/improve", response_model=ImproveResumeResponse)
async def improve_resume_endpoint(
    request: ImproveResumeRequest,
) -> ImproveResumeResponse:
    """Improve/tailor a resume for a specific job description.

    Uses LLM to analyze the job and generate an optimized resume version
    with improvement suggestions. Also generates cover letter and outreach
    message if enabled in feature configuration.
    Persists the tailored resume and returns a non-null resume_id.
    """
    billing_user_id = current_tenant_id() or "local"
    billing_operation_id = request.progress_id or str(uuid4())
    try:
        await reserve_match(db, billing_user_id, billing_operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    billing_success = False
    try:
        await db.ensure_resume_creation_available()
        (
            tailored_resume,
            improved_data,
            improvements,
            request_id,
            extra_meta,
        ) = await execute_tailoring_pipeline(
            resume_id=request.resume_id,
            job_id=request.job_id,
            prompt_id=request.prompt_id,
            progress_id=billing_operation_id,
        )

        response = ImproveResumeResponse(
            request_id=request_id,
            data=ImproveResumeData(
                request_id=request_id,
                resume_id=tailored_resume["resume_id"],
                job_id=request.job_id,
                resume_preview=ResumeData.model_validate(improved_data),
                improvements=[
                    {
                        "suggestion": imp["suggestion"],
                        "lineNumber": imp.get("lineNumber"),
                    }
                    for imp in improvements
                ],
                markdownOriginal=extra_meta.get("original_content", ""),
                markdownImproved=extra_meta.get("improved_text", ""),
                cover_letter=extra_meta.get("cover_letter"),
                outreach_message=extra_meta.get("outreach_message"),
                interview_prep=extra_meta.get("interview_prep"),
                diff_summary=extra_meta.get("diff_summary"),
                detailed_changes=extra_meta.get("detailed_changes"),
                refinement_stats=extra_meta.get("refinement_stats"),
                ats_score=extra_meta.get("ats_score"),
                warnings=extra_meta.get("response_warnings", []),
                refinement_attempted=extra_meta.get("refinement_attempted", False),
                refinement_successful=extra_meta.get("refinement_successful", False),
            ),
        )
        billing_success = True
        return response

    except (
        DatabaseBusyError,
        AIOperationDeadlineExceeded,
        PromptSizeError,
        ResumeCreationLimitError,
    ):
        raise
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Resume improvement failed: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to improve resume. Please try again.",
        )
    finally:
        await settle_match(
            db,
            billing_user_id,
            billing_operation_id,
            success=billing_success,
        )
        finish_model_usage(
            billing_operation_id,
            status="completed" if billing_success else "failed",
        )


@router.patch("/{resume_id}", response_model=ResumeFetchResponse)
async def update_resume_endpoint(
    resume_id: str, resume_data: ResumeData
) -> ResumeFetchResponse:
    """Update a resume with new structured data."""
    existing = await db.get_resume(resume_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Resume not found")

    updated_data = resume_data.model_dump()
    updated_content = json.dumps(updated_data, indent=2)

    updated = await db.update_resume(
        resume_id,
        {
            "content": updated_content,
            "content_type": "json",
            "processed_data": updated_data,
            "processing_status": "ready",
        },
    )

    if not updated:
        raise HTTPException(status_code=500, detail="Failed to update resume")

    raw_resume = RawResume(
        id=None,
        content=updated["content"],
        content_type=updated["content_type"],
        created_at=updated["created_at"],
        processing_status=updated.get("processing_status", "pending"),
    )

    processed_resume = (
        ResumeData.model_validate(updated.get("processed_data"))
        if updated.get("processed_data")
        else None
    )

    return ResumeFetchResponse(
        request_id=str(uuid4()),
        data=ResumeFetchData(
            resume_id=resume_id,
            raw_resume=raw_resume,
            processed_resume=processed_resume,
            cover_letter=updated.get("cover_letter"),
            outreach_message=updated.get("outreach_message"),
            interview_prep=_parse_interview_prep(
                updated.get("interview_prep"),
                resume_id=resume_id,
            ),
            parent_id=updated.get("parent_id"),
            prompt_id=updated.get("prompt_id"),
            title=updated.get("title"),
            is_master=updated.get("is_master", False),
            is_default_master=updated.get("is_default_master", False),
            template_settings=updated.get("template_settings"),
        ),
    )


@router.get("/{resume_id}/pdf")
async def download_resume_pdf(
    resume_id: str,
    request: Request,
    template: ResumeTemplate = Query("harvard-classic"),
    pageSize: str = Query("A4", pattern="^(A4|LETTER)$"),
    marginTop: int = Query(15, ge=5, le=25),
    marginBottom: int = Query(15, ge=5, le=25),
    marginLeft: int = Query(15, ge=5, le=25),
    marginRight: int = Query(15, ge=5, le=25),
    sectionSpacing: int = Query(3, ge=1, le=5),
    itemSpacing: int = Query(2, ge=1, le=5),
    lineHeight: int = Query(3, ge=1, le=5),
    fontSize: int = Query(3, ge=1, le=5),
    headerScale: int = Query(3, ge=1, le=5),
    headerFont: str = Query("serif", pattern="^(serif|sans-serif|mono)$"),
    bodyFont: str = Query("sans-serif", pattern="^(serif|sans-serif|mono)$"),
    compactMode: bool = Query(False),
    showContactIcons: bool = Query(False),
    accentColor: str | None = Query(None, pattern="^(blue|green|orange|red)$"),
    backgroundTheme: BackgroundTheme | None = Query(None),
    lang: str | None = Query(None, pattern="^[a-z]{2}(-[A-Z]{2})?$"),
) -> Response:
    """Generate a PDF for a resume using headless Chromium.

    Accepts template settings for customization:
    - template: one of the 20 current A4 CV layouts
    - pageSize: A4 or LETTER
    - marginTop/Bottom/Left/Right: page margins in mm (5-25)
    - sectionSpacing: gap between sections (1-5)
    - itemSpacing: gap between items (1-5)
    - lineHeight: text line height (1-5)
    - fontSize: base font size (1-5)
    - headerScale: header size scale (1-5)
    - headerFont: serif, sans-serif, or mono
    - bodyFont: serif, sans-serif, or mono
    - compactMode: enable tighter spacing
    - showContactIcons: show icons in contact info
    - lang: locale used for print page translations
    """
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    if not _has_renderable_resume_data(resume):
        # The print page has nothing to render (the AI parse failed or has not
        # run). Say so now instead of waiting out the render deadline.
        raise HTTPException(status_code=409, detail=UNPARSED_RESUME_PDF_DETAIL)

    saved_accent_color = (resume.get("template_settings") or {}).get("accentColor")
    if saved_accent_color not in {"blue", "green", "orange", "red"}:
        saved_accent_color = "blue"

    # Validated and URL-encoded the same way as the page-fit and ATS renders.
    fit = PageFitSettings(
        template=template,
        pageSize=pageSize,
        marginTop=marginTop,
        marginBottom=marginBottom,
        marginLeft=marginLeft,
        marginRight=marginRight,
        sectionSpacing=sectionSpacing,
        itemSpacing=itemSpacing,
        lineHeight=lineHeight,
        fontSize=fontSize,
        headerScale=headerScale,
        headerFont=headerFont,
        bodyFont=bodyFont,
        compactMode=compactMode,
        showContactIcons=showContactIcons,
        accentColor=accentColor or saved_accent_color,
        backgroundTheme=backgroundTheme,
        lang=lang,
    )
    processed = _get_original_resume_data(resume)
    if not isinstance(processed, dict):
        raise HTTPException(status_code=409, detail=UNPARSED_RESUME_PDF_DETAIL)
    _, link_issues = prepare_pdf_resume(processed)
    if link_issues:
        raise HTTPException(
            status_code=409,
            detail="Check the malformed profile link in: " + ", ".join(link_issues),
        )
    url = resume_print_url(resume_id, fit)

    # Use the exact margins provided; compact mode only affects spacing.
    pdf_margins = {
        "top": marginTop,
        "right": marginRight,
        "bottom": marginBottom,
        "left": marginLeft,
    }

    # Render PDF with margins applied to every page
    try:
        session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        pdf_bytes = await render_resume_pdf(
            url,
            pageSize,
            margins=pdf_margins,
            session_cookie=session_cookie,
        )
    except PDFRenderError as e:
        raise HTTPException(status_code=503, detail=str(e))

    if len(pdf_bytes) > MAX_RESUME_PDF_BYTES:
        logger.info(
            "Resume PDF exceeds the 2 MB upload limit for %s (%d bytes)",
            resume_id,
            len(pdf_bytes),
        )
        raise HTTPException(
            status_code=413,
            detail=(
                "The generated CV exceeds the 2 MB file limit. "
                "Reduce its content or remove the photo, then try again."
            ),
        )

    headers = {"Content-Disposition": f'attachment; filename="resume_{resume_id}.pdf"'}
    if (resume.get("template_settings") or {}).get("photo"):
        headers["X-CVKA-Review-Warnings"] = (
            "Review the photo before sharing this resume"
        )
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)


@router.delete("/{resume_id}")
async def delete_resume(resume_id: str) -> dict:
    """Delete a resume by ID."""
    if not await db.delete_resume(resume_id):
        raise HTTPException(status_code=404, detail="Resume not found")

    return {"message": "Resume deleted successfully"}


@router.post(
    "/{resume_id}/retry-processing",
    response_model=ResumeUploadResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def retry_processing(resume_id: str) -> ResumeUploadResponse:
    """Retry AI processing for a failed or stuck resume.

    Re-runs parse_resume_to_json() on the stored markdown content.
    Works for failed/in-progress resumes and legacy ``ready`` records whose
    structured data is empty due to an earlier parser false positive.
    """
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    status = resume.get("processing_status")
    can_retry_legacy_empty_ready = (
        status == "ready"
        and not has_meaningful_resume_content(resume.get("processed_data") or {})
    )
    if status not in ("failed", "processing") and not can_retry_legacy_empty_ready:
        raise HTTPException(
            status_code=400,
            detail="Only failed, processing, or empty legacy resumes can be retried.",
        )

    markdown_content = resume.get("content", "")
    if not markdown_content:
        raise HTTPException(
            status_code=400,
            detail="Resume has no stored content to re-process.",
        )

    require_source_size(markdown_content)
    allow_ready_at = resume.get("updated_at") if can_retry_legacy_empty_ready else None
    try:
        processing_token = await _claim_processing(
            resume_id,
            allow_ready_at=allow_ready_at,
        )
    except ResumeNotFoundError as e:
        raise HTTPException(
            status_code=404, detail="Resume was deleted during retry."
        ) from e
    if processing_token is None:
        raise HTTPException(
            status_code=409,
            detail="Resume processing was superseded by a newer attempt.",
        )

    try:
        try:
            processed_data = await parse_resume_to_json(markdown_content)
        except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
            raise
        except Exception as e:
            logger.warning(f"Retry processing failed for resume {resume_id}: {e}")
            outcome = await db.finish_resume_processing(
                resume_id,
                processing_token,
                processing_status="failed",
            )
            _require_processing_commit(
                outcome,
                deleted_detail="Resume was deleted during retry.",
            )
            return ResumeUploadResponse(
                message="Retry processing failed",
                request_id=str(uuid4()),
                resume_id=resume_id,
                processing_status="failed",
                is_master=resume.get("is_master", False),
                is_default_master=resume.get("is_default_master", False),
            )
        else:
            outcome = await db.finish_resume_processing(
                resume_id,
                processing_token,
                processing_status="ready",
                processed_data=processed_data,
            )
            _require_processing_commit(
                outcome,
                deleted_detail="Resume was deleted during retry.",
            )
            return ResumeUploadResponse(
                message="Resume processing succeeded on retry",
                request_id=str(uuid4()),
                resume_id=resume_id,
                processing_status="ready",
                is_master=resume.get("is_master", False),
                is_default_master=resume.get("is_default_master", False),
            )
    except (
        asyncio.CancelledError,
        AIOperationDeadlineExceeded,
        PromptSizeError,
        DatabaseBusyError,
    ):
        await _finish_cancelled_processing(resume_id, processing_token)
        raise


@router.patch("/{resume_id}/cover-letter")
async def update_cover_letter(
    resume_id: str, request: UpdateCoverLetterRequest
) -> dict:
    """Update the cover letter for a resume."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    await db.update_resume(resume_id, {"cover_letter": request.content})
    return {"message": "Cover letter updated successfully"}


@router.patch("/{resume_id}/outreach-message")
async def update_outreach_message(
    resume_id: str, request: UpdateOutreachMessageRequest
) -> dict:
    """Update the outreach message for a resume."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    await db.update_resume(resume_id, {"outreach_message": request.content})
    return {"message": "Outreach message updated successfully"}


@router.patch("/{resume_id}/title")
async def update_title(resume_id: str, request: UpdateTitleRequest) -> dict:
    """Update the title for a resume."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    title = request.title.strip()[:80]
    await db.update_resume(resume_id, {"title": title})
    return {"message": "Title updated successfully"}


@router.patch("/{resume_id}/template-settings", response_model=TemplateSettings)
async def update_template_settings(
    resume_id: str, settings: TemplateSettings
) -> TemplateSettings:
    """Save the resume's formatting (template, margins, fonts...) chosen in the builder.

    Returns the stored settings: unchanged when this save is older than them.
    """
    try:
        stored = await db.save_template_settings(resume_id, settings.model_dump())
    except ResumeNotFoundError:
        raise HTTPException(status_code=404, detail="Resume not found")
    return TemplateSettings.model_validate(stored)


@router.post("/{resume_id}/default", response_model=SetDefaultMasterResponse)
async def set_default_master_resume(resume_id: str) -> SetDefaultMasterResponse:
    """Make a master resume the default tailoring source."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    if not resume.get("is_master", False):
        raise HTTPException(
            status_code=400, detail="Only master resumes can be set as default."
        )
    if not await db.set_default_master_resume(resume_id):
        # Only a master deleted since the pre-check gets here: no code path clears
        # is_master on an existing row, so 404 is the right answer.
        raise HTTPException(status_code=404, detail="Resume not found")
    return SetDefaultMasterResponse(resume_id=resume_id, is_default_master=True)


_MAX_TITLE_LENGTH = 80
_COPY_SUFFIX = " (Copy)"


def _copy_title(resume: dict[str, Any]) -> str:
    """Title for a duplicated resume, capped at the 80 chars the title endpoint allows."""
    base = (resume.get("title") or resume.get("filename") or "Resume").strip()
    base = base[: _MAX_TITLE_LENGTH - len(_COPY_SUFFIX)].rstrip()
    return f"{base}{_COPY_SUFFIX}"


@router.post(
    "/{resume_id}/duplicate", response_model=DuplicateResumeResponse, status_code=201
)
async def duplicate_resume(resume_id: str) -> DuplicateResumeResponse:
    """Copy a ready resume. A master copy becomes a non-default master."""
    source = await db.get_resume(resume_id)
    if not source:
        raise HTTPException(status_code=404, detail="Resume not found")
    if source.get("processing_status") != "ready":
        raise HTTPException(
            status_code=409, detail="Only ready resumes can be duplicated."
        )

    fields: dict[str, Any] = {
        "content": source["content"],
        "content_type": source.get("content_type", "md"),
        "filename": source.get("filename"),
        "processed_data": copy.deepcopy(source.get("processed_data")),
        "original_markdown": source.get("original_markdown"),
        "cover_letter": source.get("cover_letter"),
        "outreach_message": source.get("outreach_message"),
        "interview_prep": source.get("interview_prep"),
        "prompt_id": source.get("prompt_id"),
        "processing_status": "ready",
        "title": _copy_title(source),
        "template_settings": copy.deepcopy(source.get("template_settings")),
    }
    try:
        if source.get("is_master", False):
            duplicate = await db.create_resume_atomic_master(
                **fields, take_over_stuck_default=False
            )
        else:
            fields.update(is_master=False, parent_id=source.get("parent_id"))
            # A tailored copy keeps the original's job link so JD features work on it.
            link = await db.get_improvement_by_tailored_resume(resume_id)
            if link is None:
                duplicate = await db.create_resume(**fields)
            else:
                duplicate = await db.create_tailored_resume(
                    request_id=str(uuid4()),
                    original_resume_id=link["original_resume_id"],
                    job_id=link["job_id"],
                    resume_fields=fields,
                    improvements=link["improvements"],
                )
    except MasterResumeLimitError as e:
        logger.info("Duplicate rejected: %s", e)
        raise HTTPException(status_code=409, detail=MASTER_LIMIT_DETAIL) from e
    except (DatabaseBusyError, ResumeCreationLimitError):
        raise
    except Exception as e:
        logger.error("Failed to duplicate resume %s: %s", resume_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to duplicate resume. Please try again."
        ) from e

    return DuplicateResumeResponse(
        resume_id=duplicate["resume_id"],
        title=duplicate["title"],
        is_master=duplicate.get("is_master", False),
        is_default_master=duplicate.get("is_default_master", False),
        parent_id=duplicate.get("parent_id"),
    )


@router.post(
    "/{resume_id}/generate-cover-letter",
    response_model=GenerateContentResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def generate_cover_letter_endpoint(resume_id: str) -> GenerateContentResponse:
    """Generate a cover letter on-demand for an existing tailored resume.

    This endpoint allows users to generate a cover letter after a resume has been
    tailored, without needing to re-tailor the entire resume. It requires:
    - The resume must be a tailored resume (has parent_id)
    - The resume must have an associated job context in the improvements table
    """
    # Get the resume
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    # Check if it's a tailored resume (has parent_id)
    if not resume.get("parent_id"):
        raise HTTPException(
            status_code=400,
            detail="Cover letter can only be generated for tailored resumes. "
            "Please tailor this resume to a job description first.",
        )

    # Get improvement record to find the job_id
    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    if not improvement:
        raise HTTPException(
            status_code=400,
            detail="No job context found for this resume. "
            "The resume may have been created before job tracking was implemented.",
        )

    # Get the job description
    job = await db.get_job(improvement["job_id"])
    if not job:
        raise HTTPException(
            status_code=404,
            detail="The associated job description was not found.",
        )

    # Get resume data
    resume_data = resume.get("processed_data")
    if not resume_data:
        raise HTTPException(
            status_code=400,
            detail="Resume has no processed data. Please re-upload the resume.",
        )

    # Get language setting
    _validate_ai_sources(resume, job)
    language = get_content_language()

    # Generate cover letter
    try:
        cover_letter_content = await generate_cover_letter(
            resume_data, job["content"], language
        )
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error(f"Cover letter generation failed: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate cover letter. Please try again.",
        )

    # Save to resume record
    await db.update_resume(resume_id, {"cover_letter": cover_letter_content})

    return GenerateContentResponse(
        content=cover_letter_content,
        message="Cover letter generated successfully",
    )


@router.post(
    "/{resume_id}/generate-outreach",
    response_model=GenerateContentResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def generate_outreach_endpoint(resume_id: str) -> GenerateContentResponse:
    """Generate an outreach message on-demand for an existing tailored resume.

    This endpoint allows users to generate a cold outreach message after a resume
    has been tailored. It requires:
    - The resume must be a tailored resume (has parent_id)
    - The resume must have an associated job context in the improvements table
    """
    # Get the resume
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    # Check if it's a tailored resume (has parent_id)
    if not resume.get("parent_id"):
        raise HTTPException(
            status_code=400,
            detail="Outreach message can only be generated for tailored resumes. "
            "Please tailor this resume to a job description first.",
        )

    # Get improvement record to find the job_id
    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    if not improvement:
        raise HTTPException(
            status_code=400,
            detail="No job context found for this resume. "
            "The resume may have been created before job tracking was implemented.",
        )

    # Get the job description
    job = await db.get_job(improvement["job_id"])
    if not job:
        raise HTTPException(
            status_code=404,
            detail="The associated job description was not found.",
        )

    # Get resume data
    resume_data = resume.get("processed_data")
    if not resume_data:
        raise HTTPException(
            status_code=400,
            detail="Resume has no processed data. Please re-upload the resume.",
        )

    # Get language setting
    _validate_ai_sources(resume, job)
    language = get_content_language()

    # Generate outreach message
    try:
        outreach_content = await generate_outreach_message(
            resume_data, job["content"], language
        )
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.error(f"Outreach message generation failed: {e}")
        raise HTTPException(
            status_code=500,
            detail="Failed to generate outreach message. Please try again.",
        )

    # Save to resume record
    await db.update_resume(resume_id, {"outreach_message": outreach_content})

    return GenerateContentResponse(
        content=outreach_content,
        message="Outreach message generated successfully",
    )


@router.post(
    "/{resume_id}/generate-interview-prep",
    response_model=GenerateInterviewPrepResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def generate_interview_prep_endpoint(
    resume_id: str,
) -> GenerateInterviewPrepResponse:
    """Generate interview preparation on-demand for an existing tailored resume."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    if not resume.get("parent_id"):
        raise HTTPException(
            status_code=400,
            detail="Interview preparation can only be generated for tailored resumes. "
            "Please tailor this resume to a job description first.",
        )

    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    if not improvement:
        raise HTTPException(
            status_code=400,
            detail="No job context found for this resume. "
            "The resume may have been created before job tracking was implemented.",
        )

    job = await db.get_job(improvement["job_id"])
    if not job:
        raise HTTPException(
            status_code=404,
            detail="The associated job description was not found.",
        )

    resume_data = resume.get("processed_data")
    if not resume_data:
        raise HTTPException(
            status_code=400,
            detail="Resume has no processed data. Please re-upload the resume.",
        )

    _validate_ai_sources(resume, job)
    language = get_content_language()

    try:
        forced = improvement.get("forced_keywords") or []
        interview_prep = await generate_interview_prep(
            resume_data,
            job["content"],
            language,
            **({"forced_keywords": forced} if forced else {}),
        )
    except (DatabaseBusyError, AIOperationDeadlineExceeded, PromptSizeError):
        raise
    except Exception as e:
        logger.exception("Interview preparation generation failed: %s", e)
        raise HTTPException(
            status_code=500,
            detail="Failed to generate interview preparation. Please try again.",
        )

    await db.update_resume(
        resume_id,
        {"interview_prep": _serialize_interview_prep(interview_prep)},
    )

    return GenerateInterviewPrepResponse(
        interview_prep=interview_prep,
        message="Interview preparation generated successfully",
    )


def _cached_job_keywords(job: dict[str, Any]) -> dict[str, Any] | None:
    """Job keywords cached at tailoring time, or None when missing or stale."""
    keywords = job.get("job_keywords")
    if not keywords or job.get("job_keywords_hash") != _hash_job_content(
        job.get("content", "")
    ):
        return None
    return keywords


def _scorable_job_keywords(job: dict[str, Any]) -> dict[str, Any] | None:
    """Cached job keywords with at least one term to score against, else None.

    Extraction can return empty lists; such a dict is truthy but scores 0%.
    """
    keywords = _cached_job_keywords(job)
    if keywords and any(term.strip() for term in job_keyword_terms(keywords)):
        return keywords
    return None


def _score_tailored_data(
    tailored_data: dict[str, Any],
    job_keywords: dict[str, Any],
    master_data: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic ATS score record ({score, calculated_at}) for tailored data."""
    gaps = analyze_keyword_gaps(job_keywords, tailored_data, master_data)
    raw = compute_ats_score(
        refined_resume=tailored_data,
        job_keywords=job_keywords,
        keyword_match_percentage=calculate_keyword_match(tailored_data, job_keywords),
        missing_keywords=gaps.non_injectable_keywords,
        injectable_keywords=gaps.injectable_keywords,
        language=get_content_language(),
    )
    score = ATSScore(
        overall_score=raw["overall_score"],
        sub_scores=ATSSubScores(**raw["sub_scores"]),
        missing_keywords=raw["missing_keywords"],
        injectable_keywords=raw["injectable_keywords"],
        recommendations=raw["recommendations"],
    )
    return ATSScoreRecord(
        score=score, calculated_at=datetime.now(timezone.utc).isoformat()
    ).model_dump(mode="json")


async def _tailored_resume_job_link(
    resume_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The tailored resume and its improvement (job) link, or the HTTP error."""
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")
    if not resume.get("parent_id"):
        raise HTTPException(
            status_code=400,
            detail="ATS score is only available for tailored resumes.",
        )
    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    if not improvement:
        raise HTTPException(
            status_code=404,
            detail="No job description is linked to this resume.",
        )
    return resume, improvement


@router.get("/{resume_id}/ats-score", response_model=ATSScoreRecord | None)
async def get_ats_score_for_resume(resume_id: str) -> ATSScoreRecord | None:
    """Last calculated ATS score of a tailored resume, or null if never calculated."""
    _, improvement = await _tailored_resume_job_link(resume_id)
    record = improvement.get("ats_score")
    return ATSScoreRecord.model_validate(record) if record else None


@router.post("/{resume_id}/ats-score", response_model=ATSScoreRecord)
async def recalculate_ats_score_for_resume(resume_id: str) -> ATSScoreRecord:
    """Recalculate a tailored resume's ATS score from its saved data and store it.

    Deterministic (no LLM call): uses the job keywords cached when the resume
    was tailored, so edits saved since then are reflected.
    """
    resume, improvement = await _tailored_resume_job_link(resume_id)
    job = await db.get_job(improvement["job_id"])
    if not job:
        raise HTTPException(
            status_code=404,
            detail="No job description is linked to this resume.",
        )
    job_keywords = _cached_job_keywords(job)
    if job_keywords is None:
        raise HTTPException(
            status_code=409,
            detail="The job description has not been analyzed. Tailor the resume again to score it.",
        )
    tailored_data = _get_original_resume_data(resume)
    if not tailored_data:
        raise HTTPException(
            status_code=409, detail="This resume has no structured data to score."
        )
    master_data = await _grounding_master_data(resume) or tailored_data
    try:
        record = _score_tailored_data(tailored_data, job_keywords, master_data)
        await db.set_ats_score(resume_id, record)
    except DatabaseBusyError:
        raise  # mapped to a retryable 503 by the app-level handler
    except Exception as e:
        logger.error("ATS score calculation failed for %s: %s", resume_id, e)
        raise HTTPException(
            status_code=500, detail="Failed to calculate ATS score. Please try again."
        ) from e
    return ATSScoreRecord.model_validate(record)


@router.get("/{resume_id}/job-description")
async def get_job_description_for_resume(resume_id: str) -> dict:
    """Get the job description used to tailor this resume.

    This endpoint retrieves the original job description that was used
    to tailor a resume. Only works for tailored resumes (those with parent_id).
    """
    # Get the resume
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    # Check if it's a tailored resume (has parent_id)
    if not resume.get("parent_id"):
        raise HTTPException(
            status_code=400,
            detail="Job description is only available for tailored resumes.",
        )

    # Get improvement record to find the job_id
    improvement = await db.get_improvement_by_tailored_resume(resume_id)
    if not improvement:
        raise HTTPException(
            status_code=400,
            detail="No job context found for this resume. "
            "The resume may have been created before job tracking was implemented.",
        )

    # Get the job description
    job = await db.get_job(improvement["job_id"])
    if not job:
        raise HTTPException(
            status_code=404,
            detail="The associated job description was not found.",
        )

    keywords = _scorable_job_keywords(job)
    role = job.get("role")
    company = job.get("company")
    job_req_id = job.get("job_req_id")
    source_url = job.get("source_url")
    if not role or not company or not job_req_id:
        from app.services.queue_worker import extract_job_details

        extracted = extract_job_details(job["content"])
        role = role or extracted.get("role")
        company = company or extracted.get("company")
        job_req_id = job_req_id or extracted.get("job_req_id")
    return {
        "job_id": job["job_id"],
        "content": job["content"],
        # The terms the ATS score's keyword match counts, so JD Match shows the same number.
        "keywords": job_keyword_terms(keywords) if keywords else None,
        "role": role or None,
        "company": company or None,
        "job_req_id": job_req_id or None,
        "source_url": source_url or None,
        # Keywords the user forced in; JD Match highlights them apart.
        "forced_keywords": improvement.get("forced_keywords") or [],
    }


@router.get("/{resume_id}/cover-letter/pdf")
async def download_cover_letter_pdf(
    resume_id: str,
    request: Request,
    pageSize: str = Query("A4", pattern="^(A4|LETTER)$"),
    lang: str | None = Query(None, pattern="^[a-z]{2}(-[A-Z]{2})?$"),
) -> Response:
    """Generate a PDF for a cover letter using headless Chromium.

    Args:
        resume_id: The ID of the resume containing the cover letter
        pageSize: A4 or LETTER
        lang: locale used for print page translations
    """
    resume = await db.get_resume(resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found")

    cover_letter = resume.get("cover_letter")
    if not cover_letter:
        raise HTTPException(
            status_code=404, detail="No cover letter found for this resume"
        )

    # Build print URL (same pattern as resume PDF)
    url = f"{settings.frontend_base_url}/print/cover-letter/{resume_id}?pageSize={pageSize}"
    if lang:
        url = f"{url}&lang={lang}"

    # Render PDF with cover letter selector
    try:
        session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        pdf_bytes = await render_resume_pdf(
            url,
            pageSize,
            selector=f".cover-letter-print, {PRINT_ERROR_SELECTOR}",
            session_cookie=session_cookie,
        )
    except PDFRenderError as e:
        raise HTTPException(status_code=503, detail=str(e))

    headers = {
        "Content-Disposition": f'attachment; filename="cover_letter_{resume_id}.pdf"'
    }
    return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
