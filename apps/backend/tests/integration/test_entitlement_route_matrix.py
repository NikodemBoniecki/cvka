"""Public API entitlement matrix for free and non-match model operations.

Expected contract from the product plan:

* ``POST /writing/check`` is deterministic and remains free after AI access expires.
* ``POST /writing/improve`` is model-backed, works during an active AI window, and
  returns 402 once that window expires.
* Resume parsing, enrichment, writing improvement, and standalone generated
  documents use the 30-day AI entitlement and no match credit.
* Ronaldinho question preparation and tailoring use match credits, independent of
  AI-day expiry. Queue reservation owns the credit for the complete match.

This file deliberately tests only public HTTP routes. It is separate from billing
implementation tests so concurrent entitlement work can evolve independently.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models import BillingAccount
from app.routers import enrichment, resume_wizard, resumes
from app.schemas.writing_report import WritingReport
from app.services.billing import (
    BillingLimitError,
    reserve_match,
)
from app.services.writing_loop import WritingLoopResult


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _set_access_window(db: Any, *, active: bool) -> None:
    now = datetime.now(UTC)
    expiry = now + timedelta(days=29) if active else now - timedelta(days=1)
    async with db._write_session() as session:
        account = await session.get(BillingAccount, "local")
        if account is None:
            account = BillingAccount(user_id="local")
            session.add(account)
        account.model_features_expires_at = expiry.isoformat()
        await session.commit()


@pytest.mark.asyncio
async def test_free_account_has_three_lifetime_match_trials(isolated_db: Any) -> None:
    """Expired AI days do not remove the separate free match allowance."""
    await _set_access_window(isolated_db, active=False)
    for index in range(3):
        assert await reserve_match(isolated_db, "local", f"trial-{index}")

    with pytest.raises(BillingLimitError):
        await reserve_match(isolated_db, "local", "trial-over-limit")


@pytest.mark.asyncio
async def test_free_non_model_writing_check_remains_available_after_expiry(
    isolated_db: Any, monkeypatch: pytest.MonkeyPatch, sample_resume: dict[str, Any]
) -> None:
    """The code-only checker is free even when non-match model access has expired."""
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _set_access_window(isolated_db, active=False)

    async with _client() as client:
        response = await client.post(
            "/api/v1/writing/check", json={"resume_data": sample_resume}
        )

    assert response.status_code == 200, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize("active", [True, False], ids=["active", "expired"])
async def test_non_match_model_route_obeys_ai_access_window(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
    active: bool,
) -> None:
    """Writing improvement is allowed while active and blocked after expiry."""
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _set_access_window(isolated_db, active=active)
    model_call = AsyncMock(
        return_value=WritingLoopResult(
            data=sample_resume,
            report=WritingReport(score=100),
        )
    )
    monkeypatch.setattr("app.routers.writing.run_writing_loop", model_call)

    async with _client() as client:
        response = await client.post(
            "/api/v1/writing/improve", json={"resume_data": sample_resume}
        )

    if active:
        assert response.status_code == 200, response.text
        model_call.assert_awaited_once()
    else:
        assert response.status_code == 402, response.text
        model_call.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "route",
    [
        "enrichment-analyze",
        "enrichment-enhance",
        "enrichment-regenerate",
        "cover-letter",
        "outreach",
        "interview-prep",
        "resume-retry",
        "wizard-answer",
    ],
)
async def test_every_live_non_match_model_route_rejects_expired_access(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
    route: str,
) -> None:
    """All live non-match model endpoints reject expired AI access with 402."""
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _set_access_window(isolated_db, active=False)

    model_call = AsyncMock(return_value={})
    if route.startswith("enrichment-"):
        monkeypatch.setattr(enrichment, "complete_json", model_call)
    elif route == "cover-letter":
        monkeypatch.setattr(resumes, "generate_cover_letter", model_call)
    elif route == "outreach":
        monkeypatch.setattr(resumes, "generate_outreach_message", model_call)
    elif route == "interview-prep":
        monkeypatch.setattr(resumes, "generate_interview_prep", model_call)
    elif route == "resume-retry":
        monkeypatch.setattr(resumes, "parse_resume_to_json", model_call)
    else:
        monkeypatch.setattr(resume_wizard, "run_ai_turn", model_call)

    source = await isolated_db.create_resume(
        content="Synthetic resume",
        processed_data=sample_resume,
        processing_status="ready",
    )
    if route == "enrichment-analyze":
        path, payload = f"/api/v1/enrichment/analyze/{source['resume_id']}", None
    elif route == "enrichment-enhance":
        path = "/api/v1/enrichment/enhance"
        payload = {
            "resume_id": source["resume_id"],
            "answers": [
                {
                    "question_id": "q-exp",
                    "answer": "Built a reliable service",
                    "item_id": "exp_0",
                    "question_text": "What did you build?",
                }
            ],
        }
    elif route == "enrichment-regenerate":
        path = "/api/v1/enrichment/regenerate"
        payload = {
            "resume_id": source["resume_id"],
            "items": [
                {
                    "item_id": "exp_0",
                    "item_type": "experience",
                    "title": "Engineer",
                    "current_content": ["Built APIs"],
                }
            ],
            "instruction": "Clarify the result",
        }
    elif route in {"cover-letter", "outreach", "interview-prep"}:
        job = await isolated_db.create_job(
            "Platform Engineer at Acme", source["resume_id"]
        )
        tailored = await isolated_db.create_tailored_resume(
            request_id=f"route-matrix-{route}",
            original_resume_id=source["resume_id"],
            job_id=job["job_id"],
            resume_fields={
                "content": "Tailored synthetic resume",
                "content_type": "json",
                "processing_status": "ready",
                "parent_id": source["resume_id"],
                "processed_data": sample_resume,
            },
            improvements=[],
        )
        path = f"/api/v1/resumes/{tailored['resume_id']}/generate-{route}"
        payload = None
        if route == "cover-letter":
            path = f"/api/v1/resumes/{tailored['resume_id']}/generate-cover-letter"
        elif route == "interview-prep":
            path = f"/api/v1/resumes/{tailored['resume_id']}/generate-interview-prep"
    elif route == "resume-retry":
        path, payload = "/api/v1/resumes/matrix-missing/retry-processing", None
    else:
        path = "/api/v1/resume-wizard/turn"
        payload = {"state": {}, "action": "answer", "answer": {"text": "Built APIs"}}

    async with _client() as client:
        response = (
            await client.post(path, json=payload)
            if payload
            else await client.post(path)
        )

    assert response.status_code == 402, response.text
    model_call.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("prepare_text", [False, True], ids=["saved-job", "pasted-job"])
@pytest.mark.parametrize("has_match_credit", [True, False], ids=["credit", "empty"])
async def test_ronaldinho_question_preparation_uses_match_credits_only(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
    prepare_text: bool,
    has_match_credit: bool,
) -> None:
    """Question prep is allowed after AI-day expiry only when match credit remains."""
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _set_access_window(isolated_db, active=False)
    if not has_match_credit:
        for index in range(3):
            await reserve_match(isolated_db, "local", f"spent-{index}")
    resume = await isolated_db.create_resume(
        content="Synthetic CV for Ronaldinho test",
        processed_data=sample_resume,
        processing_status="ready",
    )
    keywords = {
        "role": "Platform Engineer",
        "required_skills": ["Python"],
        "preferred_skills": [],
        "keywords": ["Python"],
    }
    monkeypatch.setattr(
        resumes, "extract_job_keywords", AsyncMock(return_value=keywords)
    )
    monkeypatch.setattr(
        resumes,
        "prepare_heavy_plus_interview",
        AsyncMock(return_value={"questions": [], "analysis": {}}),
    )

    if prepare_text:
        path = "/api/v1/resumes/improve/heavy/prepare-text"
        payload = {
            "resume_id": resume["resume_id"],
            "job_description": "Synthetic job description for Platform Engineer.",
            "prompt_id": "ronaldinho",
            "progress_id": "synthetic-ronaldinho-prep",
        }
    else:
        job = await isolated_db.create_job(
            "Synthetic job description for Platform Engineer.", resume["resume_id"]
        )
        path = "/api/v1/resumes/improve/heavy/prepare"
        payload = {
            "resume_id": resume["resume_id"],
            "job_id": job["job_id"],
            "prompt_id": "ronaldinho",
            "progress_id": "synthetic-ronaldinho-prep",
        }

    async with _client() as client:
        response = await client.post(path, json=payload)

    if has_match_credit:
        assert response.status_code == 200, response.text
        assert response.json()["questions"] == []
    else:
        assert response.status_code == 402, response.text
