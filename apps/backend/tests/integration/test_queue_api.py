"""Tailoring queue endpoints and storage against the real per-test database."""

import json
from unittest.mock import MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.database import Database, DatabaseBusyError
from app.main import app
from tests.db_helpers import hold_writer
from tests.integration.test_storage_busy_writes import (  # noqa: F401 - fixture
    fast_busy_database,
)

JOB_DESCRIPTION = (
    "Job Title: Fullstack Dev\nCompany: Stripe\nReq ID: REQ-42\n"
    "Build payment APIs in Python."
)


@pytest.fixture
def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def enqueue(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock = MagicMock()
    monkeypatch.setattr("app.routers.jobs.queue_manager.notify", mock)
    return mock


async def _master(database: Database) -> str:
    row = await database.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    return row["resume_id"]


async def test_parse_metadata_endpoint(client: AsyncClient) -> None:
    async with client:
        resp = await client.post(
            "/api/v1/jobs/parse-metadata",
            json={
                "job_description": "Job Title: Staff Engineer\nCompany: Acme Corp\n"
                "Req ID: REQ-9988\nDetails here..."
            },
        )
    assert resp.status_code == 200
    assert resp.json() == {
        "role": "Staff Engineer",
        "company": "Acme Corp",
        "job_req_id": "REQ-9988",
    }


async def test_parse_metadata_rejects_an_oversized_description_unparsed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.ai_limits import MAX_JOB_CHARACTERS

    parse = MagicMock(return_value={})
    monkeypatch.setattr("app.routers.jobs.extract_job_details", parse)
    async with client:
        too_big = await client.post(
            "/api/v1/jobs/parse-metadata",
            json={"job_description": "x" * (MAX_JOB_CHARACTERS + 1)},
        )
        at_limit = await client.post(
            "/api/v1/jobs/parse-metadata",
            json={"job_description": "x" * MAX_JOB_CHARACTERS},
        )
    assert too_big.status_code == 422
    assert at_limit.status_code == 200
    parse.assert_called_once()


async def test_add_persists_detected_metadata_and_wakes_worker(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient
) -> None:
    resume_id = await _master(isolated_db)
    async with client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "max_pages": 2,
            },
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["role"], body["company"], body["job_req_id"]) == (
        "Fullstack Dev",
        "Stripe",
        "REQ-42",
    )
    assert body["status"] == "pending"
    assert body["max_pages"] == 2
    stored = await isolated_db.get_queue_item(body["item_id"])
    assert stored is not None
    assert stored["job_description"] == JOB_DESCRIPTION
    assert stored["max_pages"] == 2
    enqueue.assert_called_once_with()


async def test_heavy_strength_is_validated_and_persisted(
    isolated_db: Database,
    enqueue: MagicMock,
    client: AsyncClient,
    sample_resume: dict,
) -> None:
    from app.services.heavy_grounding import source_fingerprint
    from tests.integration.test_ai_preservation_api import _seed

    resume_id, _ = await _seed(isolated_db, sample_resume)
    resume = await isolated_db.get_resume(resume_id)
    assert resume is not None
    fingerprint = source_fingerprint(resume["processed_data"], JOB_DESCRIPTION)
    async with client:
        invalid = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "prompt_id": "heavy",
                "heavy_strength": "reckless",
            },
        )
        strong = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "prompt_id": "heavy",
                "heavy_strength": "strong",
                "heavy_source_fingerprint": fingerprint,
                "heavy_answers": [
                    {
                        "id": "q1",
                        "keyword": "SAP",
                        "level": "basic",
                        "context": "Reporting",
                    }
                ],
            },
        )
    assert invalid.status_code == 422
    assert strong.status_code == 200, strong.text
    assert strong.json()["heavy_strength"] == "strong"
    stored = await isolated_db.get_queue_item(strong.json()["item_id"])
    assert stored is not None and stored["heavy_strength"] == "strong"
    enqueue.assert_called_once_with()


async def test_heavy_answers_are_bound_to_source_saved_and_queued(
    isolated_db: Database,
    enqueue: MagicMock,
    client: AsyncClient,
    sample_resume: dict,
) -> None:
    from app.services.heavy_grounding import source_fingerprint
    from tests.integration.test_ai_preservation_api import _seed

    resume_id, _ = await _seed(isolated_db, sample_resume)
    description = "IT Specialist: SAP and Python"
    source = (await isolated_db.get_resume(resume_id))["processed_data"]
    fingerprint = source_fingerprint(source, description)
    payload = {
        "resume_id": resume_id,
        "job_description": description,
        "prompt_id": "heavy",
        "heavy_strength": "strong",
        "heavy_source_fingerprint": fingerprint,
        "heavy_answers": [
            {
                "id": "q1",
                "keyword": "SAP",
                "level": "used",
                "context": "Daily reporting",
            }
        ],
    }
    async with client:
        stale = await client.post(
            "/api/v1/jobs/queue",
            json={**payload, "heavy_source_fingerprint": "0" * 64},
        )
        accepted = await client.post("/api/v1/jobs/queue", json=payload)
    assert stale.status_code == 409
    assert accepted.status_code == 200, accepted.text
    stored = await isolated_db.get_queue_item(accepted.json()["item_id"])
    assert stored is not None
    assert stored["heavy_answers"] == [
        {
            "id": "q1",
            "keyword": "SAP",
            "level": "used",
            "context": "Daily reporting",
            "answer": "I have used SAP in practice. Daily reporting",
        }
    ]
    confirmed = (await isolated_db.get_resume(resume_id))["confirmed_skills"]
    assert confirmed == [
        {"keyword": "SAP", "level": "used", "context": "Daily reporting"}
    ]
    enqueue.assert_called_once_with()


async def test_queue_accepts_more_than_four_confirmed_answers(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient, sample_resume: dict
) -> None:
    from app.services.heavy_grounding import source_fingerprint
    from tests.integration.test_ai_preservation_api import _seed

    resume_id, _ = await _seed(isolated_db, sample_resume)
    requirements = [f"Tool {index}" for index in range(1, 7)]
    description = "Engineer: " + ", ".join(requirements)
    source = (await isolated_db.get_resume(resume_id))["processed_data"]
    async with client:
        response = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": description,
                "prompt_id": "heavy",
                "heavy_source_fingerprint": source_fingerprint(source, description),
                "heavy_answers": [
                    {"id": f"q{index}", "keyword": term, "level": "used", "context": ""}
                    for index, term in enumerate(requirements, 1)
                ],
            },
        )
    assert response.status_code == 200, response.text
    stored = await isolated_db.get_queue_item(response.json()["item_id"])
    assert len(stored["heavy_answers"]) == 6
    assert len((await isolated_db.get_resume(resume_id))["confirmed_skills"]) == 6
    enqueue.assert_called_once_with()


async def test_heavy_plus_queue_accepts_interview_answers_and_analysis(
    isolated_db: Database,
    enqueue: MagicMock,
    client: AsyncClient,
    sample_resume: dict,
) -> None:
    from app.services.heavy_grounding import source_fingerprint
    from tests.integration.test_ai_preservation_api import _seed

    resume_id, _ = await _seed(isolated_db, sample_resume)
    description = "Senior Engineer: Python, APIs, distributed systems"
    source = (await isolated_db.get_resume(resume_id))["processed_data"]
    analysis = {
        key: []
        for key in (
            "hard_must_have",
            "hard_nice_to_have",
            "soft_skills",
            "responsibilities_and_business_goal",
            "ats_keywords",
            "company_profile",
            "company_culture_and_tone",
            "company_relevant_challenges",
            "resume_strengths",
            "generic_or_weak_copy",
            "irrelevant_or_outdated_content",
            "overlap_points",
            "gaps",
            "company_sources",
        )
    }
    async with client:
        response = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": description,
                "prompt_id": "heavy_plus",
                "heavy_source_fingerprint": source_fingerprint(source, description),
                "heavy_plus_analysis": analysis,
                "heavy_answers": [
                    {
                        "id": f"q{index}",
                        "keyword": f"Skill {index}",
                        "level": "used",
                        "context": f"Used skill {index} in production",
                    }
                    for index in range(1, 6)
                ],
            },
        )

    assert response.status_code == 200, response.text
    stored = await isolated_db.get_queue_item(response.json()["item_id"])
    assert stored is not None
    assert len(stored["heavy_answers"]) == 5
    assert stored["heavy_plus_analysis"] == analysis
    enqueue.assert_called_once_with()


async def test_ronaldinho_queue_requires_and_accepts_activity_context_answers(
    isolated_db: Database,
    enqueue: MagicMock,
    client: AsyncClient,
    sample_resume: dict,
) -> None:
    from app.services.heavy_grounding import source_fingerprint
    from tests.integration.test_ai_preservation_api import _seed

    resume_id, _ = await _seed(isolated_db, sample_resume)
    description = "Senior Engineer: Python, APIs, distributed systems"
    source = (await isolated_db.get_resume(resume_id))["processed_data"]
    analysis = {
        key: []
        for key in (
            "hard_must_have",
            "hard_nice_to_have",
            "soft_skills",
            "responsibilities_and_business_goal",
            "ats_keywords",
            "company_profile",
            "company_culture_and_tone",
            "company_relevant_challenges",
            "resume_strengths",
            "generic_or_weak_copy",
            "irrelevant_or_outdated_content",
            "overlap_points",
            "gaps",
            "company_sources",
        )
    }
    payload = {
        "resume_id": resume_id,
        "job_description": description,
        "prompt_id": "ronaldinho",
        "heavy_source_fingerprint": source_fingerprint(source, description),
        "heavy_plus_analysis": analysis,
        "heavy_answers": [
            {
                "id": "q1",
                "keyword": "Kubernetes",
                "activities": ["Built REST APIs serving 50K requests/day"],
                "context_ids": ["workExperience:0"],
                "none": False,
            }
        ],
    }
    async with client:
        malformed = await client.post(
            "/api/v1/jobs/queue",
            json={
                **payload,
                "heavy_answers": [
                    {
                        "id": "q1",
                        "keyword": "Kubernetes",
                        "level": "used",
                        "context": "",
                    }
                ],
            },
        )
        accepted = await client.post("/api/v1/jobs/queue", json=payload)

    assert malformed.status_code == 409
    assert malformed.json()["detail"] == "Unknown RONALDINHO activity selection"
    assert accepted.status_code == 200, accepted.text
    stored = await isolated_db.get_queue_item(accepted.json()["item_id"])
    assert stored is not None
    assert stored["heavy_answers"] == payload["heavy_answers"]
    assert stored["heavy_plus_analysis"] == analysis
    enqueue.assert_called_once_with()


async def test_add_prefers_user_metadata_over_detection(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient
) -> None:
    resume_id = await _master(isolated_db)
    async with client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "role": "Platform Engineer",
                "company": "  ",
            },
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["role"] == "Platform Engineer"
    assert resp.json()["company"] == "Stripe"


async def test_add_rejects_unknown_resume_and_blank_description(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient
) -> None:
    resume_id = await _master(isolated_db)
    async with client:
        missing = await client.post(
            "/api/v1/jobs/queue",
            json={"resume_id": "nope", "job_description": JOB_DESCRIPTION},
        )
        blank = await client.post(
            "/api/v1/jobs/queue",
            json={"resume_id": resume_id, "job_description": "   "},
        )
    assert missing.status_code == 404
    assert blank.status_code == 400
    assert await isolated_db.get_queue() == []
    enqueue.assert_not_called()


async def test_list_filters_by_resume_newest_first(
    isolated_db: Database, client: AsyncClient
) -> None:
    first = await isolated_db.create_queue_item("q1", "r1", "JD one")
    second = await isolated_db.create_queue_item("q2", "r1", "JD two")
    await isolated_db.create_queue_item("q3", "r2", "JD three")
    async with client:
        resp = await client.get("/api/v1/jobs/queue", params={"resume_id": "r1"})
    assert resp.status_code == 200
    ids = [item["item_id"] for item in resp.json()]
    assert set(ids) == {first["item_id"], second["item_id"]}
    assert ids == [
        item["item_id"] for item in await isolated_db.get_queue(resume_id="r1")
    ]


async def test_delete_and_clear_remove_rows(
    isolated_db: Database, client: AsyncClient
) -> None:
    await isolated_db.create_queue_item("q1", "r1", "JD one")
    await isolated_db.create_queue_item("q2", "r1", "JD two")
    await isolated_db.update_queue_item("q2", {"status": "completed"})
    async with client:
        deleted = await client.delete("/api/v1/jobs/queue/q1")
        missing = await client.delete("/api/v1/jobs/queue/q1")
        cleared = await client.delete(
            "/api/v1/jobs/queue", params={"status": "completed"}
        )
    assert deleted.status_code == 200
    assert missing.status_code == 404
    assert cleared.json() == {"cleared_count": 1}
    assert await isolated_db.get_queue() == []


async def test_failed_queue_item_can_be_retried_with_its_existing_settings(
    isolated_db: Database, client: AsyncClient, enqueue: MagicMock
) -> None:
    item = await isolated_db.create_queue_item(
        "q-retry", "r1", JOB_DESCRIPTION, prompt_id="ronaldinho", max_pages=2
    )
    await isolated_db.update_queue_item(
        item["item_id"], {"status": "failed", "error": "failed"}
    )

    async with client:
        retried = await client.post(f"/api/v1/jobs/queue/{item['item_id']}/retry")
        invalid = await client.post(f"/api/v1/jobs/queue/{item['item_id']}/retry")

    assert retried.status_code == 200
    assert retried.json()["status"] == "pending"
    assert retried.json()["error"] is None
    assert retried.json()["prompt_id"] == "ronaldinho"
    assert retried.json()["max_pages"] == 2
    assert invalid.status_code == 409
    enqueue.assert_called_once()


async def test_update_ignores_unknown_and_primary_key_fields(
    isolated_db: Database,
) -> None:
    await isolated_db.create_queue_item("q1", "r1", "JD one")
    updated = await isolated_db.update_queue_item(
        "q1", {"item_id": "other", "status": "failed", "bogus": 1}
    )
    assert updated is not None
    assert updated["item_id"] == "q1"
    assert updated["status"] == "failed"
    assert await isolated_db.update_queue_item("missing", {"status": "failed"}) is None


async def test_queue_writes_take_the_write_reservation(
    fast_busy_database: Database,
) -> None:
    database = fast_busy_database
    await database.create_queue_item("q1", "r1", "JD one")
    async with database._session() as writer:
        await hold_writer(writer)
        with pytest.raises(DatabaseBusyError):
            await database.create_queue_item("q2", "r1", "JD two")
        with pytest.raises(DatabaseBusyError):
            await database.update_queue_item("q1", {"status": "failed"})
        with pytest.raises(DatabaseBusyError):
            await database.clear_queue()
    stored = await database.get_queue_item("q1")
    assert stored is not None and stored["status"] == "pending"
    assert [item["item_id"] for item in await database.get_queue()] == ["q1"]


async def test_contended_add_returns_503(
    fast_busy_database: Database, enqueue: MagicMock, client: AsyncClient
) -> None:
    resume_id = await _master(fast_busy_database)
    async with client:
        async with fast_busy_database._session() as writer:
            await hold_writer(writer)
            resp = await client.post(
                "/api/v1/jobs/queue",
                json={"resume_id": resume_id, "job_description": JOB_DESCRIPTION},
            )
    assert resp.status_code == 503
    assert resp.headers["retry-after"] == "1"
    assert await fast_busy_database.get_queue() == []
    enqueue.assert_not_called()


async def test_reset_database_clears_the_queue(isolated_db: Database) -> None:
    await isolated_db.create_queue_item("q1", "r1", "JD one")
    await isolated_db.reset_database()
    assert await isolated_db.get_queue() == []


@pytest.mark.parametrize("cooldown", [-1, 60.5, 86400])
async def test_add_rejects_cooldowns_outside_zero_to_sixty_seconds(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient, cooldown: float
) -> None:
    resume_id = await _master(isolated_db)
    async with client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "rate_limit_seconds": cooldown,
            },
        )
    assert resp.status_code == 422
    assert await isolated_db.get_queue() == []
    enqueue.assert_not_called()


@pytest.mark.parametrize("cooldown", ["1e400", "Infinity", "NaN"])
async def test_add_never_queues_a_non_finite_cooldown(
    isolated_db: Database, enqueue: MagicMock, cooldown: str
) -> None:
    resume_id = await _master(isolated_db)
    body = json.dumps({"resume_id": resume_id, "job_description": JOB_DESCRIPTION})
    # Python's JSON parser accepts these; validation must still refuse them.
    # (FastAPI then cannot echo the non-finite input in its 422 body.)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            content=body[:-1] + f', "rate_limit_seconds": {cooldown}}}',
            headers={"content-type": "application/json"},
        )
    assert resp.status_code != 200
    assert await isolated_db.get_queue() == []
    enqueue.assert_not_called()


@pytest.mark.parametrize("cooldown", [0, 60])
async def test_add_accepts_cooldown_bounds(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient, cooldown: float
) -> None:
    resume_id = await _master(isolated_db)
    async with client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": JOB_DESCRIPTION,
                "rate_limit_seconds": cooldown,
            },
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["rate_limit_seconds"] == cooldown


async def test_add_rejects_an_oversized_job_description_before_queueing(
    isolated_db: Database, enqueue: MagicMock, client: AsyncClient
) -> None:
    from app.ai_limits import MAX_JOB_CHARACTERS

    resume_id = await _master(isolated_db)
    async with client:
        resp = await client.post(
            "/api/v1/jobs/queue",
            json={
                "resume_id": resume_id,
                "job_description": "x" * (MAX_JOB_CHARACTERS + 1),
            },
        )
    assert resp.status_code == 422
    assert await isolated_db.get_queue() == []
    enqueue.assert_not_called()


async def test_the_item_being_tailored_is_neither_deleted_nor_cleared(
    isolated_db: Database, client: AsyncClient
) -> None:
    await isolated_db.create_queue_item("busy", "r1", "JD one")
    await isolated_db.update_queue_item("busy", {"status": "processing"})
    await isolated_db.create_queue_item("waiting", "r1", "JD two")
    async with client:
        refused = await client.delete("/api/v1/jobs/queue/busy")
        cleared = await client.delete("/api/v1/jobs/queue")
    assert refused.status_code == 409
    assert cleared.json() == {"cleared_count": 1}
    assert [item["item_id"] for item in await isolated_db.get_queue()] == ["busy"]


async def test_clear_is_scoped_to_one_master_resume(
    isolated_db: Database, client: AsyncClient
) -> None:
    await isolated_db.create_queue_item("mine-done", "r1", "JD one")
    await isolated_db.update_queue_item("mine-done", {"status": "completed"})
    await isolated_db.create_queue_item("mine-waiting", "r1", "JD two")
    await isolated_db.create_queue_item("theirs-done", "r2", "JD three")
    await isolated_db.update_queue_item("theirs-done", {"status": "completed"})
    async with client:
        completed = await client.delete(
            "/api/v1/jobs/queue", params={"status": "completed", "resume_id": "r1"}
        )
        everything = await client.delete(
            "/api/v1/jobs/queue", params={"resume_id": "r1"}
        )
    assert completed.json() == {"cleared_count": 1}
    assert everything.json() == {"cleared_count": 1}
    assert [item["item_id"] for item in await isolated_db.get_queue()] == [
        "theirs-done"
    ]
