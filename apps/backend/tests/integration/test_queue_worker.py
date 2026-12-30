"""The tailoring queue worker against the real per-test database, with a stub pipeline."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.database import Database, DatabaseBusyError
from app.services import queue_worker
from app.services.queue_worker import QueueManager

Pipeline = Callable[..., Awaitable[tuple[Any, ...]]]


@pytest.fixture
def calls() -> list[dict[str, Any]]:
    return []


@pytest.fixture
def stub_pipeline(
    monkeypatch: pytest.MonkeyPatch, calls: list[dict[str, Any]]
) -> Callable[[Pipeline], None]:
    """Replace the LLM pipeline; the default records the call and returns a resume."""

    async def succeed(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        calls.append(
            {
                "resume_id": resume_id,
                "job_id": job_id,
                "prompt_id": prompt_id,
                "max_pages": max_pages,
                "progress_id": progress_id,
            }
        )
        return (
            {"resume_id": f"tailored-{len(calls)}", "title": "Dev @ Co"},
            {},
            [],
            "",
            {},
        )

    def install(pipeline: Pipeline) -> None:
        monkeypatch.setattr("app.routers.resumes.execute_tailoring_pipeline", pipeline)

    install(succeed)
    return install


@pytest.fixture
def cooldowns(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []

    async def record(self: QueueManager, seconds: float) -> None:
        del self
        recorded.append(seconds)

    monkeypatch.setattr(QueueManager, "_cooldown", record)
    return recorded


async def test_drain_tailors_pending_items_oldest_first(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    calls: list[dict[str, Any]],
    cooldowns: list[float],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("INFO", logger="app.services.queue_worker")
    await isolated_db.create_queue_item(
        "q1",
        "r1",
        "First JD",
        rate_limit_seconds=3.0,
        prompt_id="nudge",
        max_pages=2,
    )
    await isolated_db.create_queue_item("q2", "r1", "Second JD", rate_limit_seconds=0)

    await QueueManager().drain()

    first = await isolated_db.get_queue_item("q1")
    second = await isolated_db.get_queue_item("q2")
    assert first is not None and second is not None
    assert [call["job_id"] for call in calls] == [first["job_id"], second["job_id"]]
    assert calls[0]["prompt_id"] == "nudge"
    assert calls[0]["max_pages"] == 2
    assert [call["progress_id"] for call in calls] == ["q1", "q2"]
    assert f"Tailoring queue item q1 starting job {first['job_id']}" in caplog.text
    job = await isolated_db.get_job(first["job_id"])
    assert job is not None
    assert (job["content"], job["resume_id"]) == ("First JD", "r1")
    assert (first["status"], first["tailored_resume_id"], first["title"]) == (
        "completed",
        "tailored-1",
        "Dev @ Co",
    )
    assert (second["status"], second["tailored_resume_id"]) == (
        "completed",
        "tailored-2",
    )
    assert cooldowns == [3.0]


async def test_heavy_strength_survives_queue_and_reaches_pipeline(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
) -> None:
    received: list[str] = []

    async def strong_pipeline(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        heavy_strength: str = "safe",
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, job_id, max_pages
        assert prompt_id == "heavy"
        assert progress_id == "q-strong"
        received.append(heavy_strength)
        return ({"resume_id": "tailored-strong", "title": "Strong"}, {}, [], "", {})

    stub_pipeline(strong_pipeline)
    await isolated_db.create_queue_item(
        "q-strong", "r1", "Heavy JD", prompt_id="heavy", heavy_strength="strong"
    )
    await isolated_db.update_queue_item("q-strong", {"status": "processing"})
    await isolated_db.requeue_interrupted_queue_items()
    await QueueManager().drain()
    stored = await isolated_db.get_queue_item("q-strong")
    assert stored is not None and stored["status"] == "completed"
    assert stored["heavy_strength"] == "strong"
    assert received == ["strong"]


async def test_heavy_answers_survive_requeue_and_reach_pipeline(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
) -> None:
    received: list[dict[str, str]] = []

    async def pipeline(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        heavy_strength: str = "safe",
        heavy_answers: list[dict[str, str]] | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, job_id, max_pages, heavy_strength
        assert prompt_id == "heavy"
        assert progress_id == "q-answer"
        received.extend(heavy_answers or [])
        return ({"resume_id": "tailored", "title": "Tailored"}, {}, [], "", {})

    stub_pipeline(pipeline)
    answer = {
        "id": "q1",
        "keyword": "SAP",
        "level": "used",
        "context": "",
        "answer": "I have used SAP in practice.",
    }
    await isolated_db.create_queue_item(
        "q-answer", "r1", "SAP job", prompt_id="heavy", heavy_answers=[answer]
    )
    await isolated_db.update_queue_item("q-answer", {"status": "processing"})
    await isolated_db.requeue_interrupted_queue_items()
    await QueueManager().drain()
    assert received == [answer]
    assert (await isolated_db.get_queue_item("q-answer"))["status"] == "completed"


async def test_failed_item_is_recorded_and_the_queue_moves_on(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
) -> None:
    seen: list[str] = []

    async def fail_first(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, prompt_id, max_pages, progress_id
        seen.append(job_id)
        if len(seen) == 1:
            raise RuntimeError("provider exploded")
        return ({"resume_id": "tailored-ok", "title": None}, {}, [], "", {})

    stub_pipeline(fail_first)
    await isolated_db.create_queue_item("q1", "r1", "First JD")
    await isolated_db.create_queue_item("q2", "r1", "Second JD")

    await QueueManager().drain()

    failed = await isolated_db.get_queue_item("q1")
    done = await isolated_db.get_queue_item("q2")
    assert failed is not None and failed["status"] == "failed"
    assert failed["error"] == "failed|provider exploded"
    assert done is not None and done["status"] == "completed"
    assert cooldowns == [5.0, 5.0]


async def test_final_status_write_is_retried_while_the_database_is_busy(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(queue_worker, "_FINAL_WRITE_BACKOFF_SECONDS", 0)
    real_update = isolated_db.update_queue_item
    busy_writes: list[str] = []

    async def busy_twice(item_id: str, updates: dict[str, Any]) -> Any:
        if updates.get("status") == "completed" and len(busy_writes) < 2:
            busy_writes.append(item_id)
            raise DatabaseBusyError("Database is busy")
        return await real_update(item_id, updates)

    monkeypatch.setattr(isolated_db, "update_queue_item", busy_twice)
    await isolated_db.create_queue_item("q1", "r1", "First JD")

    await QueueManager().drain()

    item = await isolated_db.get_queue_item("q1")
    assert item is not None and item["status"] == "completed"
    assert len(busy_writes) == 2


async def test_deleted_and_finished_items_are_never_claimed(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    calls: list[dict[str, Any]],
    cooldowns: list[float],
) -> None:
    await isolated_db.create_queue_item("gone", "r1", "Deleted JD")
    await isolated_db.delete_queue_item("gone")
    await isolated_db.create_queue_item("done", "r1", "Done JD")
    await isolated_db.update_queue_item("done", {"status": "completed"})

    await QueueManager().drain()

    assert calls == []
    assert cooldowns == []


async def test_recovery_covers_every_interrupted_and_old_pending_item(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    calls: list[dict[str, Any]],
    cooldowns: list[float],
) -> None:
    await isolated_db.create_queue_item("old-pending", "r1", "Old JD")
    await isolated_db.create_queue_item("interrupted", "r1", "Interrupted JD")
    await isolated_db.update_queue_item("interrupted", {"status": "processing"})
    # More finished rows than any list page, all newer than the stranded ones.
    for index in range(105):
        await isolated_db.create_queue_item(f"new-{index:03}", "r1", "Newer JD")
        await isolated_db.update_queue_item(f"new-{index:03}", {"status": "completed"})

    assert await isolated_db.requeue_interrupted_queue_items() == 1
    await QueueManager().drain()

    assert len(calls) == 2
    for item_id in ("old-pending", "interrupted"):
        item = await isolated_db.get_queue_item(item_id)
        assert item is not None and item["status"] == "completed"


async def test_started_worker_recovers_wakes_and_stops(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
) -> None:
    await isolated_db.create_queue_item("interrupted", "r1", "Interrupted JD")
    await isolated_db.update_queue_item("interrupted", {"status": "processing"})
    manager = QueueManager()

    await manager.start()
    try:
        await _wait_for_status(isolated_db, "interrupted", "completed")
        await isolated_db.create_queue_item("later", "r1", "Later JD")
        manager.notify()
        await _wait_for_status(isolated_db, "later", "completed")
    finally:
        await manager.stop()

    assert manager._task is None


async def _wait_for_status(database: Database, item_id: str, status: str) -> None:
    async def poll() -> None:
        while True:
            item = await database.get_queue_item(item_id)
            if item is not None and item["status"] == status:
                return
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout=5)


async def test_shutdown_mid_item_requeues_it_for_the_next_start(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
) -> None:
    entered = asyncio.Event()

    async def hang(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, job_id, prompt_id, max_pages, progress_id
        entered.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    stub_pipeline(hang)
    await isolated_db.create_queue_item("q1", "r1", "First JD")
    drain = asyncio.create_task(QueueManager().drain())
    await asyncio.wait_for(entered.wait(), timeout=5)
    drain.cancel()
    with pytest.raises(asyncio.CancelledError):
        await drain

    item = await isolated_db.get_queue_item("q1")
    assert item is not None
    assert (item["status"], item["error"]) == ("pending", None)
    assert item["job_id"]
    assert cooldowns == []


async def test_reset_stops_the_item_being_tailored_before_clearing(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, cancelled = asyncio.Event(), asyncio.Event()

    async def hang(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, job_id, prompt_id, max_pages, progress_id
        entered.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        raise AssertionError("unreachable")

    stub_pipeline(hang)
    manager = QueueManager()
    # reset_database pauses the process-wide worker; stand in the test's own.
    monkeypatch.setattr(queue_worker, "queue_manager", manager)
    await isolated_db.create_queue_item("q1", "r1", "First JD")
    await manager.start()
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)

        await isolated_db.reset_database()

        # The in-flight tailoring was stopped first, so it cannot save a job or
        # resume into the cleared tables; the worker is running again, idle.
        assert cancelled.is_set()
        assert await isolated_db.get_queue() == []
        assert manager._task is not None
    finally:
        await manager.stop()


async def test_recovered_item_reuses_a_resume_saved_before_the_interruption(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    calls: list[dict[str, Any]],
    cooldowns: list[float],
) -> None:
    job = await isolated_db.create_job("Saved JD", resume_id="r1")
    saved = await isolated_db.create_tailored_resume(
        request_id="req-1",
        original_resume_id="r1",
        job_id=job["job_id"],
        resume_fields={"content": "{}", "title": "Saved @ Co", "is_master": False},
        improvements=[],
    )
    await isolated_db.create_queue_item("q1", "r1", "Saved JD")
    await isolated_db.update_queue_item(
        "q1", {"status": "processing", "job_id": job["job_id"]}
    )

    await isolated_db.requeue_interrupted_queue_items()
    await QueueManager().drain()

    assert calls == []
    item = await isolated_db.get_queue_item("q1")
    assert item is not None
    assert (item["status"], item["tailored_resume_id"], item["title"]) == (
        "completed",
        saved["resume_id"],
        "Saved @ Co",
    )


async def test_each_item_runs_under_the_ai_operation_deadline(
    isolated_db: Database,
    stub_pipeline: Callable[[Pipeline], None],
    cooldowns: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.ai_budget import remaining_timeout
    from app.config import settings

    budgets: list[float] = []

    async def stall(
        *,
        resume_id: str,
        job_id: str,
        prompt_id: str | None,
        max_pages: int | None = None,
        progress_id: str | None = None,
    ) -> tuple:
        del resume_id, job_id, prompt_id, max_pages, progress_id
        budgets.append(remaining_timeout(preferred=60))
        await asyncio.sleep(30)
        raise AssertionError("unreachable")

    stub_pipeline(stall)
    monkeypatch.setattr(settings, "queue_tailor_timeout_seconds", 0.2)
    await isolated_db.create_queue_item("q1", "r1", "First JD")

    await asyncio.wait_for(QueueManager().drain(), timeout=5)

    assert budgets and budgets[0] <= 0.2
    item = await isolated_db.get_queue_item("q1")
    assert item is not None
    assert (item["status"], item["error"]) == ("failed", "timeout")


def _slow_unwinding_worker() -> tuple[asyncio.Task[None], asyncio.Event, asyncio.Event]:
    """A worker that sets ``unwinding`` when cancelled and finishes only after ``release``."""
    unwinding, release = asyncio.Event(), asyncio.Event()

    async def slow_unwind() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            unwinding.set()
            await release.wait()
            raise

    return asyncio.create_task(slow_unwind()), unwinding, release


async def test_cancelled_stop_waits_for_the_worker_then_propagates() -> None:
    """Cancelling stop() must let the worker finish unwinding, then cancel the caller."""
    manager = QueueManager()
    worker, unwinding, release = _slow_unwinding_worker()
    manager._task = worker
    await asyncio.sleep(0)
    stopper = asyncio.create_task(manager.stop())
    await unwinding.wait()
    stopper.cancel()
    try:
        for _ in range(3):
            await asyncio.sleep(0)
        # The worker is still handing its item back, so stop() has not returned.
        assert not stopper.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await stopper
        assert worker.done()
    finally:
        release.set()
        await asyncio.wait({worker}, timeout=1)


async def test_cancelled_pause_still_restarts_the_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A reset cancelled while the worker unwinds must not leave the queue stopped."""

    async def idle(self: QueueManager) -> None:
        del self
        await asyncio.Event().wait()

    monkeypatch.setattr(QueueManager, "_run", idle)
    manager = QueueManager()
    worker, unwinding, release = _slow_unwinding_worker()
    manager._task = worker
    await asyncio.sleep(0)

    async def reset() -> None:
        async with manager.paused():
            raise AssertionError("the reset must not run once it was cancelled")

    resetter = asyncio.create_task(reset())
    await unwinding.wait()
    resetter.cancel()
    release.set()
    try:
        with pytest.raises(asyncio.CancelledError):
            await resetter
        assert worker.done()
        assert manager._task is not None
        assert manager._task is not worker
    finally:
        await manager.stop()


async def test_stop_surfaces_a_worker_crash() -> None:
    """A worker that already died with an error must not be reported as a clean stop."""
    manager = QueueManager()

    async def crash() -> None:
        raise RuntimeError("synthetic worker crash")

    worker = asyncio.create_task(crash())
    await asyncio.wait({worker})
    manager._task = worker

    with pytest.raises(RuntimeError, match="synthetic worker crash"):
        await manager.stop()
    assert manager._task is None
