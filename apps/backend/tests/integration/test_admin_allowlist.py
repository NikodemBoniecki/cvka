"""Allowlisted Google identities receive admin entitlements through real sessions."""

from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.models import BillingAccount, OAuthIdentity, User
from app.routers.auth import SESSION_COOKIE_NAME, _create_session
from app.services.billing import entitlement_snapshot, reserve_match


@pytest.mark.asyncio
async def test_login_grants_admin_entitlement_to_allowlisted_google_identity(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "admin_google_emails", "nikodemboniecki1@gmail.com")
    token, user = await _create_session(
        "google",
        {
            "subject": f"google-subject-{uuid4().hex}",
            "email": "NIKODEMBONIECKI1@GMAIL.COM",
            "display_name": "Nikodem",
            "picture_url": None,
        },
    )

    # The login path grants the persisted entitlement before returning the session.
    assert token
    async with isolated_db._session() as session:
        account = await session.get(BillingAccount, user.user_id)
    assert account is not None and account.is_admin
    for index in range(10):
        assert await reserve_match(
            isolated_db, user.user_id, f"admin-unlimited-match-{index}"
        )
    snapshot = await entitlement_snapshot(isolated_db, user.user_id)
    assert snapshot["limit"] is None
    assert snapshot["remaining"] is None
    assert snapshot["trial_matches_remaining"] is None
    assert snapshot["purchased_matches_remaining"] is None
    assert snapshot["matches_remaining"] is None


@pytest.mark.asyncio
async def test_existing_google_session_and_identity_are_promoted_on_entitlement_fetch(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app

    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "admin_google_emails", "")
    user_id = f"existing-account-{uuid4().hex}"
    subject = f"existing-google-subject-{uuid4().hex}"
    async with isolated_db._write_session() as session:
        session.add(
            User(
                user_id=user_id,
                email="previous@example.com",
                display_name="Existing account",
            )
        )
        session.add(
            OAuthIdentity(
                identity_id=f"identity-{uuid4().hex}",
                provider="google",
                subject=subject,
                user_id=user_id,
            )
        )
        await session.commit()

    token, resolved_user = await _create_session(
        "google",
        {
            "subject": subject,
            "email": "nikodemboniecki1@gmail.com",
            "display_name": "Nikodem Updated",
            "picture_url": None,
        },
    )
    assert resolved_user.user_id == user_id
    monkeypatch.setattr(settings, "admin_google_emails", "nikodemboniecki1@gmail.com")
    monkeypatch.setattr(app.state, "billing_db", isolated_db, raising=False)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        client.cookies.set(SESSION_COOKIE_NAME, token)
        response = await client.get("/api/v1/billing/entitlements")

    assert response.status_code == 200
    assert response.json()["plan_id"] == "admin"
    assert response.json()["limit"] is None
    assert response.json()["remaining"] is None
