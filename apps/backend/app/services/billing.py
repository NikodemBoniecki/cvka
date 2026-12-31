"""CVKA product entitlements, Stripe checkout, and verified webhook handling.

This module deliberately owns the distinction between product match usage and
the existing OpenRouter resume-creation quota. Callers reserve an operation ID
before work, then settle it once a tailored resume has been persisted.
"""

import hashlib
import hmac
import logging
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request
from sqlalchemy import func, select

from app.config import settings
from app.models import (
    AdminBootstrap,
    BillingAccount,
    BillingPackagePurchase,
    BillingSubscription,
    MatchUsage,
    OAuthIdentity,
    StripeWebhookEvent,
)
from app.services.package_entitlements import (
    PACKAGE_CATALOG,
    grant_package_purchase,
    purchased_match_balance,
)

logger = logging.getLogger(__name__)


class BillingLimitError(ValueError):
    """The account has no remaining match entitlement."""


class BillingAIAccessError(PermissionError):
    """The account has no active 30-day non-matching AI feature entitlement."""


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


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (
        parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    )


async def entitlement_snapshot(db, user_id: str, *, now: datetime | None = None):
    """Return trial/package match balances and the current 30-day AI entitlement."""
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    async with db._write_session() as session:
        account = await session.get(BillingAccount, user_id)
        is_admin = bool(account and account.is_admin)
        trial_matches_total = 5 if account and account.promo_221_redeemed_at else 3
        trial_matches_used = int(
            await session.scalar(
                select(func.count(MatchUsage.usage_id)).where(
                    MatchUsage.user_id == user_id,
                    MatchUsage.period_start == "free",
                    MatchUsage.credit_purchase_id.is_(None),
                    MatchUsage.status.in_(["reserved", "completed"]),
                )
            )
        )
        ai_access_until = account.model_features_expires_at if account else None
        expiry = _parse_utc(ai_access_until)
        ai_access_active = is_admin or bool(expiry and expiry > moment)
    purchased_remaining, purchased_total = await purchased_match_balance(db, user_id)
    from app.services.ai_fair_use import ai_fair_use_snapshot

    fair_use = await ai_fair_use_snapshot(db, user_id, now=moment)
    purchased_used = purchased_total - purchased_remaining
    trial_matches_remaining = max(0, trial_matches_total - trial_matches_used)
    matches_remaining = trial_matches_remaining + purchased_remaining
    all_features = is_admin or ai_access_active
    return {
        "is_admin": is_admin,
        "trial_matches_remaining": None if is_admin else trial_matches_remaining,
        "purchased_matches_remaining": None if is_admin else purchased_remaining,
        "matches_remaining": None if is_admin else matches_remaining,
        "ai_access_active": ai_access_active,
        "ai_access_until": ai_access_until,
        **fair_use,
        "all_features": all_features,
        # Compatibility fields for the existing settings UI during migration.
        "plan_id": "admin" if is_admin else "free",
        "plan_name": "Admin" if is_admin else plan_catalog()["free"]["name"],
        "price_pln": 0 if is_admin else plan_catalog()["free"]["price_pln"],
        "interval": "unlimited" if is_admin else "once",
        "limit": None if is_admin else trial_matches_total + purchased_total,
        "used": trial_matches_used + purchased_used,
        "remaining": None if is_admin else matches_remaining,
        "period_start": "lifetime",
        "period_end": ai_access_until,
        "promo_221_redeemed": bool(account and account.promo_221_redeemed_at),
    }


async def require_ai_access(db, user_id: str, *, now: datetime | None = None) -> None:
    """Require admin or active package AI days for non-matching model features."""
    snapshot = await entitlement_snapshot(db, user_id, now=now)
    if not snapshot["ai_access_active"]:
        raise BillingAIAccessError("An active AI feature package is required")


async def require_request_ai_access(request: Request) -> AsyncIterator[None]:
    """Reserve and settle one fair-use action around a model-backed HTTP route."""
    from app.database import db as default_db
    from app.services.ai_fair_use import AIFairUseLimitError, ai_feature_action
    from app.tenancy import current_tenant_id

    billing_db = getattr(request.app.state, "billing_db", default_db)
    route = request.scope.get("route")
    action_name = getattr(route, "name", None) or request.url.path
    operation_id = request.headers.get("X-AI-Action-ID")
    try:
        async with ai_feature_action(
            billing_db,
            current_tenant_id() or "local",
            action_name,
            operation_id=operation_id,
        ):
            yield
    except BillingAIAccessError as error:
        raise HTTPException(
            status_code=402,
            detail="An active AI feature package is required",
        ) from error
    except AIFairUseLimitError as error:
        raise HTTPException(status_code=402, detail=str(error)) from error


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
    """Reserve trial matches first, then oldest lifetime purchase credit."""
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
        is_admin = bool(account and account.is_admin)
        trial_limit = 5 if account and account.promo_221_redeemed_at else 3
        trial_used = int(
            await session.scalar(
                select(func.count(MatchUsage.usage_id)).where(
                    MatchUsage.user_id == user_id,
                    MatchUsage.period_start == "free",
                    MatchUsage.credit_purchase_id.is_(None),
                    MatchUsage.status.in_(["reserved", "completed"]),
                )
            )
        )

        purchase_id = previous.credit_purchase_id if previous else None
        if is_admin:
            period_start = "admin"
            credit_source = "admin"
            purchase_id = None
        elif purchase_id:
            purchase = await session.get(BillingPackagePurchase, purchase_id)
            if purchase is None or purchase.user_id != user_id:
                raise BillingLimitError("Purchased match credit is no longer available")
            if purchase.matches_remaining <= 0:
                raise BillingLimitError("No purchased match credits remain")
            purchase.matches_remaining -= 1
            period_start = "purchased"
            credit_source = "purchase"
        elif trial_used < trial_limit:
            period_start = "free"
            credit_source = "trial"
            purchase_id = None
        else:
            purchase = await session.scalar(
                select(BillingPackagePurchase)
                .where(
                    BillingPackagePurchase.user_id == user_id,
                    BillingPackagePurchase.matches_remaining > 0,
                )
                .order_by(
                    BillingPackagePurchase.paid_at,
                    BillingPackagePurchase.purchase_id,
                )
                .limit(1)
            )
            if purchase is None:
                raise BillingLimitError("No matches remaining on this account")
            purchase.matches_remaining -= 1
            purchase_id = purchase.purchase_id
            period_start = "purchased"
            credit_source = "purchase"
        if previous:
            previous.status = "reserved"
            previous.period_start = period_start
            previous.credit_source = credit_source
            previous.credit_purchase_id = purchase_id
            previous.updated_at = _now_iso()
        else:
            session.add(
                MatchUsage(
                    usage_id=str(uuid4()),
                    user_id=user_id,
                    operation_id=operation_id,
                    period_start=period_start,
                    credit_source=credit_source,
                    credit_purchase_id=purchase_id,
                    status="reserved",
                )
            )
        await session.commit()
        return True


async def settle_match(db, user_id: str, operation_id: str, *, success: bool) -> None:
    """Consume a successful reservation or restore its purchased credit on failure."""
    async with db._write_session() as session:
        row = await session.scalar(
            select(MatchUsage).where(
                MatchUsage.user_id == user_id,
                MatchUsage.operation_id == operation_id,
            )
        )
        if row is None:
            return
        if row.status != "reserved":
            return
        if not success and row.credit_purchase_id:
            purchase = await session.get(BillingPackagePurchase, row.credit_purchase_id)
            if purchase and purchase.user_id == user_id:
                purchase.matches_remaining = min(
                    purchase.match_count, purchase.matches_remaining + 1
                )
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


async def create_checkout_session(db, user_id: str, package_id: str) -> str:
    """Create an embedded one-time package Checkout session in PLN."""
    if not settings.stripe_secret_key:
        raise BillingConfigurationError("Stripe checkout is not configured")
    package = PACKAGE_CATALOG.get(package_id)
    if package is None:
        raise ValueError("Unknown package ID")
    async with db._session() as session:
        existing_subscription = await session.get(BillingSubscription, user_id)
    data = [
        ("mode", "payment"),
        ("ui_mode", "form"),
        ("billing_address_collection", "auto"),
        ("phone_number_collection[enabled]", "false"),
        ("automatic_tax[enabled]", "false"),
        ("submit_type", "auto"),
        ("integration_identifier", "custom_embedded_web_0001"),
        ("line_items[0][price_data][currency]", "pln"),
        (
            "line_items[0][price_data][unit_amount]",
            str(package["price_pln_grosz"]),
        ),
        (
            "line_items[0][price_data][product_data][name]",
            f"CVKA {package['match_count']} match credits + 30 days AI access",
        ),
        ("line_items[0][quantity]", "1"),
        (
            "return_url",
            f"{settings.frontend_base_url.rstrip('/')}/settings?billing=return",
        ),
        ("client_reference_id", user_id),
        ("metadata[user_id]", user_id),
        ("metadata[package_id]", package_id),
    ]
    if existing_subscription and existing_subscription.stripe_customer_id:
        data.append(("customer", existing_subscription.stripe_customer_id))
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://api.stripe.com/v1/checkout/sessions",
            content=urlencode(data),
            auth=(settings.stripe_secret_key, ""),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Stripe-Version": "2026-07-29.dahlia",
                "Idempotency-Key": f"cvka-checkout-{user_id}-{package_id}-{uuid4().hex}",
            },
        )
        if response.is_error:
            logger.warning(
                "Stripe checkout session creation failed (%s)", response.status_code
            )
            raise BillingConfigurationError("Stripe could not create checkout")
        client_secret = response.json().get("client_secret")
    if not isinstance(client_secret, str) or not client_secret.strip():
        raise BillingConfigurationError("Stripe returned an invalid client secret")
    return client_secret


async def apply_stripe_event(db, event: dict) -> bool:
    """Apply a one-time package payment or preserve legacy subscription state."""
    event_id = event.get("id")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("Stripe event ID is required")
    event_type = event.get("type")
    if event_type in {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }:
        obj = event.get("data", {}).get("object", {})
        async with db._session() as session:
            if await session.get(StripeWebhookEvent, event_id):
                return False
        if obj.get("mode") != "payment" or obj.get("payment_status") != "paid":
            async with db._write_session() as session:
                if await session.get(StripeWebhookEvent, event_id):
                    return False
                session.add(StripeWebhookEvent(event_id=event_id))
                await session.commit()
            return False
        metadata = obj.get("metadata") or {}
        user_id = metadata.get("user_id") or obj.get("client_reference_id")
        checkout_session_id = obj.get("id")
        package_id = metadata.get("package_id")
        if not isinstance(user_id, str) or not isinstance(checkout_session_id, str):
            raise ValueError("Stripe Checkout Session is missing account metadata")
        granted = await grant_package_purchase(
            db,
            user_id,
            checkout_session_id,
            package_id,
            obj.get("amount_total"),
            obj.get("currency"),
            datetime.now(UTC),
        )
        async with db._write_session() as session:
            if await session.get(StripeWebhookEvent, event_id):
                return False
            session.add(StripeWebhookEvent(event_id=event_id))
            await session.commit()
        return granted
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
