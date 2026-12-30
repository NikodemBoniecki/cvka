"""Live stage of long AI operations, readable by a client-chosen id.

The tailoring flow already records its stage in a plain dict; registering that
dict under the request's ``progress_id`` lets GET /resumes/improve/progress/{id}
stream the real stages while the POST is still running. Single-process state,
like the rest of the app's caches (one uvicorn worker).
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from uuid import uuid4

from app.heavy_timing import HEAVY_TIMING_CONTEXT

_REGISTRY: dict[str, dict[str, str]] = {}
logger = logging.getLogger(__name__)
_MAX_ENTRIES = 256
# A finished entry stays readable this long so a late subscriber sees "done".
_DONE_RETENTION_SECONDS = 30.0
# How long a subscriber waits for the POST to register its id.
_REGISTRATION_WAIT_SECONDS = 15.0
_POLL_SECONDS = 0.25


def get_progress_snapshot(progress_id: str) -> dict[str, object] | None:
    """Return a snapshot for a currently registered in-process operation."""
    entry = _REGISTRY.get(progress_id)
    if entry is None:
        return None
    if isinstance(entry, _TimedProgress):
        return entry.snapshot()
    return {"stage": entry.get("stage", "")}


def _append_timing_trace(record: dict[str, str | int]) -> None:
    """Best-effort append of timing metadata to the local Heavy JSONL trace."""
    try:
        from app.llm import append_heavy_trace

        append_heavy_trace(str(record["progress_id"]), record)
    except Exception:
        logger.warning("Could not append Heavy timing event", exc_info=True)


class _TimedProgress(dict[str, str]):
    """Progress dict that tracks stage durations for SSE and optional telemetry."""

    def __init__(self, progress_id: str | None, stage: str, *, timed: bool) -> None:
        super().__init__(stage=stage)
        self.trace_id = progress_id or uuid4().hex[:12]
        self.timed = timed
        self.started_at = time.perf_counter()
        self.stage_started_at = self.started_at
        self.stage_count = 1
        self.finished = False
        self.completed_stages: list[dict[str, str | int]] = []
        if timed:
            _append_timing_trace(
                {
                    "event": "stage_start",
                    "progress_id": self.trace_id,
                    "stage": stage,
                    "elapsed_ms": 0,
                }
            )
            logger.info(
                f"[heavy-timing] event=stage_start progress_id={self.trace_id} stage={stage}"
            )

    def snapshot(self) -> dict[str, object]:
        """Return the active stage and backend-measured stage durations."""
        elapsed_ms = (
            0
            if self.finished
            else round((time.perf_counter() - self.stage_started_at) * 1000)
        )
        return {
            "stage": self.get("stage", ""),
            "elapsed_ms": elapsed_ms,
            "completed_stages": list(self.completed_stages),
        }

    def __setitem__(self, key: str, value: str) -> None:
        previous = self.get(key)
        if key == "stage" and isinstance(value, str) and previous != value:
            now = time.perf_counter()
            if isinstance(previous, str):
                duration_ms = round((now - self.stage_started_at) * 1000)
                self.completed_stages.append(
                    {"stage": previous, "duration_ms": duration_ms}
                )
                if self.timed:
                    logger.info(
                        "[heavy-timing] event=stage_complete "
                        f"progress_id={self.trace_id} stage={previous} "
                        f"duration_ms={duration_ms}"
                    )
                    _append_timing_trace(
                        {
                            "event": "stage_complete",
                            "progress_id": self.trace_id,
                            "stage": previous,
                            "duration_ms": duration_ms,
                        }
                    )
            super().__setitem__(key, value)
            self.stage_started_at = now
            self.stage_count += 1
            if self.timed:
                context = HEAVY_TIMING_CONTEXT.get()
                if context is not None and context[0] == self.trace_id:
                    HEAVY_TIMING_CONTEXT.set((self.trace_id, value))
                logger.info(
                    f"[heavy-timing] event=stage_start progress_id={self.trace_id} stage={value}"
                )
                _append_timing_trace(
                    {
                        "event": "stage_start",
                        "progress_id": self.trace_id,
                        "stage": value,
                        "elapsed_ms": round((now - self.started_at) * 1000),
                    }
                )
            return
        super().__setitem__(key, value)

    def finish(self, status: str) -> None:
        """Record the active stage and total operation duration exactly once."""
        if self.finished:
            return
        finished_at = time.perf_counter()
        stage = self.get("stage", "unknown")
        stage_duration_ms = round((finished_at - self.stage_started_at) * 1000)
        total_duration_ms = round((finished_at - self.started_at) * 1000)
        self.completed_stages.append({"stage": stage, "duration_ms": stage_duration_ms})
        if self.timed:
            logger.info(
                "[heavy-timing] event=stage_complete "
                f"progress_id={self.trace_id} stage={stage} "
                f"duration_ms={stage_duration_ms}"
            )
            _append_timing_trace(
                {
                    "event": "stage_complete",
                    "progress_id": self.trace_id,
                    "stage": stage,
                    "duration_ms": stage_duration_ms,
                }
            )
            logger.info(
                "[heavy-timing] event=operation_complete "
                f"progress_id={self.trace_id} status={status} "
                f"duration_ms={total_duration_ms} stages={self.stage_count}"
            )
            _append_timing_trace(
                {
                    "event": "operation_complete",
                    "progress_id": self.trace_id,
                    "status": status,
                    "duration_ms": total_duration_ms,
                    "stages": self.stage_count,
                }
            )
        super().__setitem__("done", "1")
        self.finished = True


@contextmanager
def tracked_progress(
    progress_id: str | None, stage: str, *, timed: bool = False
) -> Iterator[dict[str, str]]:
    """Yield live stage state and optionally emit Heavy timing telemetry."""
    progress: _TimedProgress = _TimedProgress(progress_id, stage, timed=timed)
    timing_token = (
        HEAVY_TIMING_CONTEXT.set((progress.trace_id, stage)) if timed else None
    )
    if progress_id:
        while len(_REGISTRY) >= _MAX_ENTRIES:
            _REGISTRY.pop(next(iter(_REGISTRY)))
        _REGISTRY[progress_id] = progress
    status = "ok"
    try:
        yield progress
    except BaseException as error:
        status = "cancelled" if isinstance(error, asyncio.CancelledError) else "error"
        raise
    finally:
        try:
            if isinstance(progress, _TimedProgress):
                progress.finish(status)
            else:
                progress["done"] = "1"
        finally:
            if timing_token is not None:
                HEAVY_TIMING_CONTEXT.reset(timing_token)
            if progress_id:
                try:
                    asyncio.get_running_loop().call_later(
                        _DONE_RETENTION_SECONDS, _forget, progress_id, progress
                    )
                except RuntimeError:
                    _forget(progress_id, progress)


def _forget(progress_id: str, progress: dict[str, str]) -> None:
    if _REGISTRY.get(progress_id) is progress:
        del _REGISTRY[progress_id]


async def progress_events(progress_id: str, max_seconds: float) -> AsyncIterator[str]:
    """Stream backend-measured stage snapshots, then signal completion."""
    deadline = time.monotonic() + max_seconds
    registration_deadline = time.monotonic() + _REGISTRATION_WAIT_SECONDS
    last_stage: str | None = None
    last_completed_count = -1
    seen = False
    while time.monotonic() < deadline:
        entry = _REGISTRY.get(progress_id)
        if entry is None:
            if seen or time.monotonic() > registration_deadline:
                break
        else:
            seen = True
            stage = entry.get("stage", "")
            completed_count = (
                len(entry.completed_stages) if isinstance(entry, _TimedProgress) else 0
            )
            if stage != last_stage or completed_count != last_completed_count:
                last_stage = stage
                last_completed_count = completed_count
                payload = (
                    entry.snapshot()
                    if isinstance(entry, _TimedProgress)
                    else {"stage": stage}
                )
                yield f"data: {json.dumps(payload)}\n\n"
            if entry.get("done"):
                break
        await asyncio.sleep(_POLL_SECONDS)
    yield "event: done\ndata: {}\n\n"
