"""CVKA product entitlements, Stripe checkout, and verified webhook handling.

This module deliberately owns the distinction between product match usage and
the existing OpenRouter resume-creation quota. Callers reserve an operation ID
before work, then settle it once a tailored resume has been persisted.
"""

import hashlib
import hmac
import logging
import time
from datetime import UTC, datetime
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from sqlalchemy import func, select

from app.config import settings
from app.models import (
    AdminBootstrap,
    BillingAccount,
    BillingSubscription,
    MatchUsage,
    OAuthIdentity,
    StripeWebhookEvent,
)

logger = logging.getLogger(__name__)


class BillingLimitError(ValueError):
    """The account has no remaining match entitlement."""


class BillingConfigurationError(ValueError):
    """A required Stripe setting is missing or inconsistent."""


def plan_catalog() -> dict[str, dict[str, object]]:
    """Return the server-owned plan catalog; amounts are integer PLN grosz."""
    return {
        "free": {
            "plan_id": "free",
            "name": "Free",
            "price_pln": 0,
            "interval": "once",
            "match_limit": 3,
            "stripe_price_id": None,
        },
        "plus": {
            "plan_id": "plus",
            "name": "Plus",
            "price_pln": settings.billing_plus_price_pln,
            "interval": "month",
            "match_limit": settings.billing_plus_match_limit,
            "stripe_price_id": settings.stripe_price_plus_monthly or None,
        },
        "pro": {
            "plan_id": "pro",
            "name": "Pro",
            "price_pln": settings.billing_pro_price_pln,
            "interval": "month",
            "match_limit": settings.billing_pro_match_limit,
            "stripe_price_id": settings.stripe_price_pro_monthly or None,
        },
    }


def _now_iso(now: datetime | None = None) -> str:
    value = now or datetime.now(UTC)
    return value.astimezone(UTC).isoformat()


def _active_plan(subscription: BillingSubscription | None, now: datetime) -> str:
    if subscription is None or subscription.status not in {"active", "trialing"}:
        return "free"
    if not subscription.current_period_end:
        return "free"
    try:
        period_end = datetime.fromisoformat(subscription.current_period_end)
    except ValueError:
        return "free"
    if period_end.tzinfo is None:
        period_end = period_end.replace(tzinfo=UTC)
    return subscription.plan_id if period_end > now else "free"


async def entitlement_snapshot(db, user_id: str, *, now: datetime | None = None):
    """Return plan, usage, available matches, and feature entitlement for an account."""
    moment = now or datetime.now(UTC)
    async with db._session() as session:
        account = await session.get(BillingAccount, user_id)
        subscription = await session.get(BillingSubscription, user_id)
        plan_id = _active_plan(subscription, moment)
        is_admin = bool(account and account.is_admin)
        plan = plan_catalog()[plan_id]
        period_start = (
            subscription.current_period_start
            if plan_id != "free" and subscription
            else "free"
        )
        rows = (
            await session.scalars(
                select(MatchUsage).where(
                    MatchUsage.user_id == user_id,
                    MatchUsage.period_start == period_start,
                    MatchUsage.status.in_(["reserved", "completed"]),
                )
            )
        ).all()
        limit = (
            0
            if is_admin
            else (
                5
                if plan_id == "free" and account and account.promo_221_redeemed_at
                else int(plan["match_limit"])
            )
        )
        used = len(rows)
        return {
            "plan_id": "admin" if is_admin else plan_id,
            "plan_name": "Admin" if is_admin else plan["name"],
            "price_pln": 0 if is_admin else plan["price_pln"],
            "interval": "unlimited" if is_admin else plan["interval"],
            "limit": None if is_admin else limit,
            "used": used,
            "remaining": None if is_admin else max(0, limit - used),
            "period_start": period_start,
            "period_end": (
                subscription.current_period_end
                if plan_id != "free" and subscription
                else None
            ),
            "all_features": is_admin or plan_id in {"plus", "pro"},
            "promo_221_redeemed": bool(account and account.promo_221_redeemed_at),
        }


async def apply_free_promo(db, user_id: str, code: str) -> bool:
    """Redeem code 221 once; repeat submissions are idempotent and do not stack."""
    if code.strip() != "221":
        raise ValueError("Invalid promotion code")
    async with db._write_session() as session:
        account = await session.get(BillingAccount, user_id)
        if account is None:
            account = BillingAccount(user_id=user_id)
            session.add(account)
            await session.flush()
        if account.promo_221_redeemed_at:
            return False
        account.promo_221_redeemed_at = _now_iso()
        await session.commit()
        return True


async def reserve_match(db, user_id: str, operation_id: str) -> bool:
    """Atomically reserve one match. Repeating an operation is idempotent."""
    if not operation_id or len(operation_id) > 200:
        raise ValueError("A stable operation ID is required")
    async with db._write_session() as session:
        previous = await session.scalar(
            select(MatchUsage).where(
                MatchUsage.user_id == user_id,
                MatchUsage.operation_id == operation_id,
            )
        )
        if previous and previous.status in {"reserved", "completed"}:
            return True
        account = await session.get(BillingAccount, user_id)
        subscription = await session.get(BillingSubscription, user_id)
        now = datetime.now(UTC)
        plan_id = _active_plan(subscription, now)
        period_start = (
            subscription.current_period_start
            if plan_id != "free" and subscription
            else "free"
        )
        if not (account and account.is_admin):
            active_count = int(
                await session.scalar(
                    select(func.count(MatchUsage.usage_id)).where(
                        MatchUsage.user_id == user_id,
                        MatchUsage.period_start == period_start,
                        MatchUsage.status.in_(["reserved", "completed"]),
                    )
                )
            )
            limit = (
                settings.billing_plus_match_limit
                if plan_id == "plus"
                else settings.billing_pro_match_limit
                if plan_id == "pro"
                else 5
                if account and account.promo_221_redeemed_at
                else 3
            )
            if active_count >= limit:
                raise BillingLimitError("No matches remaining on this plan")
        if previous:
            previous.status = "reserved"
            previous.period_start = period_start
            previous.updated_at = _now_iso()
        else:
            session.add(
                MatchUsage(
                    usage_id=str(uuid4()),
                    user_id=user_id,
                    operation_id=operation_id,
                    period_start=period_start,
                    status="reserved",
                )
            )
        await session.commit()
        return True


async def settle_match(db, user_id: str, operation_id: str, *, success: bool) -> None:
    """Complete a successful match or release a failed reservation."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchUsage).where(
                MatchUsage.user_id == user_id,
                MatchUsage.operation_id == operation_id,
            )
        )
        if row is None:
            return
        if row.status == "completed":
            return
        row.status = "completed" if success else "released"
        row.updated_at = _now_iso()
        await session.commit()


async def set_subscription_for_test(
    db,
    user_id: str,
    plan_id: str,
    *,
    status: str,
    period_start: datetime,
    period_end: datetime,
    subscription_id: str | None = None,
) -> None:
    """Persist a subscription state through the same DB shape webhooks use."""
    async with db._write_session() as session:
        row = await session.get(BillingSubscription, user_id)
        if row is None:
            row = BillingSubscription(user_id=user_id)
            session.add(row)
        row.plan_id = plan_id
        row.status = status
        row.current_period_start = _now_iso(period_start)
        row.current_period_end = _now_iso(period_end)
        row.stripe_subscription_id = subscription_id
        row.updated_at = _now_iso()
        await session.commit()


def verify_stripe_signature(payload: bytes, signature_header: str, secret: str) -> bool:
    """Verify Stripe's timestamped v1 HMAC header, including five-minute freshness."""
    if not secret:
        return False
    parts = [piece.strip().split("=", 1) for piece in signature_header.split(",")]
    valid_parts = [(part[0], part[1]) for part in parts if len(part) == 2]
    fields = dict(valid_parts)
    try:
        timestamp = int(fields["t"])
        signatures = [value for key, value in valid_parts if key == "v1"]
    except (KeyError, ValueError):
        return False
    if abs(int(time.time()) - timestamp) > 300:
        return False
    signed = str(timestamp).encode() + b"." + payload
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)


async def create_checkout_session(db, user_id: str, plan_id: str) -> str:
    """Create a Stripe-hosted subscription Checkout session in PLN."""
    if not settings.stripe_secret_key:
        raise BillingConfigurationError("Stripe checkout is not configured")
    plan = plan_catalog().get(plan_id)
    if not plan or plan_id == "free":
        raise ValueError("Unknown paid plan")
    price_id = plan["stripe_price_id"]
    if not price_id:
        raise BillingConfigurationError(f"Stripe price ID is missing for {plan_id}")
    async with db._session() as session:
        existing_subscription = await session.get(BillingSubscription, user_id)
    if (
        existing_subscription
        and _active_plan(existing_subscription, datetime.now(UTC)) != "free"
    ):
        raise BillingConfigurationError(
            "This account already has an active subscription"
        )
    data = [
        ("mode", "subscription"),
        ("payment_method_types[]", "card"),
        ("payment_method_types[]", "blik"),
        ("line_items[0][price]", str(price_id)),
        ("line_items[0][quantity]", "1"),
        (
            "success_url",
            f"{settings.frontend_base_url.rstrip('/')}/settings?billing=return",
        ),
        (
            "cancel_url",
            f"{settings.frontend_base_url.rstrip('/')}/settings?billing=cancelled",
        ),
        ("client_reference_id", user_id),
        ("metadata[user_id]", user_id),
        ("subscription_data[metadata][user_id]", user_id),
    ]
    if existing_subscription and existing_subscription.stripe_customer_id:
        data.append(("customer", existing_subscription.stripe_customer_id))
    async with httpx.AsyncClient(timeout=20) as client:
        price_response = await client.get(
            f"https://api.stripe.com/v1/prices/{price_id}",
            auth=(settings.stripe_secret_key, ""),
        )
        if price_response.is_error:
            logger.warning(
                "Stripe Price lookup failed (%s)", price_response.status_code
            )
            raise BillingConfigurationError("Stripe Price could not be verified")
        price = price_response.json()
        recurring = price.get("recurring") or {}
        if (
            price.get("currency") != "pln"
            or price.get("unit_amount") != plan["price_pln"]
            or recurring.get("interval") != "month"
        ):
            raise BillingConfigurationError(
                "Stripe Price must match the configured PLN monthly catalog"
            )
        response = await client.post(
            "https://api.stripe.com/v1/checkout/sessions",
            content=urlencode(data),
            auth=(settings.stripe_secret_key, ""),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Idempotency-Key": f"cvka-checkout-{user_id}-{plan_id}",
            },
        )
        if response.is_error:
            logger.warning(
                "Stripe checkout session creation failed (%s)", response.status_code
            )
            raise BillingConfigurationError("Stripe could not create checkout")
        checkout_url = response.json().get("url")
    if not isinstance(checkout_url, str) or not checkout_url.startswith("https://"):
        raise BillingConfigurationError("Stripe returned an invalid checkout URL")
    return checkout_url


async def apply_stripe_event(db, event: dict) -> bool:
    """Apply one verified subscription event exactly once; ignore other event types."""
    event_id = event.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("Stripe event ID is required")
    async with db._write_session() as session:
        if await session.get(StripeWebhookEvent, event_id):
            return False
        session.add(StripeWebhookEvent(event_id=event_id))
        event_type = event.get("type")
        obj = event.get("data", {}).get("object", {})
        if event_type in {
            "customer.subscription.created",
            "customer.subscription.updated",
            "customer.subscription.deleted",
        }:
            metadata = obj.get("metadata") or {}
            user_id = metadata.get("user_id")
            subscription_id = obj.get("id")
            if not isinstance(user_id, str) or not isinstance(subscription_id, str):
                raise ValueError("Stripe subscription is missing CVKA account metadata")
            if event_type == "customer.subscription.deleted":
                status = "canceled"
            else:
                status = str(obj.get("status") or "inactive")
            price_id = (
                ((obj.get("items") or {}).get("data") or [{}])[0]
                .get("price", {})
                .get("id")
            )
            plan_id = next(
                (
                    key
                    for key in ("plus", "pro")
                    if plan_catalog()[key]["stripe_price_id"] == price_id
                ),
                None,
            )
            if plan_id is None:
                raise ValueError("Stripe subscription has an unknown price")
            row = await session.get(BillingSubscription, user_id)
            event_updated_at = datetime.fromtimestamp(
                int(event.get("created", time.time())), UTC
            ).isoformat()
            if row is not None and row.updated_at and row.updated_at > event_updated_at:
                await session.commit()
                return True
            if row is None:
                row = BillingSubscription(user_id=user_id)
                session.add(row)
            row.stripe_customer_id = obj.get("customer")
            row.stripe_subscription_id = subscription_id
            row.plan_id = plan_id
            row.status = status
            start = obj.get("current_period_start")
            end = obj.get("current_period_end")
            row.current_period_start = (
                datetime.fromtimestamp(start, UTC).isoformat() if start else None
            )
            row.current_period_end = (
                datetime.fromtimestamp(end, UTC).isoformat() if end else None
            )
            row.cancel_at_period_end = bool(obj.get("cancel_at_period_end"))
            row.updated_at = event_updated_at
        await session.commit()
        return True


async def claim_admin_bootstrap(db, user_id: str, code: str) -> bool:
    """Grant admin once to a Google-linked account without storing the code."""
    expected = settings.admin_bootstrap_code.get_secret_value()
    if not expected or not hmac.compare_digest(code.encode(), expected.encode()):
        raise ValueError("Invalid administrator code")
    async with db._write_session() as session:
        google_identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.user_id == user_id,
                OAuthIdentity.provider == "google",
            )
        )
        if google_identity is None:
            raise PermissionError("Google sign-in is required")
        grant = await session.get(AdminBootstrap, "google-admin")
        if grant and grant.consumed_at:
            raise PermissionError("Administrator bootstrap has already been used")
        if grant is None:
            grant = AdminBootstrap(bootstrap_id="google-admin")
            session.add(grant)
        account = await session.get(BillingAccount, user_id)
        if account is None:
            account = BillingAccount(user_id=user_id)
            session.add(account)
        account.is_admin = True
        grant.granted_user_id = user_id
        grant.consumed_at = _now_iso()
        await session.commit()
        return True
