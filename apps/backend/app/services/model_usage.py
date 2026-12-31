"""Non-content usage telemetry for long model-backed tailoring operations."""

import hashlib
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.heavy_timing import current_heavy_timing_context

logger = logging.getLogger(__name__)
_LOCK = threading.Lock()
_RETENTION_SECONDS = 24 * 60 * 60
_MAX_OPERATIONS = 4096


@dataclass
class _UsageTotals:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    token_calls: int = 0
    openrouter_cost_credits: float = 0.0
    openrouter_cost_calls: int = 0
    upstream_inference_cost_usd: float = 0.0
    upstream_cost_calls: int = 0
    litellm_cost_estimate_usd: float = 0.0
    litellm_cost_calls: int = 0
    web_search_requests: int = 0
    search_reported_calls: int = 0
    providers: set[str] = field(default_factory=set)
    models: set[str] = field(default_factory=set)
    updated_at: float = field(default_factory=time.monotonic)


_OPERATIONS: dict[str, _UsageTotals] = {}


def _safe_key(operation_id: str) -> str:
    return hashlib.sha256(operation_id.encode("utf-8")).hexdigest()[:16]


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    result = float(value)
    return result if math.isfinite(result) and result >= 0 else None


def _int(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _get(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def _prune(now: float) -> None:
    stale = [
        key
        for key, totals in _OPERATIONS.items()
        if now - totals.updated_at > _RETENTION_SECONDS
    ]
    for key in stale:
        _OPERATIONS.pop(key, None)
    while len(_OPERATIONS) > _MAX_OPERATIONS:
        oldest = min(_OPERATIONS, key=lambda key: _OPERATIONS[key].updated_at)
        _OPERATIONS.pop(oldest, None)


def record_model_response(
    response: Any,
    *,
    provider: str,
    model: str,
    attempt: int,
    status: str,
    duration_ms: int,
) -> None:
    """Record usage returned with one model response, never request/response text."""
    context = current_heavy_timing_context()
    if context is None:
        return
    operation_id, stage = context
    usage = _get(response, "usage")
    deferred_tools = _get(usage, "deferred_tools_details")
    prompt_tokens = _int(_get(deferred_tools, "prompt_tokens")) or _int(
        _get(usage, "prompt_tokens")
    )
    completion_tokens = _int(_get(deferred_tools, "completion_tokens")) or _int(
        _get(usage, "completion_tokens")
    )
    openrouter_cost = _number(_get(usage, "cost")) if provider == "openrouter" else None
    cost_details = _get(usage, "cost_details")
    upstream_cost = _number(_get(cost_details, "upstream_inference_cost"))
    hidden = _get(response, "_hidden_params") if response is not None else None
    litellm_cost = _number(_get(hidden, "response_cost"))
    server_tools = _get(usage, "server_tool_use_details") or _get(
        usage, "server_tool_use"
    )
    search_requests = _int(_get(server_tools, "web_search_requests"))
    key = _safe_key(operation_id)
    now = time.monotonic()

    with _LOCK:
        _prune(now)
        totals = _OPERATIONS.setdefault(key, _UsageTotals())
        totals.calls += 1
        if prompt_tokens is not None and completion_tokens is not None:
            totals.prompt_tokens += prompt_tokens
            totals.completion_tokens += completion_tokens
            totals.token_calls += 1
        if openrouter_cost is not None:
            totals.openrouter_cost_credits += openrouter_cost
            totals.openrouter_cost_calls += 1
        if upstream_cost is not None:
            totals.upstream_inference_cost_usd += upstream_cost
            totals.upstream_cost_calls += 1
        if litellm_cost is not None:
            totals.litellm_cost_estimate_usd += litellm_cost
            totals.litellm_cost_calls += 1
        if search_requests is not None:
            totals.web_search_requests += search_requests
            totals.search_reported_calls += 1
        totals.providers.add(provider)
        totals.models.add(model)
        totals.updated_at = now

    logger.info(
        "[model-usage] event=response operation=%s stage=%s provider=%s model=%s "
        "attempt=%d status=%s duration_ms=%d prompt_tokens=%s completion_tokens=%s "
        "openrouter_cost_credits=%s upstream_inference_cost_usd=%s "
        "litellm_cost_estimate_usd=%s web_search_requests=%s",
        key,
        stage,
        provider,
        model,
        attempt,
        status,
        duration_ms,
        prompt_tokens,
        completion_tokens,
        openrouter_cost,
        upstream_cost,
        litellm_cost,
        search_requests,
    )


def finish_model_usage(operation_id: str, *, status: str) -> dict[str, Any] | None:
    """Log and remove the aggregate for a completed match operation."""
    key = _safe_key(operation_id)
    with _LOCK:
        totals = _OPERATIONS.pop(key, None)
    if totals is None:
        return None

    openrouter_cost_complete = totals.openrouter_cost_calls == totals.calls
    upstream_cost_complete = totals.upstream_cost_calls == totals.calls
    summary = {
        "calls": totals.calls,
        "prompt_tokens": totals.prompt_tokens
        if totals.token_calls == totals.calls
        else None,
        "completion_tokens": (
            totals.completion_tokens if totals.token_calls == totals.calls else None
        ),
        "openrouter_cost_credits": (
            round(totals.openrouter_cost_credits, 8)
            if openrouter_cost_complete
            else None
        ),
        "openrouter_cost_calls": totals.openrouter_cost_calls,
        "upstream_inference_cost_usd": (
            round(totals.upstream_inference_cost_usd, 8)
            if upstream_cost_complete
            else None
        ),
        "upstream_cost_calls": totals.upstream_cost_calls,
        "litellm_cost_estimate_usd": (
            round(totals.litellm_cost_estimate_usd, 8)
            if totals.litellm_cost_calls == totals.calls
            else None
        ),
        "web_search_requests": (
            totals.web_search_requests
            if totals.search_reported_calls == totals.calls
            else None
        ),
        "status": status,
        "providers": sorted(totals.providers),
        "models": sorted(totals.models),
    }
    logger.info(
        "[model-usage] event=match_complete operation=%s status=%s calls=%d "
        "prompt_tokens=%s completion_tokens=%s openrouter_cost_credits=%s "
        "openrouter_cost_calls=%d upstream_inference_cost_usd=%s "
        "upstream_cost_calls=%d litellm_cost_estimate_usd=%s web_search_requests=%s "
        "providers=%s models=%s",
        key,
        status,
        summary["calls"],
        summary["prompt_tokens"],
        summary["completion_tokens"],
        summary["openrouter_cost_credits"],
        summary["openrouter_cost_calls"],
        summary["upstream_inference_cost_usd"],
        summary["upstream_cost_calls"],
        summary["litellm_cost_estimate_usd"],
        summary["web_search_requests"],
        ",".join(summary["providers"]),
        ",".join(summary["models"]),
    )
    return summary
