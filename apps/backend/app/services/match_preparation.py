"""Idempotent checkpoints for match preparation held before a final queue item."""

import copy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.models import MatchPreparation


class MatchPreparationInProgressError(RuntimeError):
    """The same preparation ID already has a model call in flight."""


async def begin_match_preparation(
    db: Any,
    user_id: str,
    operation_id: str,
    fingerprint: str,
) -> dict[str, Any] | None:
    """Start one preparation, or return its persisted result on an idempotent retry."""
    now = datetime.now(UTC).isoformat()
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchPreparation).where(
                MatchPreparation.user_id == user_id,
                MatchPreparation.operation_id == operation_id,
            )
        )
        if row is not None:
            if row.fingerprint != fingerprint:
                raise ValueError("Preparation ID was already used for different inputs")
            if row.status in {"prepared", "transferred"} and row.payload is not None:
                return copy.deepcopy(row.payload)
            if row.status == "running":
                raise MatchPreparationInProgressError
            row.status = "running"
            row.payload = None
            row.updated_at = now
        else:
            row = MatchPreparation(
                preparation_id=str(uuid4()),
                user_id=user_id,
                operation_id=operation_id,
                fingerprint=fingerprint,
                status="running",
                created_at=now,
                updated_at=now,
            )
            session.add(row)
        await session.commit()
        return None


async def finish_match_preparation(
    db: Any, user_id: str, operation_id: str, payload: dict[str, Any]
) -> None:
    """Persist a successful preparation response for idempotent replay."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchPreparation).where(
                MatchPreparation.user_id == user_id,
                MatchPreparation.operation_id == operation_id,
            )
        )
        if row is None:
            raise RuntimeError("Preparation checkpoint is missing")
        row.payload = copy.deepcopy(payload)
        row.status = "prepared"
        row.updated_at = datetime.now(UTC).isoformat()
        await session.commit()


async def fail_match_preparation(
    db: Any, user_id: str, operation_id: str
) -> None:
    """Mark a failed attempt so its held match credit can be returned."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchPreparation).where(
                MatchPreparation.user_id == user_id,
                MatchPreparation.operation_id == operation_id,
            )
        )
        if row is not None and row.status == "running":
            row.status = "failed"
            row.updated_at = datetime.now(UTC).isoformat()
            await session.commit()


async def transfer_match_preparation(
    db: Any, user_id: str, operation_id: str
) -> None:
    """Mark a prepared reservation as owned by its durable queue item."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchPreparation).where(
                MatchPreparation.user_id == user_id,
                MatchPreparation.operation_id == operation_id,
            )
        )
        if row is not None and row.status == "prepared":
            row.status = "transferred"
            row.updated_at = datetime.now(UTC).isoformat()
            await session.commit()


async def cancel_match_preparation(
    db: Any, user_id: str, operation_id: str
) -> bool:
    """Cancel an unqueued preparation and return its reserved match credit."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchPreparation).where(
                MatchPreparation.user_id == user_id,
                MatchPreparation.operation_id == operation_id,
            )
        )
        if row is None or row.status != "prepared":
            return False
        row.status = "cancelled"
        row.updated_at = datetime.now(UTC).isoformat()
        await session.commit()
    from app.services.billing import settle_match

    await settle_match(db, user_id, operation_id, success=False)
    return True
