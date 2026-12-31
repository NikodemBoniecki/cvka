"""Persistent fair-use limits for non-matching model-backed features."""

import math
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select

from app.models import AIFeatureAction, BillingAccount, BillingPackagePurchase
from app.services.billing import BillingAIAccessError, _parse_utc

AI_ACTIONS_PER_WINDOW = 10
AI_INPUT_TOKENS_PER_WINDOW = 100_000
AI_OUTPUT_TOKENS_PER_WINDOW = 20_000
AI_WEB_SEARCHES_PER_WINDOW = 5
AI_ACCESS_WINDOW_DAYS = 30


class AIFairUseLimitError(PermissionError):
    """The active non-matching AI window has exhausted a fair-use allowance."""


@dataclass
class _ActionContext:
    db: Any
    user_id: str
    operation_id: str
    window_id: str
    baseline_input_tokens: int
    baseline_output_tokens: int
    baseline_web_searches: int
    pending_search_reservations: int = 0


_CURRENT_ACTION: ContextVar[_ActionContext | None] = ContextVar(
    "cvka_ai_feature_action", default=None
)


def current_ai_action_context() -> _ActionContext | None:
    """Return the request-local non-match AI usage context, if one is active."""
    return _CURRENT_ACTION.get()


def _window_start(purchase: BillingPackagePurchase) -> datetime | None:
    expiry = _parse_utc(purchase.ai_access_until)
    return expiry - timedelta(days=AI_ACCESS_WINDOW_DAYS) if expiry else None


async def _active_window(
    session: Any, user_id: str, now: datetime
) -> tuple[str, datetime, datetime] | None:
    account = await session.get(BillingAccount, user_id)
    if account is None:
        return None
    purchases = (
        await session.scalars(
            select(BillingPackagePurchase).where(
                BillingPackagePurchase.user_id == user_id
            )
        )
    ).all()
    windows: list[tuple[str, datetime, datetime]] = []
    for purchase in purchases:
        start = _window_start(purchase)
        expiry = _parse_utc(purchase.ai_access_until)
        if start is not None and expiry is not None and start <= now < expiry:
            windows.append((purchase.purchase_id, start, expiry))
    if windows:
        return max(windows, key=lambda value: value[1])

    account_expiry = _parse_utc(account.model_features_expires_at)
    if account_expiry is not None and account_expiry > now:
        start = account_expiry - timedelta(days=AI_ACCESS_WINDOW_DAYS)
        if start > now:
            start = now
        return (f"account:{user_id}:{account_expiry.isoformat()}", start, account_expiry)
    return None


async def _window_totals(session: Any, user_id: str, window_id: str) -> dict[str, int]:
    rows = (
        await session.execute(
            select(
                func.count(AIFeatureAction.action_id).filter(
                    AIFeatureAction.status.in_(["reserved", "completed"])
                ),
                func.coalesce(func.sum(AIFeatureAction.input_tokens), 0),
                func.coalesce(func.sum(AIFeatureAction.output_tokens), 0),
                func.coalesce(
                    func.sum(
                        AIFeatureAction.web_search_requests
                        + AIFeatureAction.web_search_reservations
                    ),
                    0,
                ),
            ).where(
                AIFeatureAction.user_id == user_id,
                AIFeatureAction.window_id == window_id,
            )
        )
    ).one()
    return {
        "actions_used": int(rows[0] or 0),
        "input_tokens_used": int(rows[1] or 0),
        "output_tokens_used": int(rows[2] or 0),
        "web_searches_used": int(rows[3] or 0),
    }


def _remaining(totals: dict[str, int]) -> dict[str, int]:
    return {
        "ai_actions_remaining": max(0, AI_ACTIONS_PER_WINDOW - totals["actions_used"]),
        "ai_input_tokens_remaining": max(
            0, AI_INPUT_TOKENS_PER_WINDOW - totals["input_tokens_used"]
        ),
        "ai_output_tokens_remaining": max(
            0, AI_OUTPUT_TOKENS_PER_WINDOW - totals["output_tokens_used"]
        ),
        "ai_web_searches_remaining": max(
            0, AI_WEB_SEARCHES_PER_WINDOW - totals["web_searches_used"]
        ),
    }


async def ai_fair_use_snapshot(
    db: Any, user_id: str, *, now: datetime | None = None
) -> dict[str, int | str | None]:
    """Return current-window fair-use balances for the entitlement API."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    async with db._session() as session:
        account = await session.get(BillingAccount, user_id)
        if account and account.is_admin:
            return {
                "ai_actions_remaining": None,
                "ai_input_tokens_remaining": None,
                "ai_output_tokens_remaining": None,
                "ai_web_searches_remaining": None,
                "ai_quota_window_starts_at": None,
                "ai_quota_window_ends_at": None,
            }
        active = await _active_window(session, user_id, moment)
        if active is None:
            return {
                "ai_actions_remaining": 0,
                "ai_input_tokens_remaining": 0,
                "ai_output_tokens_remaining": 0,
                "ai_web_searches_remaining": 0,
                "ai_quota_window_starts_at": None,
                "ai_quota_window_ends_at": None,
            }
        totals = await _window_totals(session, user_id, active[0])
    return {
        **_remaining(totals),
        "ai_quota_window_starts_at": active[1].isoformat(),
        "ai_quota_window_ends_at": active[2].isoformat(),
    }


async def _reserve_action(
    db: Any, user_id: str, operation_id: str, action_name: str
) -> tuple[str, dict[str, int]]:
    moment = datetime.now(UTC)
    async with db._write_session() as session:
        active = await _active_window(session, user_id, moment)
        if active is None:
            raise BillingAIAccessError("An active AI feature package is required")
        window_id = active[0]
        previous = await session.scalar(
            select(AIFeatureAction).where(
                AIFeatureAction.user_id == user_id,
                AIFeatureAction.operation_id == operation_id,
            )
        )
        if previous is not None and previous.window_id != window_id:
            raise AIFairUseLimitError("This AI action belongs to a different access window")
        totals = await _window_totals(session, user_id, window_id)
        if previous is None and totals["actions_used"] >= AI_ACTIONS_PER_WINDOW:
            raise AIFairUseLimitError("The 30-day AI action allowance is exhausted")
        if totals["input_tokens_used"] >= AI_INPUT_TOKENS_PER_WINDOW:
            raise AIFairUseLimitError("The 30-day AI input-token allowance is exhausted")
        if totals["output_tokens_used"] >= AI_OUTPUT_TOKENS_PER_WINDOW:
            raise AIFairUseLimitError("The 30-day AI output-token allowance is exhausted")
        if totals["web_searches_used"] >= AI_WEB_SEARCHES_PER_WINDOW:
            raise AIFairUseLimitError("The 30-day AI web-search allowance is exhausted")
        if previous is None:
            session.add(
                AIFeatureAction(
                    action_id=str(uuid4()),
                    user_id=user_id,
                    window_id=window_id,
                    operation_id=operation_id,
                    action_name=action_name,
                    status="reserved",
                )
            )
        elif previous.status == "released":
            previous.status = "reserved"
            previous.action_name = action_name
            previous.updated_at = datetime.now(UTC).isoformat()
        await session.commit()
        return window_id, totals


async def _settle_action(
    db: Any, user_id: str, operation_id: str, *, success: bool
) -> None:
    async with db._write_session() as session:
        row = await session.scalar(
            select(AIFeatureAction).where(
                AIFeatureAction.user_id == user_id,
                AIFeatureAction.operation_id == operation_id,
            )
        )
        if row is None or row.status != "reserved":
            return
        if row.web_search_reservations:
            row.web_search_reservations = 0
        row.status = "completed" if success else "released"
        row.updated_at = datetime.now(UTC).isoformat()
        await session.commit()


@asynccontextmanager
async def ai_feature_action(
    db: Any,
    user_id: str,
    action_name: str,
    *,
    operation_id: str | None = None,
) -> AsyncIterator[None]:
    """Reserve one action and settle it; provider retries remain one action."""
    async with db._session() as session:
        account = await session.get(BillingAccount, user_id)
    if account and account.is_admin:
        yield
        return
    operation = operation_id or str(uuid4())
    window_id, totals = await _reserve_action(db, user_id, operation, action_name)
    action = _ActionContext(
        db=db,
        user_id=user_id,
        operation_id=operation,
        window_id=window_id,
        baseline_input_tokens=totals["input_tokens_used"],
        baseline_output_tokens=totals["output_tokens_used"],
        baseline_web_searches=totals["web_searches_used"],
    )
    token: Token[_ActionContext | None] = _CURRENT_ACTION.set(action)
    success = False
    try:
        yield
        success = True
    finally:
        _CURRENT_ACTION.reset(token)
        await _settle_action(db, user_id, operation, success=success)


def _usage_value(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key)
    return getattr(value, key, None)


def _usage_count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    if not math.isfinite(float(value)) or value < 0:
        return 0
    return int(value)


async def reserve_ai_web_search(action: _ActionContext) -> None:
    """Reserve one search slot before a model request can invoke web search."""
    async with action.db._write_session() as session:
        row = await session.scalar(
            select(AIFeatureAction).where(
                AIFeatureAction.user_id == action.user_id,
                AIFeatureAction.operation_id == action.operation_id,
            )
        )
        if row is None:
            raise AIFairUseLimitError("The AI action reservation is missing")
        totals = await _window_totals(session, action.user_id, action.window_id)
        if totals["web_searches_used"] >= AI_WEB_SEARCHES_PER_WINDOW:
            raise AIFairUseLimitError("The 30-day AI web-search allowance is exhausted")
        row.web_search_reservations += 1
        action.pending_search_reservations += 1
        await session.commit()


async def release_ai_web_search(action: _ActionContext) -> None:
    """Return a reserved search slot when the model request did not complete."""
    if action.pending_search_reservations <= 0:
        return
    async with action.db._write_session() as session:
        row = await session.scalar(
            select(AIFeatureAction).where(
                AIFeatureAction.user_id == action.user_id,
                AIFeatureAction.operation_id == action.operation_id,
            )
        )
        if row is not None and row.web_search_reservations:
            row.web_search_reservations -= 1
        action.pending_search_reservations -= 1
        await session.commit()


def _text_length(value: Any) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(_text_length(item) for item in value)
    if isinstance(value, dict):
        return sum(_text_length(item) for item in value.values())
    return 0


async def record_ai_model_response(
    response: Any, *, messages: Any = None
) -> None:
    """Persist token/search usage for each provider response in the active action."""
    action = current_ai_action_context()
    if action is None:
        return
    if response is None:
        await release_ai_web_search(action)
        return
    usage = _usage_value(response, "usage")
    deferred_tools = _usage_value(usage, "deferred_tools_details")
    input_tokens = _usage_count(
        _usage_value(deferred_tools, "prompt_tokens")
        or _usage_value(usage, "prompt_tokens")
    )
    output_tokens = _usage_count(
        _usage_value(deferred_tools, "completion_tokens")
        or _usage_value(usage, "completion_tokens")
    )
    choices = _usage_value(response, "choices") or []
    output_text = ""
    if choices:
        message = _usage_value(choices[0], "message")
        output_text = _usage_value(message, "content") or ""
    if input_tokens == 0 and messages:
        input_tokens = math.ceil(_text_length(messages) / 4)
    if output_tokens == 0 and output_text:
        output_tokens = math.ceil(_text_length(output_text) / 4)
    tools = _usage_value(usage, "server_tool_use_details") or _usage_value(
        usage, "server_tool_use"
    )
    reported_searches = _usage_value(tools, "web_search_requests")
    searches = (
        _usage_count(reported_searches)
        if reported_searches is not None
        else action.pending_search_reservations
    )
    if not (input_tokens or output_tokens or searches):
        return

    async with action.db._write_session() as session:
        row = await session.scalar(
            select(AIFeatureAction).where(
                AIFeatureAction.user_id == action.user_id,
                AIFeatureAction.operation_id == action.operation_id,
            )
        )
        if row is None:
            return
        reserved = min(row.web_search_reservations, action.pending_search_reservations)
        row.web_search_reservations -= reserved
        action.pending_search_reservations -= reserved
        row.input_tokens += input_tokens
        row.output_tokens += output_tokens
        row.web_search_requests += searches
        row.updated_at = datetime.now(UTC).isoformat()
        await session.commit()
