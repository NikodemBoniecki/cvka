"""Job description management endpoints."""

import logging
import re
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Response

from app.ai_limits import MAX_JOB_CHARACTERS, require_source_size
from app.database import DatabaseBusyError, db
from app.prompts import DEFAULT_IMPROVE_PROMPT_ID
from app.schemas import (
    JobMetadataParseRequest,
    JobMetadataParseResponse,
    JobQueueAddRequest,
    JobQueueItemResponse,
    JobSearchImportRequest,
    JobSearchImportResponse,
    JobUploadRequest,
    JobUploadResponse,
    JobUrlImportRequest,
    JobUrlImportResponse,
    QueueBatchAnswersRequest,
    QueueBatchCreateRequest,
    SavedJobOfferRequest,
    SavedJobOfferResponse,
)
from app.services.billing import BillingLimitError, reserve_match, settle_match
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
    import_job_search,
    trim_pracuj_application_tail,
    validate_offer_url,
)
from app.services.match_preparation import transfer_match_preparation
from app.services.progress import get_progress_snapshot
from app.services.queue_worker import extract_job_details, queue_manager
from app.tenancy import current_tenant_id

router = APIRouter(prefix="/jobs", tags=["Jobs"])
logger = logging.getLogger(__name__)
_DISABLED_MODE_ERROR = "This tailoring mode is disabled. Start new matches with Ronaldinho."


async def _stop_legacy_mode_batch(batch: dict[str, Any]) -> dict[str, Any]:
    """Stop persisted Heavy batches before they can wait or resume in a worker."""
    if batch.get("prompt_id") == DEFAULT_IMPROVE_PROMPT_ID:
        return batch

    offers = list(batch.get("offers") or [])
    user_id = current_tenant_id() or "local"
    changed = False
    for index, offer in enumerate(offers):
        if offer.get("status") in {"completed", "failed", "skipped"}:
            continue
        offer["status"] = "failed"
        offer["error"] = _DISABLED_MODE_ERROR
        operation_id = offer.get("billing_operation_id") or f"{batch['batch_id']}_{index}"
        await settle_match(db, user_id, operation_id, success=False)
        changed = True

    updates: dict[str, Any] = {
        "offers": offers,
        "status": "completed",
        "active_index": len(offers),
        "error": _DISABLED_MODE_ERROR,
    }
    # Persist the stopped state even if all offers had already completed, so
    # retries and worker restarts cannot revive a legacy mode batch.
    if batch.get("status") != "completed" or changed:
        return await db.update_queue_batch(batch["batch_id"], updates) or {
            **batch,
            **updates,
        }
    return batch


@router.post("/queue/batches")
async def create_queue_batch(request: QueueBatchCreateRequest) -> dict[str, Any]:
    """Persist every offer and its order before waking the background worker."""
    if not await db.get_resume(request.resume_id):
        raise HTTPException(status_code=404, detail="Master resume not found")
    offers = []
    for position, offer in enumerate(request.offers):
        data = offer.model_dump(mode="json")
        data.update(
            position=position,
            status="pending",
            questions=[],
            contexts=[],
            answers=[],
            analysis=None,
            fingerprint=None,
            queue_item_id=None,
            error=None,
        )
        offers.append(data)
    batch_id = uuid4().hex
    user_id = current_tenant_id() or "local"
    reservations: list[str] = []
    try:
        for position in range(len(offers)):
            operation_id = f"{batch_id}_{position}"
            await reserve_match(db, user_id, operation_id)
            offers[position]["billing_operation_id"] = operation_id
            reservations.append(operation_id)
    except BillingLimitError as error:
        for operation_id in reservations:
            await settle_match(db, user_id, operation_id, success=False)
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    try:
        batch = await db.create_queue_batch(
            batch_id,
            resume_id=request.resume_id,
            status="pending",
            active_index=0,
            prompt_id=request.prompt_id,
            max_pages=request.max_pages,
            rate_limit_seconds=request.rate_limit_seconds,
            heavy_strength=request.heavy_strength,
            offers=offers,
        )
    except Exception:
        for operation_id in reservations:
            await settle_match(db, user_id, operation_id, success=False)
        raise
    queue_manager.notify_batch()
    return batch


@router.get("/queue/batches")
async def list_queue_batches(resume_id: str | None = None) -> list[dict[str, Any]]:
    """List persisted batch snapshots, newest first."""
    batches = await db.get_queue_batches(resume_id=resume_id)
    return [await _stop_legacy_mode_batch(batch) for batch in batches]


@router.get("/queue/batches/{batch_id}")
async def get_queue_batch(batch_id: str) -> dict[str, Any]:
    """Return the durable batch snapshot, including active offer checkpoints."""
    batch = await db.get_queue_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Queue batch not found")
    return await _stop_legacy_mode_batch(batch)


@router.put("/queue/batches/{batch_id}/offers/{offer_index}/answers")
async def checkpoint_queue_batch_answers(
    batch_id: str, offer_index: int, request: QueueBatchAnswersRequest
) -> dict[str, Any]:
    """Persist answers for the active prepared offer, then wake its worker."""
    batch = await db.get_queue_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Queue batch not found")
    if offer_index != batch["active_index"] or offer_index >= len(batch["offers"]):
        raise HTTPException(
            status_code=409, detail="Offer is not the active batch offer"
        )
    offer = batch["offers"][offer_index]
    if offer.get("status") != "waiting_for_answers":
        raise HTTPException(status_code=409, detail="Offer is not waiting for answers")
    offer["answers"] = request.answers
    offer["status"] = "ready"
    batch["offers"][offer_index] = offer
    updated = await db.update_queue_batch(
        batch_id, {"offers": batch["offers"], "status": "pending", "error": None}
    )
    queue_manager.notify_batch()
    return updated or batch


@router.post("/queue/batches/{batch_id}/offers/{offer_index}/retry")
async def retry_queue_batch_offer(batch_id: str, offer_index: int) -> dict[str, Any]:
    """Manually retry one failed offer after its batch has finished."""
    batch = await db.get_queue_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Queue batch not found")
    if batch.get("prompt_id") != DEFAULT_IMPROVE_PROMPT_ID:
        await _stop_legacy_mode_batch(batch)
        raise HTTPException(
            status_code=409,
            detail=_DISABLED_MODE_ERROR,
        )
    user_id = current_tenant_id() or "local"
    operation_id = f"{batch_id}_{offer_index}"
    try:
        await reserve_match(db, user_id, operation_id)
        batch = await db.retry_queue_batch_offer(batch_id, offer_index)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    except ValueError as error:
        await settle_match(db, user_id, operation_id, success=False)
        raise HTTPException(status_code=409, detail=str(error)) from error
    if batch is None:
        await settle_match(db, user_id, operation_id, success=False)
        raise HTTPException(status_code=404, detail="Queue batch not found")
    queue_manager.notify_batch()
    return batch


@router.post("/import-search", response_model=JobSearchImportResponse)
async def import_job_search_url(
    request: JobSearchImportRequest,
) -> JobSearchImportResponse:
    """List all offers from a filtered Pracuj.pl or OLX Praca search."""
    try:
        imported = await import_job_search(request.url)
        history = await db.get_offer_history(
            [offer["source_url"] for offer in imported.get("offers", [])]
        )
        for offer in imported.get("offers", []):
            status = history.get(offer["source_url"])
            offer["already_in_cvka"] = status is not None
            offer["cvka_status"] = status
        return JobSearchImportResponse.model_validate(imported)
    except JobImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Failed to import public job search")
        raise HTTPException(
            status_code=502,
            detail="The job search results could not be loaded.",
        ) from exc


def _format_saved_offer(item: dict[str, Any]) -> SavedJobOfferResponse:
    """Return the persisted offer fields needed by the offers and queue pages."""
    return SavedJobOfferResponse(
        job_id=item["job_id"],
        source_url=item.get("source_url", ""),
        job_description=item.get("content", ""),
        role=item.get("role", ""),
        company=item.get("company", ""),
        job_req_id=item.get("job_req_id", ""),
        summary=item.get("summary", ""),
        created_at=item.get("created_at", ""),
    )


@router.get("/saved-offers", response_model=list[SavedJobOfferResponse])
async def list_saved_job_offers() -> list[SavedJobOfferResponse]:
    """List saved offer drafts that have not yet entered tailoring."""
    return [_format_saved_offer(item) for item in await db.list_saved_offers()]


@router.post("/saved-offers", response_model=SavedJobOfferResponse)
async def save_job_offer_for_queue(
    request: SavedJobOfferRequest,
) -> SavedJobOfferResponse:
    """Download and persist one offer as a draft for the tailoring queue."""
    try:
        existing = await db.list_saved_offers()
        for item in existing:
            if item.get("source_url") == request.source_url:
                return _format_saved_offer(item)
        imported = await import_job_offer(request.source_url)
        detected = extract_job_details(imported["job_description"])
        for key in ("role", "company", "job_req_id"):
            if not imported.get(key):
                imported[key] = detected.get(key, "")
        description = trim_pracuj_application_tail(imported["job_description"].strip())
        if not description:
            raise JobImportError("The offer is unavailable or has expired.")
        saved = await db.create_job(
            content=description,
            metadata={
                "cvka_saved_offer": True,
                "source_url": imported["source_url"],
                "role": imported.get("role", ""),
                "company": imported.get("company", ""),
                "job_req_id": imported.get("job_req_id", ""),
                "summary": request.summary,
            },
        )
        return _format_saved_offer(saved)
    except JobImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        logger.exception("Failed to save public job offer")
        raise HTTPException(
            status_code=502, detail="The offer could not be downloaded."
        ) from exc
    except Exception as exc:
        logger.exception("Failed to save public job offer")
        raise HTTPException(
            status_code=500, detail="The offer could not be added to the queue."
        ) from exc


@router.delete("/saved-offers/{job_id}", status_code=204)
async def delete_saved_job_offer(job_id: str) -> Response:
    """Remove a saved offer draft without affecting a tailoring queue item."""
    item = await db.get_job(job_id)
    if not item or item.get("cvka_saved_offer") is not True:
        raise HTTPException(status_code=404, detail="Saved offer not found.")
    await db.delete_job(job_id)
    return Response(status_code=204)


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
    progress = (
        get_progress_snapshot(item["item_id"])
        if item.get("status") == "processing"
        else None
    )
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
        duration_started_at=item.get("duration_started_at")
        or item.get("created_at", ""),
        current_stage=(
            str(progress["stage"]) if progress and progress.get("stage") else None
        ),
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
    request = request.model_copy(
        update={"prompt_id": request.prompt_id or DEFAULT_IMPROVE_PROMPT_ID}
    )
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

    user_id = current_tenant_id() or "local"
    try:
        await reserve_match(db, user_id, item_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    try:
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
    except Exception:
        await settle_match(db, user_id, item_id, success=False)
        raise

    await transfer_match_preparation(db, user_id, item_id)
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


@router.post("/queue/{item_id}/retry", response_model=JobQueueItemResponse)
async def retry_queue_item(item_id: str) -> JobQueueItemResponse:
    """Retry a failed item with the same resume, offer, and tailoring settings."""
    item = await db.get_queue_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found")
    if item.get("status") != "failed":
        raise HTTPException(status_code=409, detail="Only failed items can be retried")
    try:
        await reserve_match(db, current_tenant_id() or "local", item_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
    retried = await db.update_queue_item(
        item_id,
        {
            "status": "pending",
            "error": None,
            "duration_started_at": datetime.now(UTC).isoformat(),
        },
    )
    if retried is None:
        raise HTTPException(status_code=404, detail="Queue item not found")
    queue_manager.notify()
    return _format_queue_item(retried)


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
    if outcome == "deleted":
        await settle_match(db, current_tenant_id() or "local", item_id, success=False)
    return {"deleted": True, "item_id": item_id}


@router.delete("/queue")
async def clear_queue(status: str | None = None, resume_id: str | None = None) -> dict:
    """Clear queue items, optionally only one status and one master resume's items."""
    before = await db.get_queue(resume_id=resume_id, limit=10000)
    count = await db.clear_queue(status=status, resume_id=resume_id)
    user_id = current_tenant_id() or "local"
    for item in before:
        if status and item.get("status") != status:
            continue
        if await db.get_queue_item(item["item_id"]) is None:
            await settle_match(db, user_id, item["item_id"], success=False)
    return {"cleared_count": count}


@router.get("/{job_id}")
async def get_job(job_id: str) -> dict:
    """Get job description by ID."""
    job = await db.get_job(job_id)

    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return job
