"""Public route checks for the 30-day non-match AI fair-use window."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.models import BillingAccount
from app.routers import resumes
from app.schemas.writing_report import WritingReport
from app.services.billing import entitlement_snapshot
from app.services.writing_loop import WritingLoopResult


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _grant_ai_access(db: Any, *, is_admin: bool = False) -> None:
    async with db._write_session() as session:
        account = await session.get(BillingAccount, "local")
        if account is None:
            account = BillingAccount(user_id="local")
            session.add(account)
        account.is_admin = is_admin
        account.model_features_expires_at = (
            datetime.now(UTC) + timedelta(days=30)
        ).isoformat()
        await session.commit()


@pytest.mark.asyncio
async def test_non_match_ai_actions_stop_after_ten_completed_actions(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db)
    model_call = AsyncMock(
        return_value=WritingLoopResult(
            data=sample_resume,
            report=WritingReport(score=100),
        )
    )
    monkeypatch.setattr("app.routers.writing.run_writing_loop", model_call)

    async with _client() as client:
        responses = [
            await client.post(
                "/api/v1/writing/improve", json={"resume_data": sample_resume}
            )
            for _ in range(11)
        ]
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert [response.status_code for response in responses] == [200] * 10 + [402]
    assert entitlements.status_code == 200
    assert entitlements.json()["ai_actions_remaining"] == 0
    assert model_call.await_count == 10


@pytest.mark.asyncio
async def test_failed_non_match_action_returns_action_allowance(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db)
    model_call = AsyncMock(
        side_effect=HTTPException(status_code=503, detail="synthetic provider failure")
    )
    monkeypatch.setattr("app.routers.writing.run_writing_loop", model_call)

    async with _client() as client:
        failed = await client.post(
            "/api/v1/writing/improve", json={"resume_data": sample_resume}
        )
        model_call.side_effect = None
        model_call.return_value = WritingLoopResult(
            data=sample_resume,
            report=WritingReport(score=100),
        )
        succeeded = await client.post(
            "/api/v1/writing/improve", json={"resume_data": sample_resume}
        )
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert failed.status_code == 500
    assert succeeded.status_code == 200
    assert entitlements.json()["ai_actions_remaining"] == 9


@pytest.mark.asyncio
async def test_allowlisted_admin_has_unlimited_non_match_actions(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db, is_admin=True)
    model_call = AsyncMock(
        return_value=WritingLoopResult(
            data=sample_resume,
            report=WritingReport(score=100),
        )
    )
    monkeypatch.setattr("app.routers.writing.run_writing_loop", model_call)

    async with _client() as client:
        responses = [
            await client.post(
                "/api/v1/writing/improve", json={"resume_data": sample_resume}
            )
            for _ in range(12)
        ]
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert all(response.status_code == 200 for response in responses)
    assert entitlements.json()["is_admin"] is True
    assert entitlements.json()["ai_actions_remaining"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("usage", "remaining_field"),
    [
        ({"prompt_tokens": 100_001, "completion_tokens": 0}, "ai_input_tokens_remaining"),
        ({"prompt_tokens": 0, "completion_tokens": 20_001}, "ai_output_tokens_remaining"),
        (
            {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "server_tool_use_details": {"web_search_requests": 6},
            },
            "ai_web_searches_remaining",
        ),
    ],
    ids=["input-token-cap", "output-token-cap", "web-search-cap"],
)
async def test_aggregate_window_caps_block_the_next_user_action(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
    usage: dict[str, Any],
    remaining_field: str,
) -> None:
    from app.services.ai_fair_use import record_ai_model_response

    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db)

    async def record_then_succeed(*args: Any, **kwargs: Any) -> WritingLoopResult:
        await record_ai_model_response(SimpleNamespace(usage=usage))
        return WritingLoopResult(
            data=sample_resume,
            report=WritingReport(score=100),
        )

    model_call = AsyncMock(side_effect=record_then_succeed)
    monkeypatch.setattr("app.routers.writing.run_writing_loop", model_call)

    async with _client() as client:
        first = await client.post(
            "/api/v1/writing/improve", json={"resume_data": sample_resume}
        )
        second = await client.post(
            "/api/v1/writing/improve", json={"resume_data": sample_resume}
        )
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert first.status_code == 200, first.text
    assert second.status_code == 402, second.text
    assert entitlements.json()[remaining_field] == 0
    assert model_call.await_count == 1
    assert entitlements.json()["ai_quota_window_ends_at"]


@pytest.mark.asyncio
async def test_heavy_preparation_reserves_and_replays_one_match_operation(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db)
    resume = await isolated_db.create_resume(
        content="Synthetic CV for preparation",
        processed_data=sample_resume,
        processing_status="ready",
    )
    keywords = {
        "role": "Platform Engineer",
        "required_skills": ["Python"],
        "preferred_skills": [],
        "keywords": ["Python"],
    }
    extract = AsyncMock(return_value=keywords)
    interview = AsyncMock(return_value={"questions": [], "analysis": {}})
    monkeypatch.setattr(resumes, "extract_job_keywords", extract)
    monkeypatch.setattr(resumes, "prepare_heavy_plus_interview", interview)
    payload = {
        "resume_id": resume["resume_id"],
        "job_description": "Synthetic job description for Platform Engineer.",
        "prompt_id": "ronaldinho",
        "progress_id": "stable-preparation-operation",
    }

    async with _client() as client:
        first = await client.post(
            "/api/v1/resumes/improve/heavy/prepare-text", json=payload
        )
        replay = await client.post(
            "/api/v1/resumes/improve/heavy/prepare-text", json=payload
        )
        queued = await client.post(
            "/api/v1/jobs/tailor",
            json={
                "operation_id": "stable-preparation-operation",
                "resume_id": resume["resume_id"],
                "job_description": payload["job_description"],
                "prompt_id": "ronaldinho",
                "heavy_answers": [],
                "heavy_plus_analysis": {"interview_questions": []},
                "heavy_source_fingerprint": first.json()["fingerprint"],
            },
        )
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert first.status_code == 200, first.text
    assert replay.status_code == 200, replay.text
    assert first.json() == replay.json()
    assert first.json()["match_operation_id"] == "stable-preparation-operation"
    assert queued.status_code == 200, queued.text
    assert queued.json()["item_id"] == "stable-preparation-operation"
    extract.assert_awaited_once()
    interview.assert_awaited_once()
    assert entitlements.json()["trial_matches_remaining"] == 2


@pytest.mark.asyncio
async def test_ai_access_entitlement_exposes_active_quota_window_expiry(
    isolated_db: Any,
) -> None:
    await _grant_ai_access(isolated_db)

    snapshot = await entitlement_snapshot(isolated_db, "local")

    assert snapshot["ai_actions_remaining"] == 10
    assert snapshot["ai_input_tokens_remaining"] == 100_000
    assert snapshot["ai_output_tokens_remaining"] == 20_000
    assert snapshot["ai_web_searches_remaining"] == 5
    assert snapshot["ai_quota_window_starts_at"]
    assert snapshot["ai_quota_window_ends_at"]


@pytest.mark.asyncio
async def test_cancelling_unqueued_preparation_returns_its_match_credit(
    isolated_db: Any,
    monkeypatch: pytest.MonkeyPatch,
    sample_resume: dict[str, Any],
) -> None:
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)
    await _grant_ai_access(isolated_db)
    resume = await isolated_db.create_resume(
        content="Synthetic CV for preparation cancellation",
        processed_data=sample_resume,
        processing_status="ready",
    )
    monkeypatch.setattr(
        resumes,
        "extract_job_keywords",
        AsyncMock(
            return_value={
                "role": "Platform Engineer",
                "required_skills": ["Python"],
                "preferred_skills": [],
                "keywords": ["Python"],
            }
        ),
    )
    monkeypatch.setattr(
        resumes,
        "prepare_heavy_plus_interview",
        AsyncMock(return_value={"questions": [], "analysis": {}}),
    )

    async with _client() as client:
        prepared = await client.post(
            "/api/v1/resumes/improve/heavy/prepare-text",
            json={
                "resume_id": resume["resume_id"],
                "job_description": "Synthetic job description for Platform Engineer.",
                "prompt_id": "ronaldinho",
                "progress_id": "cancelled-preparation-operation",
            },
        )
        cancelled = await client.post(
            "/api/v1/resumes/improve/heavy/prepare/cancelled-preparation-operation/cancel",
            json={},
        )
        entitlements = await client.get("/api/v1/billing/entitlements")

    assert prepared.status_code == 200, prepared.text
    assert cancelled.status_code == 200, cancelled.text
    assert entitlements.json()["trial_matches_remaining"] == 3
