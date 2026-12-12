"""Job description management endpoints."""

import logging
import re
from typing import Any
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException

from app.ai_limits import MAX_JOB_CHARACTERS, require_source_size
from app.database import DatabaseBusyError, db
from app.schemas import (
    JobMetadataParseRequest,
    JobMetadataParseResponse,
    JobQueueAddRequest,
    JobQueueItemResponse,
    JobUploadRequest,
    JobUploadResponse,
    JobUrlImportRequest,
    JobUrlImportResponse,
)
from app.services.heavy_grounding import (
    get_original_resume_data,
    interview_answer_instruction,
    is_heavy_prompt,
    requires_interview,
    source_fingerprint,
    uses_direct_writer,
    valid_interview_answers,
    valid_ronaldinho_answers,
)
from app.services.job_import import (
    JobImportError,
    import_job_offer,
    trim_pracuj_application_tail,
    validate_offer_url,
)
from app.services.queue_worker import extract_job_details, queue_manager

router = APIRouter(prefix="/jobs", tags=["Jobs"])
logger = logging.getLogger(__name__)


@router.post("/import-url", response_model=JobUrlImportResponse)
async def import_job_url(request: JobUrlImportRequest) -> JobUrlImportResponse:
    """Read a public job offer and return queue-ready text and metadata."""
    try:
        imported = await import_job_offer(request.url)
        detected = extract_job_details(imported["job_description"])
        for key in ("role", "company", "job_req_id"):
            if not imported.get(key):
                imported[key] = detected.get(key, "")
        return JobUrlImportResponse.model_validate(imported)
    except JobImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.exception("Failed to fetch public job offer")
        raise HTTPException(
            status_code=502,
            detail="The offer could not be downloaded. Paste its description manually.",
        ) from exc
    except Exception as exc:
        logger.exception("Failed to import public job offer")
        raise HTTPException(
            status_code=500,
            detail="The offer could not be imported. Paste its description manually.",
        ) from exc


@router.post("/upload", response_model=JobUploadResponse)
async def upload_job_descriptions(request: JobUploadRequest) -> JobUploadResponse:
    """Upload one or more job descriptions.

    Stores the raw text for later use in resume tailoring.
    Returns an array of job_ids corresponding to the input array.
    """
    if not request.job_descriptions:
        raise HTTPException(status_code=400, detail="No job descriptions provided")

    descriptions = [
        trim_pracuj_application_tail(jd.strip()) for jd in request.job_descriptions
    ]
    if any(not jd for jd in descriptions):
        raise HTTPException(status_code=400, detail="Empty job description")
    try:
        jobs = await db.create_jobs(
            contents=descriptions,
            resume_id=request.resume_id,
        )
    except DatabaseBusyError:
        raise
    except Exception as exc:
        logger.exception("Failed to upload job descriptions")
        raise HTTPException(
            status_code=500,
            detail="Failed to upload job descriptions. Please try again.",
        ) from exc

    return JobUploadResponse(
        message="data successfully processed",
        job_id=[job["job_id"] for job in jobs],
        request={
            "job_descriptions": request.job_descriptions,
            "resume_id": request.resume_id,
        },
    )


def _format_queue_item(item: dict) -> JobQueueItemResponse:
    desc = item.get("job_description", "")
    snippet = (desc[:120] + "...") if len(desc) > 120 else desc
    return JobQueueItemResponse(
        item_id=item["item_id"],
        resume_id=item.get("resume_id", ""),
        job_description_snippet=snippet,
        role=item.get("role", "") or "",
        company=item.get("company", "") or "",
        job_req_id=item.get("job_req_id", "") or "",
        status=item.get("status", "pending"),
        tailored_resume_id=item.get("tailored_resume_id"),
        title=item.get("title"),
        job_id=item.get("job_id"),
        source_url=item.get("source_url", "") or "",
        error=item.get("error"),
        rate_limit_seconds=float(item.get("rate_limit_seconds", 5.0)),
        max_pages=item.get("max_pages"),
        prompt_id=item.get("prompt_id"),
        heavy_strength=item.get("heavy_strength", "safe"),
        created_at=item.get("created_at", ""),
        updated_at=item.get("updated_at", ""),
    )


@router.post("/parse-metadata", response_model=JobMetadataParseResponse)
async def parse_job_metadata(
    request: JobMetadataParseRequest,
) -> JobMetadataParseResponse:
    """Instantly parse role, company, and job req ID using heuristics with 0 LLM calls."""
    # The same cap as /jobs/queue, before the text is parsed.
    require_source_size(request.job_description.strip(), MAX_JOB_CHARACTERS)
    extracted = extract_job_details(
        trim_pracuj_application_tail(request.job_description)
    )
    return JobMetadataParseResponse(
        role=extracted.get("role", ""),
        company=extracted.get("company", ""),
        job_req_id=extracted.get("job_req_id", ""),
    )


@router.post("/queue", response_model=JobQueueItemResponse)
async def add_to_queue(request: JobQueueAddRequest) -> JobQueueItemResponse:
    """Queue a single job description for sequential background resume tailoring."""
    if request.operation_id:
        raise HTTPException(
            status_code=422, detail="operation_id is only valid for Tailor"
        )
    return await _create_tailoring_item(request, visible_in_queue=True)


@router.post("/tailor", response_model=JobQueueItemResponse)
async def start_tailoring(request: JobQueueAddRequest) -> JobQueueItemResponse:
    """Start a durable tailoring operation monitored on the Tailor page."""
    immediate_request = request.model_copy(update={"rate_limit_seconds": 0})
    return await _create_tailoring_item(immediate_request, visible_in_queue=False)


async def _create_tailoring_item(
    request: JobQueueAddRequest, *, visible_in_queue: bool
) -> JobQueueItemResponse:
    if request.operation_id:
        existing = await db.get_queue_item(request.operation_id)
        if existing:
            if not existing.get("visible_in_queue", True):
                return _format_queue_item(existing)
            raise HTTPException(
                status_code=409, detail="Operation ID is already in use"
            )
    if not request.job_description or not request.job_description.strip():
        raise HTTPException(status_code=400, detail="Job description cannot be empty")
    # Refuse oversized raw input before cleanup, then store a clean JD so it
    # cannot leak application-form and footer text into resume tailoring.
    require_source_size(request.job_description.strip(), MAX_JOB_CHARACTERS)
    job_description = trim_pracuj_application_tail(request.job_description.strip())
    if not job_description:
        raise HTTPException(status_code=400, detail="Job description cannot be empty")
    require_source_size(job_description, MAX_JOB_CHARACTERS)

    resume = await db.get_resume(request.resume_id)
    if not resume:
        raise HTTPException(status_code=404, detail="Master resume not found")
    await db.ensure_resume_creation_available()

    heavy_answers: list[dict[str, Any]] = []
    if (
        requires_interview(request.prompt_id)
        and request.prompt_id != "ronaldinho"
        and not request.heavy_answers
    ):
        raise HTTPException(
            status_code=409,
            detail="Heavy queue items require answers to the prepared questions",
        )
    if (
        request.prompt_id in {"heavy_plus", "ronaldinho"}
        and request.heavy_plus_analysis is None
    ):
        raise HTTPException(
            status_code=409,
            detail="This mode requires the prepared offer and resume analysis",
        )
    if requires_interview(request.prompt_id) or request.heavy_answers:
        source = get_original_resume_data(resume)
        if (
            request.prompt_id
            not in {
                "heavy",
                "heavy_plus",
                "ronaldinho",
            }
            or not source
            or request.heavy_source_fingerprint
            != source_fingerprint(source, job_description)
        ):
            raise HTTPException(
                status_code=409,
                detail="Resume or offer changed after questions were prepared",
            )
        analysis_data = (
            request.heavy_plus_analysis.model_dump(mode="json")
            if request.heavy_plus_analysis
            else {}
        )
        prepared_questions = analysis_data.get("interview_questions")
        if isinstance(prepared_questions, list) and prepared_questions:
            if not valid_interview_answers(
                source, prepared_questions, request.heavy_answers
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Interview answers do not match the prepared questions",
                )
            heavy_answers = [dict(answer) for answer in request.heavy_answers]
        elif request.prompt_id == "ronaldinho":
            if not valid_ronaldinho_answers(source, request.heavy_answers):
                raise HTTPException(
                    status_code=409, detail="Unknown RONALDINHO activity selection"
                )
            heavy_answers = [
                {
                    "id": answer["id"],
                    "keyword": answer["keyword"],
                    "activities": answer["activities"],
                    "context_ids": answer.get(
                        "context_ids",
                        [answer["context_id"]] if answer.get("context_id") else [],
                    ),
                    "none": answer["none"],
                }
                for answer in request.heavy_answers
            ]
        else:
            if (
                request.prompt_id == "heavy_plus"
                and not 5 <= len(request.heavy_answers) <= 8
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Interview modes require answers to all prepared questions",
                )
            for answer in request.heavy_answers:
                keyword = answer.get("keyword", "").strip()
                level = answer.get("level", "")
                context = answer.get("context", "").strip()
                if (
                    not re.fullmatch(r"q[1-9]\d*", str(answer.get("id") or ""))
                    or not keyword
                    or level
                    not in (
                        {"used", "basic", "none"}
                        if requires_interview(request.prompt_id)
                        else {"used", "basic"}
                    )
                    or len(context)
                    > (500 if request.prompt_id == "heavy_plus" else 240)
                ):
                    raise HTTPException(
                        status_code=409, detail="Unknown clarification answer"
                    )
                if level == "none":
                    heavy_answers.append(
                        {
                            "id": answer["id"],
                            "keyword": keyword,
                            "level": level,
                            "context": context,
                            "answer": (
                                interview_answer_instruction(level, keyword)
                                if uses_direct_writer(request.prompt_id)
                                else f"I do not have experience with {keyword}."
                            ),
                        }
                    )
                    continue
                if request.prompt_id == "heavy_plus":
                    heavy_answers.append(
                        {
                            "id": answer["id"],
                            "keyword": keyword,
                            "level": level,
                            "context": context,
                            "answer": interview_answer_instruction(
                                level,
                                keyword,
                                context if level == "used" else "",
                            ),
                        }
                    )
                    continue
                statement = (
                    f"I have used {keyword} in practice."
                    if level == "used"
                    else f"I have basic knowledge of {keyword}."
                )
                heavy_answers.append(
                    {
                        "id": answer["id"],
                        "keyword": keyword,
                        "level": level,
                        "context": context,
                        "answer": f"{statement} {context}".strip(),
                    }
                )

    # Extract metadata if not provided
    extracted = extract_job_details(job_description)
    role = (request.role or "").strip() or extracted.get("role", "")
    company = (request.company or "").strip() or extracted.get("company", "")
    job_req_id = (request.job_req_id or "").strip() or extracted.get("job_req_id", "")
    try:
        source_url = (
            validate_offer_url(request.source_url) if request.source_url else ""
        )
    except JobImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    item_id = request.operation_id or str(uuid4())

    confirmed_skills = [
        {
            "keyword": item["keyword"],
            "level": item["level"],
            "context": item["context"],
        }
        for item in heavy_answers
        if item.get("level") in {"used", "basic"}
    ]
    if confirmed_skills and request.prompt_id != "ronaldinho":
        await db.save_confirmed_skills(
            request.resume_id,
            confirmed_skills,
        )

    item = await db.create_queue_item(
        item_id=item_id,
        resume_id=request.resume_id,
        job_description=job_description,
        role=role,
        company=company,
        job_req_id=job_req_id,
        source_url=source_url,
        rate_limit_seconds=request.rate_limit_seconds,
        prompt_id=request.prompt_id,
        heavy_strength=(
            request.heavy_strength if is_heavy_prompt(request.prompt_id) else "safe"
        ),
        heavy_answers=heavy_answers,
        heavy_plus_analysis=(
            request.heavy_plus_analysis.model_dump(mode="json", exclude_unset=True)
            if request.prompt_id in {"heavy_plus", "ronaldinho"}
            and request.heavy_plus_analysis
            else None
        ),
        max_pages=request.max_pages,
        visible_in_queue=visible_in_queue,
    )

    queue_manager.notify()
    return _format_queue_item(item)


@router.get("/tailor/{item_id}", response_model=JobQueueItemResponse)
async def get_tailoring_operation(item_id: str) -> JobQueueItemResponse:
    """Read the durable status of a Tailor-page operation."""
    item = await db.get_queue_item(item_id)
    if item is None or item.get("visible_in_queue", True):
        raise HTTPException(status_code=404, detail="Tailoring operation not found")
    return _format_queue_item(item)


@router.get("/queue", response_model=list[JobQueueItemResponse])
async def list_queue(resume_id: str | None = None) -> list[JobQueueItemResponse]:
    """Get recent items in the tailoring queue."""
    items = await db.get_queue(resume_id=resume_id, limit=100)
    return [_format_queue_item(item) for item in items]


@router.delete("/queue/{item_id}")
async def delete_queue_item(item_id: str) -> dict:
    """Remove a specific item from the queue."""
    outcome = await db.delete_queue_item(item_id)
    if outcome == "missing":
        raise HTTPException(status_code=404, detail="Queue item not found")
    if outcome == "in_progress":
        raise HTTPException(
            status_code=409,
            detail="This item is being tailored. Try again when it finishes.",
        )
    return {"deleted": True, "item_id": item_id}


@router.delete("/queue")
async def clear_queue(status: str | None = None, resume_id: str | None = None) -> dict:
    """Clear queue items, optionally only one status and one master resume's items."""
    count = await db.clear_queue(status=status, resume_id=resume_id)
    return {"cleared_count": count}


@router.get("/{job_id}")
async def get_job(job_id: str) -> dict:
    """Get job description by ID."""
    job = await db.get_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return job
