"""Deterministic worker tests for durable Queue batch checkpoints."""

from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app
from app.services.queue_worker import QueueManager


async def test_worker_persists_questions_and_waits_for_answers(
    isolated_db: Database, monkeypatch
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "worker-batch",
        resume_id=master["resume_id"],
        status="pending",
        active_index=0,
        prompt_id="heavy",
        max_pages=2,
        rate_limit_seconds=0,
        heavy_strength="safe",
        offers=[
            {
                "position": 0,
                "job_description": "Python role",
                "role": "Engineer",
                "company": "Example",
                "job_req_id": "",
                "source_url": "",
                "status": "pending",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": None,
                "error": None,
            }
        ],
    )

    async def prepared(_request):
        return {
            "questions": [
                {
                    "id": "q1",
                    "question": "Used Python?",
                    "evidence_scope": "cv_entry",
                }
            ],
            "contexts": [
                {
                    "id": "workExperience:0",
                    "label": "Backend Engineer at Example",
                    "type": "work",
                }
            ],
            "analysis": {},
            "fingerprint": "f" * 64,
        }

    monkeypatch.setattr("app.routers.resumes.prepare_heavy_text", prepared)
    manager = QueueManager()
    await manager.drain_batches()
    await manager.drain_batches()

    restored = await isolated_db.get_queue_batch(batch["batch_id"])
    assert restored is not None
    assert restored["status"] == "waiting_for_answers"
    assert restored["active_index"] == 0
    assert restored["offers"][0]["questions"][0]["id"] == "q1"
    assert restored["offers"][0]["status"] == "waiting_for_answers"
    assert restored["offers"][0]["contexts"] == [
        {
            "id": "workExperience:0",
            "label": "Backend Engineer at Example",
            "type": "work",
        }
    ]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/v1/jobs/queue/batches/{batch['batch_id']}")
    assert response.status_code == 200
    assert response.json()["offers"][0]["contexts"] == restored["offers"][0]["contexts"]


async def test_waiting_batch_is_not_reprepared_during_poll_or_worker_restart(
    isolated_db: Database, monkeypatch
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "restored-waiting",
        resume_id=master["resume_id"],
        status="waiting_for_answers",
        active_index=0,
        prompt_id="heavy",
        max_pages=2,
        rate_limit_seconds=0,
        heavy_strength="safe",
        offers=[
            {
                "position": 0,
                "job_description": "Python role",
                "role": "Engineer",
                "company": "Example",
                "job_req_id": "",
                "source_url": "",
                "status": "waiting_for_answers",
                "questions": [{"id": "q1"}],
                "answers": [],
                "analysis": {},
                "fingerprint": "f" * 64,
                "queue_item_id": None,
                "error": None,
            }
        ],
    )

    async def unexpected_prepare(_request):
        raise AssertionError("restored waiting questions must be reused")

    monkeypatch.setattr("app.routers.resumes.prepare_heavy_text", unexpected_prepare)
    manager = QueueManager()
    await manager.drain_batches()
    await manager.drain_batches()

    restored = await isolated_db.get_queue_batch(batch["batch_id"])
    assert restored is not None
    assert restored["status"] == "waiting_for_answers"
    assert restored["offers"][0]["questions"] == [{"id": "q1"}]
    assert restored["offers"][0]["contexts"] == []

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/v1/jobs/queue/batches/{batch['batch_id']}")
    assert response.status_code == 200
    assert response.json()["offers"][0]["questions"] == [{"id": "q1"}]
    assert response.json()["offers"][0]["contexts"] == []


async def test_worker_links_child_item_and_advances_only_after_completion(
    isolated_db: Database,
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "advance-batch",
        resume_id=master["resume_id"],
        status="pending",
        active_index=0,
        prompt_id="default",
        max_pages=2,
        rate_limit_seconds=0,
        heavy_strength="safe",
        offers=[
            {
                "position": 0,
                "job_description": "Python role",
                "role": "Engineer",
                "company": "Example",
                "job_req_id": "",
                "source_url": "",
                "status": "pending",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": None,
                "error": None,
            },
            {
                "position": 1,
                "job_description": "Data role",
                "role": "Analyst",
                "company": "Example B",
                "job_req_id": "",
                "source_url": "",
                "status": "pending",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": None,
                "error": None,
            },
        ],
    )
    manager = QueueManager()

    await manager.drain_batches()
    first = await isolated_db.get_queue_batch(batch["batch_id"])
    assert first is not None
    assert first["active_index"] == 0
    item_id = first["offers"][0]["queue_item_id"]
    assert item_id == f"{batch['batch_id']}_0"
    assert (await isolated_db.get_queue_item(item_id))["status"] == "pending"

    await isolated_db.update_queue_item(
        item_id, {"status": "completed", "tailored_resume_id": "tailored-1"}
    )
    await manager.drain_batches()
    advanced = await isolated_db.get_queue_batch(batch["batch_id"])
    assert advanced is not None
    assert advanced["active_index"] == 1
    assert advanced["offers"][0]["tailored_resume_id"] == "tailored-1"

    await manager.drain_batches()
    next_item = await isolated_db.get_queue_item(f"{batch['batch_id']}_1")
    assert next_item is not None
    assert next_item["job_description"] == "Data role"


async def test_failed_offer_is_recorded_and_worker_moves_to_next_offer(
    isolated_db: Database,
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "continue-after-fail",
        resume_id=master["resume_id"],
        status="processing",
        active_index=0,
        prompt_id="default",
        max_pages=2,
        rate_limit_seconds=0,
        heavy_strength="safe",
        offers=[
            {
                "position": 0,
                "job_description": "First role",
                "role": "First",
                "company": "Example",
                "job_req_id": "",
                "source_url": "",
                "status": "failed",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": "continue-after-fail_0",
                "error": "failed|provider",
            },
            {
                "position": 1,
                "job_description": "Second role",
                "role": "Second",
                "company": "Example B",
                "job_req_id": "",
                "source_url": "",
                "status": "pending",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": None,
                "error": None,
            },
        ],
    )
    await isolated_db.create_queue_item(
        item_id="continue-after-fail_0",
        resume_id=master["resume_id"],
        job_description="First role",
    )
    await isolated_db.update_queue_item(
        "continue-after-fail_0", {"status": "failed", "error": "failed|provider"}
    )

    manager = QueueManager()
    await manager.drain_batches()
    await manager.drain_batches()

    restored = await isolated_db.get_queue_batch(batch["batch_id"])
    assert restored is not None
    assert restored["status"] == "processing"
    assert restored["active_index"] == 1
    assert restored["offers"][0]["status"] == "failed"
    assert restored["offers"][0]["error"] == "failed|provider"
    assert restored["offers"][1]["status"] == "processing"
    assert restored["offers"][1]["queue_item_id"] == "continue-after-fail_1"
