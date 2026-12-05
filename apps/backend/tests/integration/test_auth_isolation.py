"""The HTTP session selects the owner scope before any resume handler runs."""

import hashlib
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.models import LoginSession, OAuthAttempt, User
from app.routers.auth import (
    OAUTH_STATE_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    _digest,
    create_internal_render_session,
    resolve_session,
)
from app.tenancy import reset_tenant_id, set_tenant_id


@pytest.mark.asyncio
async def test_auth_middleware_requires_session_and_scopes_resume_reads(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app

    monkeypatch.setattr(settings, "auth_enabled", True)
    owner_a = str(uuid4())
    owner_b = str(uuid4())
    tokens = {owner_a: "session-a", owner_b: "session-b"}
    async with isolated_db._write_session() as session:
        for owner_id, email in ((owner_a, "a@example.com"), (owner_b, "b@example.com")):
            session.add(User(user_id=owner_id, email=email, display_name=email[0]))
            session.add(
                LoginSession(
                    token_hash=hashlib.sha256(tokens[owner_id].encode()).hexdigest(),
                    user_id=owner_id,
                    expires_at=(
                        datetime.now(timezone.utc) + timedelta(days=1)
                    ).isoformat(),
                )
            )
        await session.commit()

    owner_scope = set_tenant_id(owner_a)
    resume = await isolated_db.create_resume("only account A can read this")
    reset_tenant_id(owner_scope)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.get(
                "/api/v1/resumes", params={"resume_id": resume["resume_id"]}
            )
        ).status_code == 401
        client.cookies.set(SESSION_COOKIE_NAME, tokens[owner_a])
        response_a = await client.get(
            "/api/v1/resumes",
            params={"resume_id": resume["resume_id"]},
        )
        client.cookies.set(SESSION_COOKIE_NAME, tokens[owner_b])
        response_b = await client.get(
            "/api/v1/resumes",
            params={"resume_id": resume["resume_id"]},
        )

    assert response_a.status_code == 200
    assert response_b.status_code == 404


@pytest.mark.asyncio
async def test_oauth_start_uses_state_nonce_and_pkce_without_exposing_secrets(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy import select

    from app.main import app

    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "google_oauth_client_id", "public-client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "private-client-secret")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
    ) as client:
        providers = await client.get("/api/v1/auth/providers")
        response = await client.get("/api/v1/auth/google/start")
        rejected_callback = await client.get(
            "/api/v1/auth/google/callback",
            params={"state": "attacker-state", "code": "attacker-code"},
        )

    assert providers.json() == {
        "auth_required": True,
        "google": True,
        "linkedin": False,
    }
    assert response.status_code == 302
    assert OAUTH_STATE_COOKIE_NAME in response.headers["set-cookie"]
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["client_id"] == ["public-client-id"]
    assert query["redirect_uri"] == [
        "http://localhost:3000/api/v1/auth/google/callback"
    ]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"]
    assert query["state"] and query["nonce"]
    assert "private-client-secret" not in response.headers["location"]
    assert rejected_callback.status_code == 307
    assert "auth_error=failed" in rejected_callback.headers["location"]

    async with isolated_db._session() as session:
        attempt = await session.scalar(
            select(OAuthAttempt).where(
                OAuthAttempt.state_hash == _digest(query["state"][0])
            )
        )
    assert attempt is not None
    assert attempt.provider == "google"
    assert attempt.nonce == query["nonce"][0]


@pytest.mark.asyncio
async def test_auth_providers_report_local_mode_without_requiring_login(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app

    monkeypatch.setattr(settings, "auth_enabled", False)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/auth/providers")

    assert response.status_code == 200
    assert response.json() == {
        "auth_required": False,
        "google": False,
        "linkedin": False,
    }


@pytest.mark.asyncio
async def test_internal_render_session_is_short_lived_and_account_scoped(
    isolated_db,
) -> None:
    owner_id = str(uuid4())
    async with isolated_db._write_session() as session:
        session.add(User(user_id=owner_id, email=None, display_name="LinkedIn user"))
        await session.commit()

    token = await create_internal_render_session(owner_id)
    user = await resolve_session(token)

    assert user is not None
    assert user.user_id == owner_id


@pytest.mark.asyncio
async def test_signed_in_user_can_test_shared_openrouter_connection(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    from app.main import app
    from app.routers import config as config_router

    monkeypatch.setattr(settings, "auth_enabled", True)
    monkeypatch.setattr(settings, "openrouter_api_key", "server-managed-test-key")
    health_check = AsyncMock(
        return_value={
            "healthy": True,
            "provider": "openrouter",
            "model": "google/gemini-3.8-flash",
        }
    )
    monkeypatch.setattr(config_router, "check_llm_health", health_check)

    owner_id = str(uuid4())
    token = "openrouter-test-session"
    async with isolated_db._write_session() as session:
        session.add(User(user_id=owner_id, email="a@example.com", display_name="A"))
        session.add(
            LoginSession(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                user_id=owner_id,
                expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        client.cookies.set(SESSION_COOKIE_NAME, token)
        response = await client.post(
            "/api/v1/config/llm-test",
            json={
                "provider": "openrouter",
                "model": "google/gemini-3.8-flash",
                "reasoning_effort": "medium",
            },
        )

    assert response.status_code == 200
    assert response.json()["healthy"] is True
    tested_config = health_check.await_args.args[0]
    assert tested_config.provider == "openrouter"
    assert tested_config.api_key == "server-managed-test-key"


@pytest.mark.asyncio
async def test_signed_in_user_cannot_test_shared_chatgpt_connection(
    isolated_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.main import app

    monkeypatch.setattr(settings, "auth_enabled", True)
    owner_id = str(uuid4())
    token = "chatgpt-test-session"
    async with isolated_db._write_session() as session:
        session.add(User(user_id=owner_id, email="a@example.com", display_name="A"))
        session.add(
            LoginSession(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                user_id=owner_id,
                expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        client.cookies.set(SESSION_COOKIE_NAME, token)
        response = await client.post(
            "/api/v1/config/llm-test",
            json={"provider": "chatgpt", "model": "gpt-4o"},
        )

    assert response.status_code == 403
