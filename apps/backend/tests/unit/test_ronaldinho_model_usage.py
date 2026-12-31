"""Usage accounting for one synthetic Ronaldinho-style model operation."""

import logging
from types import SimpleNamespace
from typing import Any

import pytest

from app import llm
from app.heavy_timing import HEAVY_TIMING_CONTEXT
from app.services.model_usage import finish_model_usage


def _response(
    content: str,
    *,
    prompt_tokens: int,
    completion_tokens: int,
    provider_cost: float | None,
    search_requests: int | None = None,
    upstream_cost: float | None = None,
    litellm_cost: float | None = None,
) -> SimpleNamespace:
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost=provider_cost,
        cost_details=SimpleNamespace(upstream_inference_cost=upstream_cost),
        server_tool_use_details=(
            SimpleNamespace(web_search_requests=search_requests)
            if search_requests is not None
            else None
        ),
    )
    hidden = {"response_cost": litellm_cost} if litellm_cost is not None else {}
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content), finish_reason="stop"
            )
        ],
        usage=usage,
        _hidden_params=hidden,
        model="synthetic-model",
    )


@pytest.mark.asyncio
async def test_complete_json_aggregates_retries_provider_usage_and_search_cost(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Retries and company-search usage roll into one content-free operation total."""
    responses = [
        _response(
            "not JSON",
            prompt_tokens=120,
            completion_tokens=15,
            provider_cost=0.001,
            search_requests=1,
            upstream_cost=0.0007,
        ),
        _response(
            '{"facts_checked": 2}',
            prompt_tokens=145,
            completion_tokens=25,
            provider_cost=0.004,
            search_requests=2,
            upstream_cost=0.003,
        ),
    ]

    async def route(*args: Any, **kwargs: Any) -> Any:
        del args, kwargs
        return responses.pop(0)

    config = SimpleNamespace(
        provider="openrouter",
        model="synthetic-model",
        comparison_mode=False,
        reasoning_effort=None,
    )
    monkeypatch.setattr(llm, "get_router", lambda _config: (object(), config))
    monkeypatch.setattr(llm, "get_model_name", lambda _config: "synthetic-model")
    monkeypatch.setattr(llm, "_supports_json_mode", lambda _model: False)
    monkeypatch.setattr(
        llm, "_openai_compatible_supports_json_mode", lambda _config: False
    )
    monkeypatch.setattr(llm, "_route_acompletion", route)

    token = HEAVY_TIMING_CONTEXT.set(("synthetic-match-123", "ronaldinho_fact_check"))
    try:
        with caplog.at_level(logging.INFO):
            result = await llm.complete_json(
                "Synthetic CV and synthetic job description with fictional facts.",
                operation_name="ronaldinho_fact_check",
                retries=1,
                schema_type="resume",
            )
            summary = finish_model_usage("synthetic-match-123", status="completed")
    finally:
        HEAVY_TIMING_CONTEXT.reset(token)

    assert result == {"facts_checked": 2}
    assert summary == {
        "calls": 2,
        "prompt_tokens": 265,
        "completion_tokens": 40,
        "openrouter_cost_credits": 0.005,
        "openrouter_cost_calls": 2,
        "upstream_inference_cost_usd": 0.0037,
        "upstream_cost_calls": 2,
        "litellm_cost_estimate_usd": None,
        "web_search_requests": 3,
        "status": "completed",
        "providers": ["openrouter"],
        "models": ["synthetic-model"],
    }
    assert "event=match_complete" in caplog.text
    assert "prompt_tokens=265" in caplog.text
    assert "completion_tokens=40" in caplog.text
    assert "openrouter_cost_credits=0.005" in caplog.text
    assert "web_search_requests=3" in caplog.text
    assert "Synthetic CV" not in caplog.text
    assert "fictional facts" not in caplog.text


def test_missing_provider_cost_is_reported_as_unavailable() -> None:
    from app.services.model_usage import record_model_response

    token = HEAVY_TIMING_CONTEXT.set(("synthetic-no-cost", "ronaldinho_generate"))
    try:
        record_model_response(
            _response(
                '{"summary": "Synthetic"}',
                prompt_tokens=80,
                completion_tokens=20,
                provider_cost=None,
                litellm_cost=0.012,
            ),
            provider="openrouter",
            model="synthetic-model",
            attempt=1,
            status="ok",
            duration_ms=4,
        )
        summary = finish_model_usage("synthetic-no-cost", status="completed")
    finally:
        HEAVY_TIMING_CONTEXT.reset(token)

    assert summary is not None
    assert summary["openrouter_cost_credits"] is None
    assert summary["litellm_cost_estimate_usd"] == 0.012


def test_one_match_total_spans_question_prep_generation_and_audit() -> None:
    from app.services.model_usage import record_model_response

    operation_id = "synthetic-cross-stage-match"
    for stage, cost in (
        ("prepare_questions", 0.002),
        ("ronaldinho_generate", 0.006),
        ("ronaldinho_fact_check", 0.001),
    ):
        token = HEAVY_TIMING_CONTEXT.set((operation_id, stage))
        try:
            record_model_response(
                _response(
                    '{"synthetic": true}',
                    prompt_tokens=100,
                    completion_tokens=30,
                    provider_cost=cost,
                ),
                provider="openrouter",
                model="synthetic-model",
                attempt=1,
                status="ok",
                duration_ms=10,
            )
        finally:
            HEAVY_TIMING_CONTEXT.reset(token)

    summary = finish_model_usage(operation_id, status="completed")

    assert summary is not None
    assert summary["calls"] == 3
    assert summary["prompt_tokens"] == 300
    assert summary["completion_tokens"] == 90
    assert summary["openrouter_cost_credits"] == 0.009
