import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.services.stripe_payments import (
    BillingConfigurationError,
    apply_stripe_package_event,
    create_package_checkout_session,
    verify_stripe_signature,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("package_id", "price_id", "amount", "count"),
    [
        ("match_10", "price_match_10", 499, 10),
        ("match_20", "price_match_20", 899, 20),
        ("match_50", "price_match_50", 1999, 50),
    ],
)
async def test_checkout_creates_embedded_session_from_trusted_catalog(
    monkeypatch: pytest.MonkeyPatch,
    respx_mock,
    package_id: str,
    price_id: str,
    amount: int,
    count: int,
):
    import httpx

    from app.config import settings
    from app.database import db

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_only")
    monkeypatch.setattr(settings, f"stripe_price_{package_id}", price_id)
    respx_mock.get(f"https://api.stripe.com/v1/prices/{price_id}").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": price_id,
                "active": True,
                "currency": "pln",
                "unit_amount": amount,
                "recurring": None,
            },
        )
    )
    respx_mock.post("https://api.stripe.com/v1/checkout/sessions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": f"cs_test_{package_id}",
                "client_secret": f"cs_test_{package_id}_secret_test",
            },
        )
    )

    client_secret = await create_package_checkout_session(db, "user-123", package_id)
    request = respx_mock.calls.last.request
    params = httpx.QueryParams(request.content.decode())
    assert client_secret == f"cs_test_{package_id}_secret_test"
    assert params["mode"] == "payment"
    assert params["ui_mode"] == "form"
    assert params["billing_address_collection"] == "auto"
    assert params["phone_number_collection[enabled]"] == "false"
    assert params["automatic_tax[enabled]"] == "false"
    assert params["submit_type"] == "auto"
    assert params["integration_identifier"] == "custom_embedded_web_0001"
    assert params["return_url"] == "http://localhost:3000/settings?billing=return"
    assert "success_url" not in params
    assert "cancel_url" not in params
    assert "payment_method_types[]" not in params
    assert "payment_method_collection" not in params
    assert request.headers["Stripe-Version"] == "2026-07-29.dahlia"
    assert params["line_items[0][price]"] == price_id
    assert params["line_items[0][quantity]"] == "1"
    assert params["metadata[package_id]"] == package_id
    assert params["metadata[user_id]"] == "user-123"
    assert params["payment_intent_data[metadata][user_id]"] == "user-123"
    assert count in {10, 20, 50}


@pytest.mark.asyncio
async def test_checkout_rejects_unknown_package_and_untrusted_stripe_price(
    monkeypatch: pytest.MonkeyPatch, respx_mock
):
    import httpx

    from app.config import settings
    from app.database import db

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_only")
    with pytest.raises(ValueError, match="Unknown package"):
        await create_package_checkout_session(db, "user-123", "match_999")

    monkeypatch.setattr(settings, "stripe_price_match_10", "price_wrong")
    respx_mock.get("https://api.stripe.com/v1/prices/price_wrong").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "price_wrong",
                "active": True,
                "currency": "usd",
                "unit_amount": 499,
                "recurring": {"interval": "month"},
            },
        )
    )
    checkout_route = respx_mock.post("https://api.stripe.com/v1/checkout/sessions")
    with pytest.raises(BillingConfigurationError, match="catalog"):
        await create_package_checkout_session(db, "user-123", "match_10")
    assert checkout_route.called is False


@pytest.mark.asyncio
async def test_checkout_catalog_exposes_only_fixed_package_contract():
    from app.routers.billing import catalog

    assert await catalog() == {
        "currency": "PLN",
        "packages": [
            {
                "package_id": "match_10",
                "match_count": 10,
                "price_pln_grosz": 499,
                "ai_access_days": 30,
                "match_expiry": "never",
            },
            {
                "package_id": "match_20",
                "match_count": 20,
                "price_pln_grosz": 899,
                "ai_access_days": 30,
                "match_expiry": "never",
            },
            {
                "package_id": "match_50",
                "match_count": 50,
                "price_pln_grosz": 1999,
                "ai_access_days": 30,
                "match_expiry": "never",
            },
        ],
    }


@pytest.mark.asyncio
async def test_checkout_route_returns_client_secret_for_embedded_form(
    monkeypatch: pytest.MonkeyPatch,
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.routers import billing

    create_session = AsyncMock(return_value="cs_embedded_secret_test")
    monkeypatch.setattr(billing, "create_package_checkout_session", create_session)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(billing_db=object())),
        state=SimpleNamespace(user=SimpleNamespace(user_id="user-embedded")),
    )

    assert await billing.checkout(request, "match_20") == {
        "client_secret": "cs_embedded_secret_test"
    }
    create_session.assert_awaited_once_with(
        request.app.state.billing_db, "user-embedded", "match_20"
    )


@pytest.mark.asyncio
async def test_checkout_transport_failure_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch, respx_mock
):
    import httpx

    from app.config import settings
    from app.database import db

    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_only")
    monkeypatch.setattr(settings, "stripe_price_match_10", "price_match_10")
    respx_mock.get("https://api.stripe.com/v1/prices/price_match_10").mock(
        side_effect=httpx.ConnectError("offline")
    )

    with pytest.raises(BillingConfigurationError, match="temporarily unavailable"):
        await create_package_checkout_session(db, "user-123", "match_10")


@pytest.mark.asyncio
async def test_legacy_checkout_helper_uses_embedded_form_and_preserves_customer(
    monkeypatch: pytest.MonkeyPatch, respx_mock
):
    import httpx

    from app.config import settings
    from app.database import db
    from app.models import BillingSubscription
    from app.services.billing import create_checkout_session

    user_id = f"legacy-embedded-{uuid4().hex}"
    async with db._write_session() as session:
        session.add(
            BillingSubscription(
                user_id=user_id,
                stripe_customer_id="cus_keep_this",
                plan_id="free",
                status="inactive",
            )
        )
        await session.commit()
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_only")
    respx_mock.post("https://api.stripe.com/v1/checkout/sessions").mock(
        return_value=httpx.Response(
            200,
            json={"client_secret": "cs_legacy_secret_test"},
        )
    )

    client_secret = await create_checkout_session(db, user_id, "match_10")
    request = respx_mock.calls.last.request
    params = httpx.QueryParams(request.content.decode())
    assert client_secret == "cs_legacy_secret_test"
    assert params["mode"] == "payment"
    assert params["ui_mode"] == "form"
    assert params["billing_address_collection"] == "auto"
    assert params["phone_number_collection[enabled]"] == "false"
    assert params["automatic_tax[enabled]"] == "false"
    assert params["submit_type"] == "auto"
    assert params["integration_identifier"] == "custom_embedded_web_0001"
    assert params["return_url"] == "http://localhost:3000/settings?billing=return"
    assert "success_url" not in params
    assert "cancel_url" not in params
    assert "payment_method_types[]" not in params
    assert "payment_method_collection" not in params
    assert request.headers["Stripe-Version"] == "2026-07-29.dahlia"
    assert params["line_items[0][price_data][unit_amount]"] == "499"
    assert params["client_reference_id"] == user_id
    assert params["metadata[user_id]"] == user_id
    assert params["metadata[package_id]"] == "match_10"
    assert params["customer"] == "cus_keep_this"


@pytest.mark.asyncio
async def test_paid_checkout_webhook_grants_package_once_and_ignores_browser_return():
    from app.database import db
    from app.services.billing import entitlement_snapshot

    user_id = f"stripe-purchase-{uuid4().hex}"
    now = int(time.time())
    event = {
        "id": f"evt_{uuid4().hex}",
        "type": "checkout.session.completed",
        "created": now,
        "data": {
            "object": {
                "id": f"cs_{uuid4().hex}",
                "mode": "payment",
                "payment_status": "paid",
                "amount_total": 899,
                "currency": "pln",
                "client_reference_id": user_id,
                "metadata": {"user_id": user_id, "package_id": "match_20"},
            }
        },
    }
    assert await apply_stripe_package_event(db, event) is True
    assert await apply_stripe_package_event(db, event) is False
    event["id"] = f"evt_retry_{uuid4().hex}"
    assert await apply_stripe_package_event(db, event) is False
    snapshot = await entitlement_snapshot(db, user_id)
    assert snapshot["purchased_matches_remaining"] == 20
    assert snapshot["ai_access_active"] is True
    assert snapshot["ai_access_until"] is not None


@pytest.mark.asyncio
async def test_unpaid_or_subscription_checkout_events_never_grant_package():
    from app.database import db
    from app.services.billing import entitlement_snapshot

    user_id = f"stripe-unpaid-{uuid4().hex}"
    event = {
        "id": f"evt_{uuid4().hex}",
        "type": "checkout.session.completed",
        "created": int(time.time()),
        "data": {
            "object": {
                "id": f"cs_{uuid4().hex}",
                "mode": "payment",
                "payment_status": "unpaid",
                "amount_total": 499,
                "currency": "pln",
                "client_reference_id": user_id,
                "metadata": {"user_id": user_id, "package_id": "match_10"},
            }
        },
    }
    assert await apply_stripe_package_event(db, event) is False
    event["id"] = f"evt_subscription_{uuid4().hex}"
    event["type"] = "customer.subscription.created"
    assert await apply_stripe_package_event(db, event) is False
    assert (await entitlement_snapshot(db, user_id))["purchased_matches_remaining"] == 0


def test_stripe_signature_verification_rejects_bad_and_stale_signatures():
    now = int(time.time())
    payload = b'{"id":"evt_signature"}'
    digest = hmac.new(
        b"whsec_test", str(now).encode() + b"." + payload, hashlib.sha256
    ).hexdigest()
    assert verify_stripe_signature(payload, f"t={now},v1={digest}", "whsec_test")
    assert not verify_stripe_signature(payload, f"t={now},v1=bad", "whsec_test")
    stale = now - 301
    assert not verify_stripe_signature(payload, f"t={stale},v1={digest}", "whsec_test")


@pytest.mark.asyncio
async def test_webhook_route_requires_signature_and_deduplicates_paid_event(
    monkeypatch: pytest.MonkeyPatch,
):
    from app.config import settings
    from app.database import db
    from app.main import app

    monkeypatch.setattr(settings, "stripe_webhook_secret", "whsec_route_test")
    monkeypatch.setattr(app.state, "billing_db", db, raising=False)
    payload = json.dumps(
        {
            "id": f"evt_route_{uuid4().hex}",
            "type": "checkout.session.completed",
            "created": int(time.time()),
            "data": {
                "object": {
                    "id": f"cs_route_{uuid4().hex}",
                    "mode": "payment",
                    "payment_status": "paid",
                    "amount_total": 499,
                    "currency": "pln",
                    "client_reference_id": "route-purchase-user",
                    "metadata": {
                        "user_id": "route-purchase-user",
                        "package_id": "match_10",
                    },
                }
            },
        }
    ).encode()
    timestamp = int(time.time())
    signature = hmac.new(
        b"whsec_route_test",
        str(timestamp).encode() + b"." + payload,
        hashlib.sha256,
    ).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "Stripe-Signature": f"t={timestamp},v1={signature}",
    }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        invalid = await client.post(
            "/api/v1/billing/webhook",
            content=payload,
            headers={"Stripe-Signature": "bad"},
        )
        first = await client.post(
            "/api/v1/billing/webhook", content=payload, headers=headers
        )
        repeated = await client.post(
            "/api/v1/billing/webhook", content=payload, headers=headers
        )
    assert invalid.status_code == 400
    assert first.json() == {"received": True, "applied": True}
    assert repeated.json() == {"received": True, "applied": False}
