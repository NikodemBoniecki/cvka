"""One-time package grants and non-expiring purchased match credits.

Stripe handlers must call ``grant_package_purchase`` only after verifying a
successful payment event. This module revalidates the trusted package ID,
amount, currency, and user before granting anything.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select

from app.models import BillingAccount, BillingPackagePurchase

PACKAGE_CATALOG: dict[str, dict[str, int | str]] = {
    "match_10": {
        "package_id": "match_10",
        "match_count": 10,
        "price_pln_grosz": 499,
        "ai_access_days": 30,
        "match_expiry": "never",
    },
    "match_20": {
        "package_id": "match_20",
        "match_count": 20,
        "price_pln_grosz": 899,
        "ai_access_days": 30,
        "match_expiry": "never",
    },
    "match_50": {
        "package_id": "match_50",
        "match_count": 50,
        "price_pln_grosz": 1999,
        "ai_access_days": 30,
        "match_expiry": "never",
    },
}


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return _as_utc(parsed)


def package_catalog() -> list[dict[str, int | str]]:
    """Return a fresh JSON-ready copy of the trusted one-time package catalog."""
    return [dict(package) for package in PACKAGE_CATALOG.values()]


async def grant_package_purchase(
    db,
    user_id: str,
    checkout_session_id: str,
    package_id: str,
    amount_total: int,
    currency: str,
    paid_at: datetime,
) -> bool:
    """Persist one paid package and extend model feature access by 30 days.

    Returns ``False`` for a Checkout Session already granted, including webhook
    retries delivered under a different Stripe event ID. The session writer
    serializes the read/grant transaction across DB connections.
    """
    if not user_id or not checkout_session_id:
        raise ValueError("A user and Checkout Session ID are required")
    package = PACKAGE_CATALOG.get(package_id)
    if package is None:
        raise ValueError("Unknown package ID")
    if amount_total != package["price_pln_grosz"]:
        raise ValueError("Stripe amount does not match the package catalog")
    if not isinstance(currency, str) or currency.casefold() != "pln":
        raise ValueError("Stripe currency does not match PLN")
    payment_time = _as_utc(paid_at)

    async with db._write_session() as session:
        previous = await session.scalar(
            select(BillingPackagePurchase).where(
                BillingPackagePurchase.checkout_session_id == checkout_session_id
            )
        )
        if previous is not None:
            return False

        account = await session.get(BillingAccount, user_id)
        if account is None:
            account = BillingAccount(user_id=user_id)
            session.add(account)
            await session.flush()

        current_expiry = _parse_utc(account.model_features_expires_at)
        access_start = max(payment_time, current_expiry or payment_time)
        access_until = access_start + timedelta(days=int(package["ai_access_days"]))
        timestamp = payment_time.isoformat()
        access_until_iso = access_until.isoformat()
        account.model_features_expires_at = access_until_iso
        session.add(
            BillingPackagePurchase(
                purchase_id=str(uuid4()),
                checkout_session_id=checkout_session_id,
                user_id=user_id,
                package_id=package_id,
                match_count=int(package["match_count"]),
                matches_remaining=int(package["match_count"]),
                amount_total=amount_total,
                currency="pln",
                paid_at=timestamp,
                ai_access_until=access_until_iso,
            )
        )
        await session.commit()
        return True


async def purchased_match_balance(db, user_id: str) -> tuple[int, int]:
    """Return ``(remaining, granted_total)`` lifetime package credits."""
    async with db._session() as session:
        result = await session.execute(
            select(
                func.coalesce(func.sum(BillingPackagePurchase.matches_remaining), 0),
                func.coalesce(func.sum(BillingPackagePurchase.match_count), 0),
            ).where(BillingPackagePurchase.user_id == user_id)
        )
        remaining, granted = result.one()
        return int(remaining), int(granted)
