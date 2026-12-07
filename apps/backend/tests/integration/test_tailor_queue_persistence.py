"""The Tailor form stores work before the browser leaves the page."""

import json
from unittest.mock import MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app


async def test_tailor_submission_is_durable_and_keeps_its_page_limit(
    isolated_db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    resume_data = {"personalInfo": {"name": "Ada"}}
    resume = await isolated_db.create_resume(
        content=json.dumps(resume_data),
        content_type="json",
        is_master=True,
        processing_status="ready",
        processed_data=resume_data,
    )
    notify = MagicMock()
    monkeypatch.setattr("app.routers.jobs.queue_manager.notify", notify)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume["resume_id"],
                "job_description": "Backend engineer role focused on Python services.",
                "prompt_id": "keywords",
                "max_pages": 2,
                "rate_limit_seconds": 0,
            },
        )

    assert response.status_code == 200, response.text
    queued = response.json()
    assert queued["status"] == "pending"
    assert queued["max_pages"] == 2
    stored = await isolated_db.get_queue_item(queued["item_id"])
    assert stored is not None
    assert stored["status"] == "pending"
    assert stored["max_pages"] == 2
    notify.assert_called_once_with()
