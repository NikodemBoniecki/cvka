"""Stripe-hosted Checkout and verified one-time package webhooks."""

import hashlib
import hmac
import logging
import time
from datetime import UTC, datetime
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models import StripeWebhookEvent
from app.services.package_entitlements import grant_package_purchase, package_catalog

logger = logging.getLogger(__name__)


class BillingConfigurationError(ValueError):
    """Stripe is unavailable or its Price conflicts with CVKA's catalog."""


def verify_stripe_signature(payload: bytes, signature_header: str, secret: str) -> bool:
    """Verify Stripe's timestamped v1 HMAC header, including five-minute freshness."""
    if not secret:
        return False
    parts = [piece.strip().split("=", 1) for piece in signature_header.split(",")]
    valid_parts = [(part[0], part[1]) for part in parts if len(part) == 2]
    fields = dict(valid_parts)
    try:
        timestamp = int(fields["t"])
    except (KeyError, ValueError):
        return False
    signatures = [value for key, value in valid_parts if key == "v1"]
    if abs(int(time.time()) - timestamp) > 300:
        return False
    signed = str(timestamp).encode() + b"." + payload
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)


def _price_setting(package_id: str) -> str:
    """Read only server-owned Stripe Price IDs for the fixed match catalog."""
    price_id = getattr(settings, f"stripe_price_{package_id}", "")
    if not isinstance(price_id, str) or not price_id.strip():
        raise BillingConfigurationError(f"Stripe Price ID is missing for {package_id}")
    return price_id.strip()


async def create_package_checkout_session(db, user_id: str, package_id: str) -> str:
    """Create an embedded one-time PLN Checkout session for a trusted package."""
    del db  # Checkout creation does not persist payment or entitlement state.
    if not settings.stripe_secret_key:
        raise BillingConfigurationError("Stripe checkout is not configured")
    package = next(
        (item for item in package_catalog() if item["package_id"] == package_id),
        None,
    )
    if package is None:
        raise ValueError("Unknown package")
    price_id = _price_setting(package_id)
    price_amount = int(package["price_pln_grosz"])
    data = [
        ("mode", "payment"),
        ("ui_mode", "form"),
        ("billing_address_collection", "auto"),
        ("phone_number_collection[enabled]", "false"),
        ("automatic_tax[enabled]", "false"),
        ("submit_type", "auto"),
        ("integration_identifier", "custom_embedded_web_0001"),
        ("line_items[0][price]", price_id),
        ("line_items[0][quantity]", "1"),
        (
            "return_url",
            f"{settings.frontend_base_url.rstrip('/')}/settings?billing=return",
        ),
        ("client_reference_id", user_id),
        ("metadata[user_id]", user_id),
        ("metadata[package_id]", package_id),
        ("payment_intent_data[metadata][user_id]", user_id),
        ("payment_intent_data[metadata][package_id]", package_id),
    ]
    async with httpx.AsyncClient(timeout=20) as client:
        try:
            price_response = await client.get(
                f"https://api.stripe.com/v1/prices/{price_id}",
                auth=(settings.stripe_secret_key, ""),
            )
        except httpx.HTTPError as error:
            logger.warning("Stripe Price lookup is temporarily unavailable")
            raise BillingConfigurationError(
                "Stripe is temporarily unavailable"
            ) from error
        if price_response.is_error:
            logger.warning(
                "Stripe Price lookup failed (%s)", price_response.status_code
            )
            raise BillingConfigurationError("Stripe Price could not be verified")
        try:
            price = price_response.json()
        except ValueError as error:
            raise BillingConfigurationError(
                "Stripe Price response could not be verified"
            ) from error
        if (
            price.get("id") != price_id
            or price.get("active") is not True
            or price.get("currency") != "pln"
            or price.get("unit_amount") != price_amount
            or price.get("recurring") is not None
        ):
            raise BillingConfigurationError(
                "Stripe Price must match the one-time PLN package catalog"
            )
        try:
            response = await client.post(
                "https://api.stripe.com/v1/checkout/sessions",
                content=urlencode(data),
                auth=(settings.stripe_secret_key, ""),
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Stripe-Version": "2026-07-29.dahlia",
                    "Idempotency-Key": f"cvka-purchase-{user_id}-{package_id}-{uuid4().hex}",
                },
            )
        except httpx.HTTPError as error:
            logger.warning("Stripe Checkout is temporarily unavailable")
            raise BillingConfigurationError(
                "Stripe is temporarily unavailable"
            ) from error
        if response.is_error:
            logger.warning(
                "Stripe Checkout session creation failed (%s)", response.status_code
            )
            raise BillingConfigurationError("Stripe could not create checkout")
        try:
            client_secret = response.json().get("client_secret")
        except (ValueError, AttributeError) as error:
            raise BillingConfigurationError(
                "Stripe returned an invalid checkout response"
            ) from error
    if not isinstance(client_secret, str) or not client_secret.strip():
        raise BillingConfigurationError("Stripe returned an invalid client secret")
    return client_secret


async def _record_webhook_event(db, event_id: str) -> bool:
    """Persist an event after idempotent fulfillment."""
    try:
        async with db._write_session() as session:
            if await session.get(StripeWebhookEvent, event_id):
                return False
            session.add(StripeWebhookEvent(event_id=event_id))
            await session.commit()
        return True
    except IntegrityError:
        # Purchase grants are independently idempotent by Checkout Session ID.
        return False


async def apply_stripe_package_event(db, event: dict) -> bool:
    """Grant a package only from a paid, verified Checkout Session event."""
    event_id = event.get("id")
    event_type = event.get("type")
    if not isinstance(event_id, str) or not event_id:
        raise ValueError("Stripe event ID is required")
    if event_type not in {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }:
        return False
    async with db._session() as session:
        if await session.get(StripeWebhookEvent, event_id):
            return False
    session_object = (event.get("data") or {}).get("object") or {}
    if (
        session_object.get("mode") != "payment"
        or session_object.get("payment_status") != "paid"
    ):
        return False
    metadata = session_object.get("metadata") or {}
    user_id = metadata.get("user_id")
    package_id = metadata.get("package_id")
    session_id = session_object.get("id")
    if (
        not isinstance(user_id, str)
        or session_object.get("client_reference_id") != user_id
        or not isinstance(package_id, str)
        or not isinstance(session_id, str)
    ):
        raise ValueError("Paid Checkout Session is missing CVKA metadata")
    amount_total = session_object.get("amount_total")
    currency = session_object.get("currency")
    if not isinstance(amount_total, int) or isinstance(amount_total, bool):
        raise ValueError("Paid Checkout Session has an invalid amount")
    try:
        paid_at = datetime.fromtimestamp(int(event["created"]), UTC)
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as error:
        raise ValueError("Stripe event has an invalid creation time") from error
    granted = await grant_package_purchase(
        db,
        user_id,
        session_id,
        package_id,
        amount_total,
        currency,
        paid_at,
    )
    await _record_webhook_event(db, event_id)
    return granted
