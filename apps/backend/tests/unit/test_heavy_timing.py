"""Focused telemetry tests for heavy resume rewrites."""

import asyncio
import json
import logging
from types import SimpleNamespace

import pytest

from app import llm
from app.heavy_timing import current_heavy_timing_context
from app.routers import resumes
from app.services import progress as progress_service
from app.services.progress import tracked_progress


def test_timed_progress_records_stage_and_total_durations(monkeypatch, caplog):
    ticks = iter((10.0, 11.25, 13.0))
    monkeypatch.setattr(progress_service.time, "perf_counter", lambda: next(ticks))

    with (
        caplog.at_level(logging.INFO),
        tracked_progress("trace-123", "load_job_keywords", timed=True) as progress,
    ):
        assert current_heavy_timing_context() == ("trace-123", "load_job_keywords")
        progress["stage"] = "generate_resume_diffs"
        assert current_heavy_timing_context() == (
            "trace-123",
            "generate_resume_diffs",
        )

    assert progress["done"] == "1"
    assert (
        "event=stage_complete progress_id=trace-123 stage=load_job_keywords duration_ms=1250"
        in caplog.text
    )
    assert (
        "event=stage_complete progress_id=trace-123 stage=generate_resume_diffs duration_ms=1750"
        in caplog.text
    )
    assert (
        "event=operation_complete progress_id=trace-123 status=ok duration_ms=3000 stages=2"
        in caplog.text
    )
    assert current_heavy_timing_context() is None


def test_non_timed_progress_does_not_emit_heavy_timing(caplog):
    with caplog.at_level(logging.INFO), tracked_progress("normal", "start") as progress:
        progress["stage"] = "done"

    assert progress["done"] == "1"
    assert current_heavy_timing_context() is None
    assert "[heavy-timing]" not in caplog.text


def test_timed_progress_logs_error_status_without_exception_text(caplog):
    with caplog.at_level(logging.INFO), pytest.raises(RuntimeError):
        with tracked_progress("trace-error", "rewrite_writing", timed=True):
            raise RuntimeError("private resume text")

    assert (
        "event=operation_complete progress_id=trace-error status=error" in caplog.text
    )
    assert "private resume text" not in caplog.text
    assert current_heavy_timing_context() is None


def test_heavy_llm_call_logs_trace_stage_and_duration(monkeypatch, caplog):
    async def route(config, transport, **kwargs):
        return SimpleNamespace(result="ok")

    monkeypatch.setattr(llm, "_route_acompletion", route)
    config = llm.LLMConfig(provider="chatgpt", model="gpt-6-luna", api_key="unused")

    async def run():
        with tracked_progress("trace-llm", "rewrite_writing", timed=True):
            return await llm._timed_heavy_completion(
                config,
                object(),
                operation="writing_critique",
                attempt=2,
                model="primary",
            )

    with caplog.at_level(logging.INFO):
        result = asyncio.run(run())

    assert result.result == "ok"
    assert (
        "event=llm_call progress_id=trace-llm stage=rewrite_writing "
        "operation=writing_critique provider=chatgpt model=gpt-6-luna attempt=2 "
        "status=ok duration_ms="
    ) in caplog.text


def test_queue_pipeline_times_heavy_rewrite_only(monkeypatch, caplog):
    async def inner_pipeline(**kwargs):
        assert current_heavy_timing_context() == ("job-heavy", "load_resume")
        assert kwargs["heavy_strength"] == "strong"
        kwargs["progress"]["stage"] = "generate_resume_diffs"
        assert current_heavy_timing_context() == (
            "job-heavy",
            "generate_resume_diffs",
        )
        return ({}, {}, [], "request", {})

    monkeypatch.setattr(resumes, "_execute_tailoring_pipeline_inner", inner_pipeline)

    async def run_heavy():
        return await resumes.execute_tailoring_pipeline(
            "resume",
            "job-heavy",
            prompt_id="heavy",
            max_pages=3,
            heavy_strength="strong",
        )

    with caplog.at_level(logging.INFO):
        result = asyncio.run(run_heavy())

    assert result == ({}, {}, [], "request", {})
    assert (
        "event=stage_complete progress_id=job-heavy stage=generate_resume_diffs"
        in caplog.text
    )
    assert "event=operation_complete progress_id=job-heavy status=ok" in caplog.text
    assert current_heavy_timing_context() is None


def test_queue_pipeline_does_not_time_non_heavy_rewrites(monkeypatch, caplog):
    async def inner_pipeline(**kwargs):
        assert current_heavy_timing_context() is None
        assert "progress" not in kwargs
        return ({}, {}, [], "request", {})

    monkeypatch.setattr(resumes, "_execute_tailoring_pipeline_inner", inner_pipeline)

    async def run_standard():
        return await resumes.execute_tailoring_pipeline(
            "resume", "job-standard", prompt_id="standard"
        )

    with caplog.at_level(logging.INFO):
        asyncio.run(run_standard())

    assert "[heavy-timing]" not in caplog.text


def test_heavy_prompt_capture_writes_messages_and_exact_chatgpt_body(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(llm.settings, "capture_heavy_prompt_traces", True)
    monkeypatch.setattr(llm.settings, "data_dir", tmp_path)
    messages = [
        {"role": "system", "content": "Exact system prompt."},
        {"role": "user", "content": "Exact user input."},
    ]
    config = llm.LLMConfig(
        provider="chatgpt", model="gpt-6-luna", api_key="must-not-be-saved"
    )

    llm._capture_heavy_prompt_trace(
        progress_id="job-123",
        stage="generate_resume_diffs",
        operation="resume_diff_generation",
        attempt=1,
        status="ok",
        duration_ms=1234,
        config=config,
        kwargs={"model": "primary", "messages": messages, "timeout": 45.0},
        response=SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content='{"changes": []}'),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(model_dump=lambda: {"completion_tokens": 9}),
        ),
    )

    trace_path = tmp_path / "heavy_prompt_traces" / "job-123.jsonl"
    record = json.loads(trace_path.read_text())
    assert record["cvka_request"]["messages"] == messages
    assert record["provider_request_fidelity"] == "exact_chatgpt_responses_body"
    assert record["provider_request"] == {
        "model": "gpt-6-luna",
        "input": [{"role": "user", "content": "Exact user input."}],
        "store": False,
        "stream": True,
        "instructions": "Exact system prompt.",
    }
    assert record["model_output"] == {
        "content": '{"changes": []}',
        "finish_reason": "stop",
        "usage": {"completion_tokens": 9},
    }
    assert "must-not-be-saved" not in trace_path.read_text()
    if hasattr(trace_path.stat(), "st_mode"):
        assert trace_path.stat().st_mode & 0o777 == 0o600
