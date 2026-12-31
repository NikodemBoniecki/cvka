"""HTTP guards for paid model features and match-credit operations."""

from fastapi import HTTPException

from app.database import db
from app.services.billing import (
    BillingAIAccessError,
    BillingLimitError,
    entitlement_snapshot,
    require_ai_access,
)
from app.tenancy import current_tenant_id


def billing_user_id() -> str:
    """Return the signed-in billing account or the local single-user account."""
    return current_tenant_id() or "local"


async def require_model_feature_access() -> None:
    """Return 402 before a non-matching model-backed feature calls the model."""
    try:
        await require_ai_access(db, billing_user_id())
    except BillingAIAccessError as error:
        raise HTTPException(
            status_code=402, detail="Active AI access is required for this feature"
        ) from error


async def require_match_credit() -> None:
    """Check match balance without reserving it or requiring AI access days."""
    snapshot = await entitlement_snapshot(db, billing_user_id())
    if snapshot["matches_remaining"] == 0:
        raise HTTPException(status_code=402, detail="No matches remaining")


async def reserve_match_or_http(operation_id: str) -> None:
    """Reserve one match and map exhausted lifetime credits to the public API."""
    from app.services.billing import reserve_match

    try:
        await reserve_match(db, billing_user_id(), operation_id)
    except BillingLimitError as error:
        raise HTTPException(status_code=402, detail="No matches remaining") from error
