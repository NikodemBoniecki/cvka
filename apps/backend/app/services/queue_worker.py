"""Background queue worker for sequential resume tailoring with rate limiting and metadata extraction."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import HTTPException

from app.ai_budget import operation_budget
from app.ai_limits import PromptSizeError
from app.config import settings
from app.database import DatabaseBusyError, db
from app.services.billing import settle_match
from app.services.heavy_grounding import requires_interview
from app.services.model_usage import finish_model_usage
from app.services.resume_quota import ResumeCreationLimitError
from app.tenancy import (
    current_tenant_id,
    reset_tenant_id,
    set_tenant_id,
    unscoped_tenant_id,
)

logger = logging.getLogger(__name__)

# A company name after "at" / "@" is 2-40 characters of this set.
_COMPANY_AFTER_AT_RE = re.compile(r"[A-Za-z0-9&.\s]{2,40}")


def _split_role_at_company(line: str) -> tuple[str, str] | None:
    """Split "Role at Company" / "Role @ Company" in linear time.

    A single backtracking regex over a user-pasted line is quadratic on long
    whitespace runs. The company is at most 40 characters, so "at" must be one
    of the last 21 whitespace-separated tokens; only those are tried.
    """
    tokens = line.split()
    for i in range(max(1, len(tokens) - 21), len(tokens) - 1):
        if tokens[i].lower() in ("at", "@"):
            company = " ".join(tokens[i + 1 :])
            if _COMPANY_AFTER_AT_RE.fullmatch(company):
                return " ".join(tokens[:i]), company
    return None


def extract_job_details(text: str) -> dict[str, str]:
    """Heuristically extract role, company, and job_req_id from job description without LLM calls.

    Extracts details quickly and accurately from common job posting formats.
    """
    details: dict[str, str] = {
        "role": "",
        "company": "",
        "job_req_id": "",
    }
    if not text or not text.strip():
        return details

    lines = [line.strip() for line in text.strip().split("\n") if line.strip()]
    if not lines:
        return details

    # 1. Scan for explicit key-value labels in the first 25 lines
    for line in lines[:25]:
        # Role / Position / Title
        if not details["role"]:
            m_role = re.search(
                r"^(?:job\s+title|role|position|title|stanowisko)\s*[:\-]\s*(\S.*)$",
                line,
                re.IGNORECASE,
            )
            if m_role:
                details["role"] = m_role.group(1).strip()

        # Company / Organization / Client
        if not details["company"]:
            m_comp = re.search(
                r"^(?:company|organization|employer|client|firma)\s*[:\-]\s*(\S.*)$",
                line,
                re.IGNORECASE,
            )
            if m_comp:
                details["company"] = m_comp.group(1).strip()

        # Job ID / Requisition ID / Req #
        if not details["job_req_id"]:
            m_id = re.search(
                r"(?:job\s*id|req(?:uisition)?\s*id|req\s*#|job\s*#|requisition)\s*(?:[:\-#]\s*)?([a-zA-Z0-9_\-]+)",
                line,
                re.IGNORECASE,
            )
            if m_id:
                details["job_req_id"] = m_id.group(1).strip()

    # 2. If role is still empty, look at first 3 non-empty lines
    if not details["role"]:
        for line in lines[:3]:
            # Pattern like "Senior Software Engineer at Stripe" or "Frontend Developer @ Google"
            at_split = _split_role_at_company(line)
            if at_split:
                details["role"] = at_split[0]
                if not details["company"]:
                    details["company"] = at_split[1]
                break
            # A short title-like line; skip section headers and the company name itself.
            if (
                len(line) < 70
                and not any(
                    w in line.lower()
                    for w in ["about us", "overview", "description", "welcome"]
                )
                and line.casefold() != details["company"].casefold()
            ):
                details["role"] = line
                break

    # 3. If company is still empty, check for "About <Company>" or "<Company> is looking for"
    if not details["company"]:
        for line in lines[:20]:
            m_about = re.search(
                r"^about\s+([A-Z][A-Za-z0-9&.\s]{2,35})\b", line, re.IGNORECASE
            )
            if m_about:
                details["company"] = m_about.group(1).strip()
                break
            m_hiring = re.search(
                r"^([A-Z][A-Za-z0-9&.\s]{2,35})\s+is\s+(?:looking|hiring|seeking)", line
            )
            if m_hiring:
                details["company"] = m_hiring.group(1).strip()
                break

    # Clean up and normalize string lengths
    details["role"] = details["role"][:70].strip()
    details["company"] = details["company"][:60].strip()
    details["job_req_id"] = details["job_req_id"][:35].strip()
    return details


def failure_code(error: Exception) -> str:
    """Map a failure to a stable code the client translates; details stay in the log."""
    if isinstance(error, HTTPException):
        if error.status_code == 404:
            return "not_found"
        if error.status_code == 422:
            return "too_large"
    if isinstance(error, PromptSizeError):
        return "too_large"
    if isinstance(error, ResumeCreationLimitError):
        return "openrouter_resume_limit"
    if isinstance(error, TimeoutError):
        return "timeout"
    return "failed"


def failure_message(error: Exception) -> str | None:
    """Keep a short actionable reason with the stable failure code for the UI."""
    if isinstance(error, (PromptSizeError, ResumeCreationLimitError, TimeoutError)):
        return None
    if isinstance(error, HTTPException):
        detail = error.detail if isinstance(error.detail, str) else None
    else:
        detail = str(error)
    detail = " ".join((detail or "").split())
    return detail[:240] or None


class QueueManager:
    """Tailor queued job descriptions one at a time, oldest first, in the API process.

    The ``queue_items`` table is the queue: the worker claims the oldest pending
    row, so items survive restarts and a deleted row is never picked up. Every
    database step is its own short transaction, so no write reservation is held
    while the LLM runs.
    """

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()

    async def start(self) -> None:
        """Start the worker; it first returns rows left ``processing`` to ``pending``."""
        if self._task is not None:
            return
        self._wake = asyncio.Event()
        self._wake.set()
        self._task = asyncio.create_task(self._run(), name="tailoring-queue")
        logger.info("Tailoring queue worker started.")

    async def stop(self) -> None:
        """Cancel the worker and wait for it to finish unwinding."""
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        # wait() lets a cancellation of stop() itself propagate, unlike
        # awaiting the task and swallowing every CancelledError.
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError:
            # Let the worker finish handing its item back before the caller
            # moves on (shutdown closes the database next). A second cancel
            # interrupts this wait too.
            await asyncio.wait({task})
            raise
        if not task.cancelled():
            task.result()  # surface a crash that finished before the cancel landed
        logger.info("Tailoring queue worker stopped.")

    @asynccontextmanager
    async def paused(self) -> AsyncIterator[None]:
        """Stop the worker for the block, handing its in-flight item back.

        A database reset runs inside it. Without this a tailoring that is
        mid-LLM would save its job and resume after the tables were cleared.
        The worker is restarted afterwards if it was running.
        """
        was_running = self._task is not None
        try:
            # Inside the try: a cancelled stop must still restart the worker.
            await self.stop()
            yield
        finally:
            if was_running:
                await self.start()

    def notify(self) -> None:
        """Wake the worker after a new item was committed."""
        self._wake.set()

    def notify_batch(self) -> None:
        """Wake after a durable batch or answer checkpoint is committed."""
        self._wake.set()

    async def _run(self) -> None:
        recovered = False
        while True:
            await self._wake.wait()
            self._wake.clear()
            try:
                if not recovered:
                    scope_token = set_tenant_id(unscoped_tenant_id())
                    try:
                        count = await db.requeue_interrupted_queue_items()
                    finally:
                        reset_tenant_id(scope_token)
                    recovered = True
                    if count:
                        logger.info("Requeued %d interrupted tailoring item(s).", count)
                await self.drain_batches()
                await self.drain()
                await self.drain_batches()
            except Exception:
                logger.exception("Tailoring queue worker error; retrying shortly.")
                await asyncio.sleep(_RETRY_DELAY_SECONDS)
                self._wake.set()

    async def drain(self) -> None:
        """Process pending items until none is left, cooling down after each one."""
        while True:
            scope_token = set_tenant_id(unscoped_tenant_id())
            try:
                item = await db.claim_next_queue_item()
            finally:
                reset_tenant_id(scope_token)
            if item is None:
                break
            owner_token = set_tenant_id(item.get("owner_id"))
            try:
                await self._process_item(item)
            finally:
                reset_tenant_id(owner_token)
            if item["rate_limit_seconds"] > 0:
                await self._cooldown(item["rate_limit_seconds"])

    async def drain_batches(self) -> None:
        """Prepare active offers, persist questions, and synchronize child outcomes."""
        scope_token = set_tenant_id(unscoped_tenant_id())
        try:
            batches = await db.get_queue_batches(limit=100, include_owner=True)
        finally:
            reset_tenant_id(scope_token)
        for snapshot in batches:
            if snapshot["status"] not in {"pending", "processing"}:
                continue
            owner_token = set_tenant_id(snapshot.get("owner_id"))
            try:
                await self._advance_batch(snapshot)
            except Exception as error:
                logger.exception(
                    "Queue batch %s worker step failed.", snapshot["batch_id"]
                )
                # Persist this offer's failure and continue the ordered batch;
                # only the explicit retry endpoint can reactivate this offer.
                offers = snapshot["offers"]
                if snapshot["active_index"] < len(offers):
                    offers[snapshot["active_index"]]["status"] = "failed"
                    offers[snapshot["active_index"]]["error"] = failure_message(
                        error
                    ) or failure_code(error)
                    await settle_match(
                        db,
                        snapshot.get("owner_id") or current_tenant_id() or "local",
                        f"{snapshot['batch_id']}_{snapshot['active_index']}",
                        success=False,
                    )
                next_index = min(snapshot["active_index"] + 1, len(offers))
                await db.update_queue_batch(
                    snapshot["batch_id"],
                    {
                        "status": "pending",
                        "active_index": next_index,
                        "offers": offers,
                        "error": None,
                    },
                )
                self.notify_batch()
            finally:
                reset_tenant_id(owner_token)

    async def _advance_batch(self, batch: dict[str, Any]) -> None:
        batch_id = batch["batch_id"]
        if batch.get("prompt_id") != "ronaldinho":
            raise RuntimeError(
                "This tailoring mode is disabled. Start new matches with Ronaldinho."
            )
        offers = batch["offers"]
        index = batch["active_index"]
        if index >= len(offers):
            await db.update_queue_batch(batch_id, {"status": "completed"})
            return
        offer = offers[index]
        item_id = offer.get("queue_item_id")
        if item_id:
            item = await db.get_queue_item(item_id)
            if item is None or item["status"] in {"pending", "processing"}:
                return
            offer["status"] = item["status"]
            offer["tailored_resume_id"] = item.get("tailored_resume_id")
            offer["error"] = item.get("error")
            if item["status"] == "failed":
                # Preserve the failed offer but let the ordered batch continue.
                await db.update_queue_batch(
                    batch_id,
                    {
                        "status": "pending",
                        "active_index": index + 1,
                        "offers": offers,
                        "error": None,
                    },
                )
                self.notify_batch()
                return
            offers[index] = offer
            await db.update_queue_batch(
                batch_id,
                {"active_index": index + 1, "offers": offers, "status": "pending"},
            )
            self.notify_batch()
            return
        if offer.get("status") == "pending" and requires_interview(batch["prompt_id"]):
            from app.routers.resumes import prepare_heavy_text
            from app.schemas.models import HeavyPrepareTextRequest

            prepared = await prepare_heavy_text(
                HeavyPrepareTextRequest(
                    resume_id=batch["resume_id"],
                    job_description=offer["job_description"],
                    prompt_id=batch["prompt_id"],
                    company=offer.get("company"),
                    role=offer.get("role"),
                    progress_id=f"{batch_id}_{index}",
                )
            )
            offer.update(
                status="waiting_for_answers",
                questions=prepared["questions"],
                contexts=prepared.get("contexts", []) or [],
                analysis=prepared.get("analysis"),
                fingerprint=prepared["fingerprint"],
            )
            offers[index] = offer
            await db.update_queue_batch(
                batch_id, {"status": "waiting_for_answers", "offers": offers}
            )
            return
        if offer.get("status") not in {"pending", "ready"}:
            return
        item_id = f"{batch_id}_{index}"
        existing = await db.get_queue_item(item_id)
        if existing is None:
            from app.routers.jobs import _create_tailoring_item
        from app.schemas.models import HeavyPlusAnalysis, JobQueueAddRequest

        analysis = offer.get("analysis")
        queue_analysis = analysis
        if requires_interview(batch["prompt_id"]):
            queue_analysis = {
                **(analysis or {}),
                "interview_questions": offer.get("questions", []),
            }
        if existing is None:
            await _create_tailoring_item(
                JobQueueAddRequest(
                    resume_id=batch["resume_id"],
                    job_description=offer["job_description"],
                    operation_id=item_id,
                    role=offer.get("role"),
                    company=offer.get("company"),
                    job_req_id=offer.get("job_req_id"),
                    source_url=offer.get("source_url") or None,
                    rate_limit_seconds=batch["rate_limit_seconds"],
                    max_pages=batch.get("max_pages"),
                    prompt_id=batch["prompt_id"],
                    heavy_strength=batch["heavy_strength"],
                    heavy_answers=offer.get("answers", []),
                    heavy_plus_analysis=HeavyPlusAnalysis.model_validate(queue_analysis)
                    if queue_analysis
                    else None,
                    heavy_source_fingerprint=offer.get("fingerprint"),
                ),
                visible_in_queue=True,
            )
        offer.update(status="processing", queue_item_id=item_id)
        offers[index] = offer
        await db.update_queue_batch(
            batch_id, {"status": "processing", "offers": offers}
        )
        self.notify()

    async def _cooldown(self, seconds: float) -> None:
        logger.info("Tailoring queue cooldown: %ss before the next item.", seconds)
        await asyncio.sleep(seconds)

    async def _process_item(self, item: dict[str, Any]) -> None:
        """Tailor one claimed item and record the outcome on its row."""
        item_id = item["item_id"]
        try:
            tailored_resume = await self._tailor(item)
        except asyncio.CancelledError:
            # Shutdown: hand the item back so the next start resumes it.
            await self._requeue(item_id)
            raise
        except Exception as error:
            logger.exception("Tailoring queue item %s failed.", item_id)
            code = failure_code(error)
            detail = failure_message(error)
            await self._record_outcome(
                item_id,
                {"status": "failed", "error": f"{code}|{detail}" if detail else code},
            )
            await settle_match(
                db,
                current_tenant_id() or "local",
                item_id,
                success=False,
            )
            finish_model_usage(item_id, status="failed")
            return

        await self._record_outcome(
            item_id,
            {
                "status": "completed",
                "tailored_resume_id": tailored_resume["resume_id"],
                "title": tailored_resume.get("title"),
                "error": None,
            },
        )
        await settle_match(
            db,
            current_tenant_id() or "local",
            item_id,
            success=True,
        )
        finish_model_usage(item_id, status="completed")
        logger.info(
            "Tailoring queue item %s produced resume %s.",
            item_id,
            tailored_resume["resume_id"],
        )

    @staticmethod
    async def _record_outcome(item_id: str, updates: dict[str, Any]) -> None:
        """Write the final status, riding out brief database contention.

        A write that never lands leaves the row ``processing`` until the next
        start requeues it, so busy reservations are retried a few times.
        """
        for attempt in range(1, _FINAL_WRITE_ATTEMPTS + 1):
            try:
                await db.update_queue_item(item_id, updates)
                return
            except DatabaseBusyError:
                if attempt == _FINAL_WRITE_ATTEMPTS:
                    logger.exception(
                        "Could not record the outcome of queue item %s after %d "
                        "attempts; the next start recovers it.",
                        item_id,
                        attempt,
                    )
                    return
                await asyncio.sleep(_FINAL_WRITE_BACKOFF_SECONDS * attempt)

    async def _tailor(self, item: dict[str, Any]) -> dict[str, Any]:
        from app.routers import resumes

        if item.get("prompt_id") not in {None, "ronaldinho"}:
            raise RuntimeError(
                "This tailoring mode is disabled. Start new matches with Ronaldinho."
            )
        job_id = item.get("job_id")
        if job_id:
            # An interrupted run may already have saved its resume; never tailor twice.
            improvement = await db.get_improvement_by_job(job_id)
            saved = (
                await db.get_resume(improvement["tailored_resume_id"])
                if improvement
                else None
            )
            if saved is not None:
                return saved
        else:
            job = await db.create_job(
                content=item["job_description"],
                resume_id=item["resume_id"],
                metadata={
                    key: item[key]
                    for key in ("role", "company", "job_req_id", "source_url")
                    if item.get(key)
                },
            )
            job_id = job["job_id"]
            await db.update_queue_item(item["item_id"], {"job_id": job_id})
        await db.ensure_resume_creation_available()
        logger.info(
            "Tailoring queue item %s starting job %s (prompt=%s)",
            item["item_id"],
            job_id,
            item.get("prompt_id") or "default",
        )
        # Queue jobs have a longer background deadline than interactive POSTs.
        async with operation_budget(settings.queue_tailor_timeout_seconds):
            tailored_resume, *_ = await resumes.execute_tailoring_pipeline(
                resume_id=item["resume_id"],
                job_id=job_id,
                prompt_id=item.get("prompt_id"),
                max_pages=item.get("max_pages"),
                progress_id=item["item_id"],
                **(
                    {
                        "heavy_strength": item.get("heavy_strength") or "safe",
                        **(
                            {"heavy_answers": item["heavy_answers"]}
                            if item.get("heavy_answers")
                            else {}
                        ),
                        **(
                            {"heavy_plus_analysis": item["heavy_plus_analysis"]}
                            if item.get("prompt_id") in {"heavy_plus", "ronaldinho"}
                            and item.get("heavy_plus_analysis")
                            else {}
                        ),
                    }
                    if item.get("prompt_id") in {"heavy", "heavy_plus", "ronaldinho"}
                    else {}
                ),
            )
        return tailored_resume

    @staticmethod
    async def _requeue(item_id: str) -> None:
        try:
            await db.update_queue_item(item_id, {"status": "pending"})
        except Exception:
            logger.exception(
                "Could not requeue interrupted item %s; the next start recovers it.",
                item_id,
            )


_RETRY_DELAY_SECONDS = 1.0
_FINAL_WRITE_ATTEMPTS = 4
_FINAL_WRITE_BACKOFF_SECONDS = 0.25

# Global singleton instance
queue_manager = QueueManager()
