"""Durable batch creation and read API contracts."""

from httpx import ASGITransport, AsyncClient

from app.database import Database
from app.main import app


async def test_batch_creation_persists_order_and_returns_a_restorable_snapshot(
    isolated_db: Database,
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    payload = {
        "resume_id": master["resume_id"],
        "prompt_id": "heavy",
        "max_pages": 2,
        "rate_limit_seconds": 0,
        "offers": [
            {
                "source_url": "https://example.com/jobs/first",
                "job_description": "First role: Python and APIs.",
                "role": "First role",
                "company": "Example A",
                "job_req_id": "A-1",
            },
            {
                "source_url": "https://example.com/jobs/second",
                "job_description": "Second role: data systems.",
                "role": "Second role",
                "company": "Example B",
                "job_req_id": "B-2",
            },
        ],
    }

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/api/v1/jobs/queue/batches", json=payload)

    assert created.status_code == 200, created.text
    snapshot = created.json()
    assert snapshot["status"] == "pending"
    assert snapshot["active_index"] == 0
    assert [offer["role"] for offer in snapshot["offers"]] == [
        "First role",
        "Second role",
    ]
    assert [offer["position"] for offer in snapshot["offers"]] == [0, 1]

    stored = await isolated_db.get_queue_batch(snapshot["batch_id"])
    assert stored is not None
    assert stored["offers"][1]["job_description"] == "Second role: data systems."

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        restored = await client.get(
            f"/api/v1/jobs/queue/batches/{snapshot['batch_id']}"
        )

    assert restored.status_code == 200, restored.text
    assert restored.json() == snapshot


async def test_batch_answer_checkpoint_survives_readback(isolated_db: Database) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "answer-batch",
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
                "questions": [{"id": "q1", "question": "Used Python?"}],
                "answers": [],
                "analysis": {},
                "fingerprint": "f" * 64,
                "queue_item_id": None,
                "error": None,
            }
        ],
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.put(
            f"/api/v1/jobs/queue/batches/{batch['batch_id']}/offers/0/answers",
            json={
                "answers": [
                    {
                        "id": "q1",
                        "keyword": "Python",
                        "level": "used",
                        "context": "Built services",
                    }
                ]
            },
        )

    assert response.status_code == 200, response.text
    restored = await isolated_db.get_queue_batch(batch["batch_id"])
    assert restored is not None
    assert restored["status"] == "pending"
    assert restored["offers"][0]["status"] == "ready"
    assert restored["offers"][0]["answers"][0]["context"] == "Built services"


async def test_manual_retry_reactivates_only_a_failed_offer(
    isolated_db: Database, monkeypatch
) -> None:
    master = await isolated_db.create_resume(
        content="Synthetic resume", is_master=True, processing_status="ready"
    )
    batch = await isolated_db.create_queue_batch(
        "retry-batch",
        resume_id=master["resume_id"],
        status="completed",
        active_index=2,
        prompt_id="default",
        max_pages=2,
        rate_limit_seconds=0,
        heavy_strength="safe",
        offers=[
            {
                "position": 0,
                "job_description": "Failed role",
                "role": "Engineer",
                "company": "Example",
                "job_req_id": "",
                "source_url": "",
                "status": "failed",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": "retry-batch_0",
                "error": "failed|provider",
            },
            {
                "position": 1,
                "job_description": "Completed role",
                "role": "Analyst",
                "company": "Example B",
                "job_req_id": "",
                "source_url": "",
                "status": "completed",
                "questions": [],
                "answers": [],
                "analysis": None,
                "fingerprint": None,
                "queue_item_id": "retry-batch_1",
                "error": None,
            },
        ],
    )
    await isolated_db.create_queue_item(
        item_id="retry-batch_0",
        resume_id=master["resume_id"],
        job_description="Failed role",
    )
    await isolated_db.update_queue_item(
        "retry-batch_0", {"status": "failed", "error": "failed|provider"}
    )
    await isolated_db.create_queue_item(
        item_id="retry-batch_1",
        resume_id=master["resume_id"],
        job_description="Completed role",
    )
    await isolated_db.update_queue_item("retry-batch_1", {"status": "completed"})

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/v1/jobs/queue/batches/{batch['batch_id']}/offers/0/retry"
        )

    assert response.status_code == 200, response.text
    restored = await isolated_db.get_queue_batch(batch["batch_id"])
    assert restored is not None
    assert restored["status"] == "pending"
    assert restored["active_index"] == 0
    assert restored["offers"][0]["status"] == "processing"
    retried_item = await isolated_db.get_queue_item("retry-batch_0")
    assert retried_item is not None
    assert retried_item["status"] == "pending"
    assert retried_item["error"] is None

    from app.services.queue_worker import QueueManager

    manager = QueueManager()

    async def succeed(_item):
        return {"resume_id": "tailored-after-retry", "title": "Engineer"}

    monkeypatch.setattr(manager, "_tailor", succeed)
    await manager._process_item(retried_item)
    await manager.drain_batches()
    await manager.drain_batches()
    await manager.drain_batches()

    finished = await isolated_db.get_queue_batch(batch["batch_id"])
    assert finished is not None
    assert finished["status"] == "completed"
    assert finished["offers"][0]["status"] == "completed"
    assert finished["offers"][0]["tailored_resume_id"] == "tailored-after-retry"
