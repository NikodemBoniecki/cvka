import asyncio
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.services.billing import (
    BillingLimitError,
    apply_free_promo,
    apply_stripe_event,
    claim_admin_bootstrap,
    entitlement_snapshot,
    reserve_match,
    settle_match,
    verify_stripe_signature,
)


@pytest.mark.asyncio
async def test_free_account_gets_three_one_time_matches_and_promo_raises_limit_to_five():
    from app.database import db

    first = await entitlement_snapshot(db, "account-free")
    assert first["limit"] == 3
    assert first["remaining"] == 3

    assert await apply_free_promo(db, "account-free", "221") is True
    assert await apply_free_promo(db, "account-free", "221") is False
    after = await entitlement_snapshot(db, "account-free")
    assert after["limit"] == 5


@pytest.mark.asyncio
async def test_match_reservations_are_atomic_idempotent_and_released_on_failure():
    from app.database import db

    for index in range(3):
        assert await reserve_match(db, "account-atomic", f"op-{index}")
    with pytest.raises(BillingLimitError):
        await reserve_match(db, "account-atomic", "op-over-limit")

    # A retry for an existing operation returns its original reservation.
    assert await reserve_match(db, "account-atomic", "op-0")
    await settle_match(db, "account-0", "missing", success=False)
    await settle_match(db, "account-atomic", "op-0", success=False)
    assert await reserve_match(db, "account-atomic", "op-over-limit")


@pytest.mark.asyncio
async def test_paid_entitlement_expires_with_subscription_period():
    from app.database import db
    from app.services.billing import set_subscription_for_test

    now = datetime.now(UTC)
    await set_subscription_for_test(
        db,
        "account-expired",
        "plus",
        status="canceled",
        period_start=now - timedelta(days=31),
        period_end=now - timedelta(days=1),
    )
    snapshot = await entitlement_snapshot(db, "account-expired", now=now)
    assert snapshot["plan_id"] == "free"
    assert snapshot["limit"] == 3


@pytest.mark.asyncio
async def test_concurrent_reservations_cannot_exceed_free_limit():
    from app.database import db

    outcomes = await asyncio.gather(
        *(reserve_match(db, "account-race", f"race-{index}") for index in range(8)),
        return_exceptions=True,
    )
    assert sum(outcome is True for outcome in outcomes) == 3
    assert sum(isinstance(outcome, BillingLimitError) for outcome in outcomes) == 5


def test_webhook_signature_accepts_fresh_matching_signature_and_rejects_bad_or_stale():
    now = int(time.time())
    payload = b'{"id":"evt_1"}'
    signed = str(now).encode() + b"." + payload
    digest = hmac.new(b"whsec_test", signed, hashlib.sha256).hexdigest()
    assert verify_stripe_signature(payload, f"t={now},v1={digest}", "whsec_test")
    assert not verify_stripe_signature(payload, f"t={now},v1=bad", "whsec_test")
    stale = now - 301
    stale_digest = hmac.new(
        b"whsec_test", str(stale).encode() + b"." + payload, hashlib.sha256
    ).hexdigest()
    assert not verify_stripe_signature(
        payload, f"t={stale},v1={stale_digest}", "whsec_test"
    )


@pytest.mark.asyncio
async def test_stripe_webhook_is_idempotent_and_canceled_subscription_loses_access(
    monkeypatch: pytest.MonkeyPatch,
):
    from app.config import settings
    from app.database import db

    monkeypatch.setattr(settings, "stripe_price_plus_monthly", "price_plus_test")
    now = int(time.time())
    event = {
        "id": "evt_subscription_test",
        "type": "customer.subscription.updated",
        "created": now,
        "data": {
            "object": {
                "id": "sub_test",
                "customer": "cus_test",
                "status": "active",
                "current_period_start": now - 60,
                "current_period_end": now + 86400,
                "cancel_at_period_end": False,
                "metadata": {"user_id": "account-webhook"},
                "items": {"data": [{"price": {"id": "price_plus_test"}}]},
            }
        },
    }
    assert await apply_stripe_event(db, event) is True
    assert await apply_stripe_event(db, event) is False
    assert (await entitlement_snapshot(db, "account-webhook"))["plan_id"] == "plus"

    canceled = json.loads(json.dumps(event))
    canceled["id"] = "evt_subscription_deleted"
    canceled["type"] = "customer.subscription.deleted"
    canceled["created"] = now + 1
    assert await apply_stripe_event(db, canceled) is True
    assert (await entitlement_snapshot(db, "account-webhook"))["plan_id"] == "free"


@pytest.mark.asyncio
async def test_admin_bootstrap_requires_google_and_only_grants_once(
    monkeypatch: pytest.MonkeyPatch,
):
    from pydantic import SecretStr

    from app.config import settings
    from app.database import db
    from app.models import OAuthIdentity

    monkeypatch.setattr(
        settings, "admin_bootstrap_code", SecretStr("test-bootstrap-secret")
    )
    with pytest.raises(ValueError, match="Invalid administrator code"):
        await claim_admin_bootstrap(db, "account-admin", "wrong")
    with pytest.raises(PermissionError, match="Google sign-in"):
        await claim_admin_bootstrap(db, "account-admin", "test-bootstrap-secret")

    async with db._write_session() as session:
        session.add(
            OAuthIdentity(
                identity_id="google-identity-admin-test",
                provider="google",
                subject="google-subject-test",
                user_id="account-admin",
            )
        )
        await session.commit()
    assert await claim_admin_bootstrap(db, "account-admin", "test-bootstrap-secret")
    assert (await entitlement_snapshot(db, "account-admin"))["plan_id"] == "admin"
    for index in range(10):
        assert await reserve_match(db, "account-admin", f"admin-operation-{index}")
    with pytest.raises(PermissionError, match="already been used"):
        await claim_admin_bootstrap(db, "account-admin", "test-bootstrap-secret")


@pytest.mark.asyncio
async def test_auth_session_retains_google_provider_for_admin_bootstrap_gate():
    from app.routers.auth import _create_session, resolve_session

    token, _user = await _create_session(
        "google",
        {
            "subject": f"google-subject-{uuid4().hex}",
            "email": "candidate@example.com",
            "display_name": "Candidate",
            "picture_url": None,
        },
    )
    resolved = await resolve_session(token)
    assert resolved is not None
    assert resolved._oauth_provider == "google"


@pytest.mark.asyncio
async def test_queue_backend_rejects_tailoring_when_free_entitlement_is_exhausted():
    from fastapi import HTTPException

    from app.database import db
    from app.routers.jobs import _create_tailoring_item
    from app.schemas.models import JobQueueAddRequest
    from app.services.billing import reserve_match, settle_match
    from app.tenancy import reset_tenant_id, set_tenant_id

    token = set_tenant_id("account-gated-route")
    try:
        resume = await db.create_resume(
            content='{"full_name":"Test Candidate"}',
            content_type="json",
            is_master=True,
            processing_status="ready",
            processed_data={"full_name": "Test Candidate"},
        )
        for index in range(3):
            operation_id = f"used-{index}"
            await reserve_match(db, "account-gated-route", operation_id)
            await settle_match(db, "account-gated-route", operation_id, success=True)
        with pytest.raises(HTTPException) as error:
            await _create_tailoring_item(
                JobQueueAddRequest(
                    resume_id=resume["resume_id"],
                    job_description="Software Engineer: Python and PostgreSQL",
                ),
                visible_in_queue=True,
            )
        assert error.value.status_code == 402
    finally:
        reset_tenant_id(token)


@pytest.mark.asyncio
async def test_stripe_checkout_requests_card_and_blik_for_pln_subscription(
    monkeypatch: pytest.MonkeyPatch, respx_mock
):
    import httpx

    from app.config import settings
    from app.database import db
    from app.services.billing import create_checkout_session, plan_catalog

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_mocked")
    monkeypatch.setattr(settings, "stripe_price_plus_monthly", "price_plus_test")
    assert plan_catalog()["plus"]["price_pln"] == 2900
    assert plan_catalog()["plus"]["match_limit"] == 30
    respx_mock.get("https://api.stripe.com/v1/prices/price_plus_test").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "price_plus_test",
                "currency": "pln",
                "unit_amount": 2900,
                "recurring": {"interval": "month"},
            },
        )
    )
    respx_mock.post("https://api.stripe.com/v1/checkout/sessions").mock(
        return_value=httpx.Response(
            200, json={"url": "https://checkout.stripe.test/session"}
        )
    )
    checkout_url = await create_checkout_session(db, "account-checkout", "plus")
    assert checkout_url == "https://checkout.stripe.test/session"
    request_data = httpx.QueryParams(respx_mock.calls.last.request.content.decode())
    assert request_data.get_list("payment_method_types[]") == ["card", "blik"]
    assert request_data["mode"] == "subscription"
    assert request_data["line_items[0][price]"] == "price_plus_test"


@pytest.mark.asyncio
async def test_stripe_checkout_rejects_price_not_matching_pln_monthly_catalog(
    monkeypatch: pytest.MonkeyPatch, respx_mock
):
    import httpx

    from app.config import settings
    from app.database import db
    from app.services.billing import BillingConfigurationError, create_checkout_session

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_mocked")
    monkeypatch.setattr(settings, "stripe_price_plus_monthly", "price_wrong_currency")
    respx_mock.get("https://api.stripe.com/v1/prices/price_wrong_currency").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "price_wrong_currency",
                "currency": "usd",
                "unit_amount": 2900,
                "recurring": {"interval": "month"},
            },
        )
    )
    checkout_route = respx_mock.post("https://api.stripe.com/v1/checkout/sessions")

    with pytest.raises(BillingConfigurationError, match="PLN monthly catalog"):
        await create_checkout_session(db, "account-invalid-price", "plus")
    assert checkout_route.called is False


@pytest.mark.asyncio
async def test_webhook_route_requires_signature_and_returns_idempotent_ack(
    monkeypatch: pytest.MonkeyPatch,
):
    from app.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_route_test")
    payload = json.dumps(
        {"id": f"evt_route_{uuid4().hex}", "type": "test.event"}
    ).encode()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        invalid = await client.post(
            "/api/v1/billing/webhook",
            content=payload,
            headers={"Content-Type": "application/json", "Stripe-Signature": "bad"},
        )
        assert invalid.status_code == 400

        timestamp = int(time.time())
        digest = hmac.new(
            b"whsec_route_test",
            str(timestamp).encode() + b"." + payload,
            hashlib.sha256,
        ).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "Stripe-Signature": f"t={timestamp},v1={digest}",
        }
        accepted = await client.post(
            "/api/v1/billing/webhook", content=payload, headers=headers
        )
        repeated = await client.post(
            "/api/v1/billing/webhook", content=payload, headers=headers
        )

    assert accepted.json() == {"received": True, "applied": True}
    assert repeated.json() == {"received": True, "applied": False}
