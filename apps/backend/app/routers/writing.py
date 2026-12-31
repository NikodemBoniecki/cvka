"""Writing quality for any resume: the code-rule check and the Improve writing action."""

import asyncio
import logging
from difflib import SequenceMatcher
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.ai_budget import (
    AIOperationDeadlineExceeded,
    AIOperationRoute,
    remaining_timeout,
)
from app.ai_limits import PromptSizeError, require_source_size
from app.config_cache import get_content_language
from app.schemas.models import ResumeData
from app.schemas.writing import (
    WritingChange,
    WritingCheckRequest,
    WritingImproveRequest,
    WritingImproveResponse,
)
from app.schemas.writing_report import WritingReport
from app.services.billing import require_request_ai_access
from app.services.progress import tracked_progress
from app.services.resume_preservation import finalize_ai_resume
from app.services.writing_loop import finalized_writing_report, run_writing_loop
from app.services.writing_quality import (
    detect_resume_language,
    iter_writing_units,
    writing_report,
)

logger = logging.getLogger(__name__)

router = APIRouter(route_class=AIOperationRoute, prefix="/writing", tags=["Writing"])


def _changes(before: dict[str, Any], after: dict[str, Any]) -> list[WritingChange]:
    old = dict(iter_writing_units(before))
    new = dict(iter_writing_units(after))
    changes: list[WritingChange] = []
    handled_prefixes: set[str] = set()
    for section in ("workExperience", "personalProjects"):
        before_entries = before.get(section, [])
        after_entries = after.get(section, [])
        if not isinstance(before_entries, list) or not isinstance(after_entries, list):
            continue
        for entry_index, (old_entry, new_entry) in enumerate(
            zip(before_entries, after_entries, strict=False)
        ):
            if not isinstance(old_entry, dict) or not isinstance(new_entry, dict):
                continue
            old_rows = old_entry.get("description", [])
            new_rows = new_entry.get("description", [])
            if not isinstance(old_rows, list) or not isinstance(new_rows, list):
                continue
            if len(old_rows) == len(new_rows):
                continue
            prefix = f"{section}[{entry_index}].description["
            handled_prefixes.add(prefix)
            matcher = SequenceMatcher(a=old_rows, b=new_rows, autojunk=False)
            for (
                operation,
                old_start,
                old_end,
                new_start,
                new_end,
            ) in matcher.get_opcodes():
                if operation == "equal":
                    continue
                row_index = (
                    old_start if old_start < len(old_rows) else max(0, old_start - 1)
                )
                path = f"{section}[{entry_index}].description[{row_index}]"
                changes.append(
                    WritingChange(
                        path=path,
                        before="\n".join(
                            str(row) for row in old_rows[old_start:old_end]
                        ),
                        after="\n".join(
                            str(row) for row in new_rows[new_start:new_end]
                        ),
                    )
                )

    changes.extend(
        WritingChange(path=path, before=old[path], after=text)
        for path, text in new.items()
        if path in old
        and old[path] != text
        and not any(path.startswith(prefix) for prefix in handled_prefixes)
    )
    return changes


@router.post("/check", response_model=WritingReport)
async def check_writing_endpoint(request: WritingCheckRequest) -> WritingReport:
    """Score a resume's writing with the code rules (no AI call)."""
    source = request.resume_data.model_dump()
    language = detect_resume_language(source, get_content_language())
    return writing_report(source, language, request.job_keywords)


@router.post(
    "/improve",
    response_model=WritingImproveResponse,
    dependencies=[Depends(require_request_ai_access)],
)
async def improve_writing_endpoint(
    request: WritingImproveRequest,
) -> WritingImproveResponse:
    """Critique a resume and rewrite its weak lines, without adding facts.

    Works on unsaved Builder data and saves nothing: the client applies the
    result to its editor and saves through the normal update.
    """
    source = request.resume_data.model_dump()
    require_source_size(source)
    language = detect_resume_language(source, get_content_language())
    with tracked_progress(request.progress_id, "critique_writing") as progress:
        try:
            loop = await asyncio.wait_for(
                run_writing_loop(
                    source, language=language, progress=progress, raise_errors=True
                ),
                timeout=remaining_timeout(),
            )
        except (AIOperationDeadlineExceeded, PromptSizeError):
            raise
        except asyncio.TimeoutError as e:
            raise HTTPException(
                status_code=504,
                detail="Improving the writing timed out. Please try again.",
            ) from e
        except Exception as e:
            logger.error("Improve writing failed: %s", e)
            raise HTTPException(
                status_code=500,
                detail="Failed to improve the writing. Please try again.",
            ) from e
    improved = ResumeData.model_validate(
        finalize_ai_resume(source, loop.data, allow_restructured_rows=True)
    ).model_dump()
    writing = finalized_writing_report(loop.report, improved, language, source)
    if request.job_keywords:
        writing = writing.model_copy(
            update={
                "keyword_coverage": writing_report(
                    improved, language, request.job_keywords
                ).keyword_coverage
            }
        )
    return WritingImproveResponse(
        improved_data=ResumeData.model_validate(improved),
        writing=writing,
        changes=_changes(source, improved),
    )
