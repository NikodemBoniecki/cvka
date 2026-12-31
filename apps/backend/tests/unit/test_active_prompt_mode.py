"""The product currently exposes Ronaldinho as its sole tailoring mode."""

import pytest
from pydantic import ValidationError

from app.routers import config, resumes
from app.schemas.models import (
    HeavyPrepareTextRequest,
    ImproveResumeRequest,
    JobQueueAddRequest,
    PromptConfigRequest,
    QueueBatchCreateRequest,
)
from app.services.queue_worker import QueueManager


def test_prompt_config_exposes_only_ronaldinho() -> None:
    options = config._get_prompt_options()
    assert [option.id for option in options] == ["ronaldinho"]


def test_legacy_default_prompt_is_normalized_to_ronaldinho(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(resumes, "_load_config", lambda: {"default_prompt_id": "heavy"})
    assert resumes._get_default_prompt_id() == "ronaldinho"


@pytest.mark.parametrize("prompt_id", ["heavy", "heavy_plus", "nudge", "full"])
def test_disabled_modes_are_rejected_by_request_models(prompt_id: str) -> None:
    with pytest.raises(ValidationError):
        ImproveResumeRequest(resume_id="resume", job_id="job", prompt_id=prompt_id)
    with pytest.raises(ValidationError):
        JobQueueAddRequest(
            resume_id="resume", job_description="Offer", prompt_id=prompt_id
        )
    with pytest.raises(ValidationError):
        HeavyPrepareTextRequest(
            resume_id="resume", job_description="Offer", prompt_id=prompt_id
        )
    with pytest.raises(ValidationError):
        PromptConfigRequest(default_prompt_id=prompt_id)
    with pytest.raises(ValidationError):
        QueueBatchCreateRequest(
            resume_id="resume",
            prompt_id=prompt_id,
            offers=[{"job_description": "Offer"}],
        )


def test_queue_batch_defaults_to_ronaldinho() -> None:
    request = QueueBatchCreateRequest(
        resume_id="resume", offers=[{"job_description": "Offer"}]
    )
    assert request.prompt_id == "ronaldinho"

    with pytest.raises(ValidationError):
        QueueBatchCreateRequest(
            resume_id="resume",
            prompt_id="heavy",
            offers=[{"job_description": "Offer"}],
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt_id", ["heavy", "heavy_plus"])
async def test_worker_stops_legacy_batches_before_model_work(prompt_id: str) -> None:
    worker = QueueManager()
    with pytest.raises(RuntimeError, match="disabled.*Ronaldinho"):
        await worker._advance_batch({"batch_id": "legacy", "prompt_id": prompt_id})


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt_id", ["heavy", "heavy_plus"])
async def test_worker_stops_legacy_items_before_model_work(prompt_id: str) -> None:
    worker = QueueManager()
    with pytest.raises(RuntimeError, match="disabled.*Ronaldinho"):
        await worker._tailor({"item_id": "legacy", "prompt_id": prompt_id})
