"""Google and LinkedIn OpenID Connect login with revocable browser sessions."""

import base64
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode, urlparse
from uuid import uuid4

import httpx
import jwt
from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import RedirectResponse
from jwt import PyJWK
from sqlalchemy import delete, select

from app.config import settings
from app.database import Database, db
from app.models import BillingAccount, LoginSession, OAuthAttempt, OAuthIdentity, User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])

Provider = Literal["google", "linkedin"]
SESSION_DAYS = 30
ATTEMPT_MINUTES = 10
COOKIE_MAX_AGE = SESSION_DAYS * 24 * 60 * 60
SESSION_COOKIE_NAME = "cvka_session"
OAUTH_STATE_COOKIE_NAME = "cvka_oauth_state"
PROVIDER_CONFIG: dict[str, dict[str, str]] = {
    "google": {
        "client_id": "google_oauth_client_id",
        "client_secret": "google_oauth_client_secret",
        "authorization_endpoint": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_endpoint": "https://oauth2.googleapis.com/token",
        "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
        "issuer": "https://accounts.google.com",
        "userinfo_endpoint": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid email profile",
    },
    "linkedin": {
        "client_id": "linkedin_oauth_client_id",
        "client_secret": "linkedin_oauth_client_secret",
        "authorization_endpoint": "https://www.linkedin.com/oauth/v2/authorization",
        "token_endpoint": "https://www.linkedin.com/oauth/v2/accessToken",
        "jwks_uri": "https://www.linkedin.com/oauth/openid/jwks",
        "issuer": "https://www.linkedin.com",
        "userinfo_endpoint": "https://api.linkedin.com/v2/userinfo",
        "scope": "openid profile email",
    },
}


def _profile_picture_url(value: object) -> str | None:
    """Accept only HTTPS profile image URLs returned by the trusted OIDC provider."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    parsed = urlparse(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        return None
    return value


def _config(provider: Provider) -> dict[str, str]:
    """Return fixed provider metadata combined with server-side credentials."""
    metadata = dict(PROVIDER_CONFIG[provider])
    metadata["client_id"] = str(getattr(settings, metadata["client_id"]))
    metadata["client_secret"] = str(getattr(settings, metadata["client_secret"]))
    return metadata


def _digest(value: str) -> str:
    """Hash a one-time state or opaque session token before persistence."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def is_allowlisted_google_identity(provider: str | None, email: str | None) -> bool:
    """Match a verified, server-stored Google email against the admin allowlist."""
    if provider != "google" or not isinstance(email, str) or not email.strip():
        return False
    allowed_emails = {
        candidate.strip().casefold()
        for candidate in settings.admin_google_emails.split(",")
        if candidate.strip()
    }
    return email.strip().casefold() in allowed_emails


async def sync_allowlisted_admin_entitlement(
    database: Database, user: User, provider: str | None
) -> bool:
    """Grant admin entitlement only to an allowlisted Google-backed account."""
    if not is_allowlisted_google_identity(provider, user.email):
        return False
    async with database._write_session() as session:
        account = await session.get(BillingAccount, user.user_id)
        if account is None:
            account = BillingAccount(user_id=user.user_id, is_admin=True)
            session.add(account)
        elif not account.is_admin:
            account.is_admin = True
        await session.commit()
    return True


def _pkce_challenge(verifier: str) -> str:
    """Create the S256 challenge for the PKCE authorization request."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _callback_uri(provider: Provider) -> str:
    """Build the exact registered redirect URI from the canonical app origin."""
    base = settings.frontend_base_url.strip().rstrip("/")
    return f"{base}/api/v1/auth/{provider}/callback"


@router.get("/providers")
async def available_providers() -> dict[str, bool]:
    """Expose login readiness and auth mode without returning client secrets."""
    return {
        "auth_required": settings.auth_enabled,
        **{
            provider: bool(
                settings.auth_enabled
                and _config(provider)["client_id"]
                and _config(provider)["client_secret"]
            )
            for provider in PROVIDER_CONFIG
        },
    }


@router.get("/{provider}/start")
async def begin_login(provider: Provider) -> RedirectResponse:
    """Create a short-lived PKCE transaction and redirect to the chosen provider."""
    if provider not in PROVIDER_CONFIG:
        raise HTTPException(status_code=404, detail="Login provider not found")
    config = _config(provider)
    if (
        not settings.auth_enabled
        or not config["client_id"]
        or not config["client_secret"]
    ):
        raise HTTPException(status_code=503, detail="Login provider is not configured")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    attempt = OAuthAttempt(
        state_hash=_digest(state),
        provider=provider,
        nonce=nonce,
        verifier=verifier,
        expires_at=(
            datetime.now(timezone.utc) + timedelta(minutes=ATTEMPT_MINUTES)
        ).isoformat(),
    )
    async with db._write_session() as session:
        await session.execute(
            delete(OAuthAttempt).where(
                OAuthAttempt.expires_at < datetime.now(timezone.utc).isoformat()
            )
        )
        session.add(attempt)
        await session.commit()

    query = urlencode(
        {
            "client_id": config["client_id"],
            "redirect_uri": _callback_uri(provider),
            "response_type": "code",
            "scope": config["scope"],
            "state": state,
            "nonce": nonce,
            "code_challenge": _pkce_challenge(verifier),
            "code_challenge_method": "S256",
        }
    )
    response = RedirectResponse(
        f"{config['authorization_endpoint']}?{query}", status_code=302
    )
    response.set_cookie(
        OAUTH_STATE_COOKIE_NAME,
        state,
        max_age=ATTEMPT_MINUTES * 60,
        httponly=True,
        secure=settings.frontend_base_url.lower().startswith("https://"),
        samesite="lax",
        path=f"/api/v1/auth/{provider}/callback",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


async def _consume_attempt(state: str, provider: Provider) -> OAuthAttempt:
    """Atomically consume an unexpired state so callback replay is rejected."""
    async with db._write_session() as session:
        attempt = await session.get(OAuthAttempt, _digest(state))
        now = datetime.now(timezone.utc).isoformat()
        if attempt is None or attempt.provider != provider or attempt.expires_at < now:
            if attempt is not None:
                await session.delete(attempt)
                await session.commit()
            raise HTTPException(
                status_code=400, detail="Login attempt expired. Please try again."
            )
        await session.delete(attempt)
        await session.commit()
        return attempt


async def _exchange_code(
    provider: Provider, code: str, attempt: OAuthAttempt
) -> dict[str, str | None]:
    """Exchange a code and validate the provider's signed ID token and userinfo."""
    config = _config(provider)
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            token_response = await client.post(
                config["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": _callback_uri(provider),
                    "client_id": config["client_id"],
                    "client_secret": config["client_secret"],
                    "code_verifier": attempt.verifier,
                },
                headers={"Accept": "application/json"},
            )
            token_response.raise_for_status()
            token_data = token_response.json()
            id_token = token_data.get("id_token")
            if not isinstance(id_token, str):
                raise ValueError("Provider response omitted the ID token")
            header = jwt.get_unverified_header(id_token)
            if header.get("alg") != "RS256":
                raise ValueError("Provider used an unsupported signing algorithm")
            jwks_response = await client.get(config["jwks_uri"])
            jwks_response.raise_for_status()
            key_data = next(
                key
                for key in jwks_response.json().get("keys", [])
                if key.get("kid") == header.get("kid")
            )
            signing_key = PyJWK.from_dict(key_data, algorithm="RS256").key
            accepted_issuers = [config["issuer"]]
            if provider == "google":
                accepted_issuers.append("accounts.google.com")
            claims = jwt.decode(
                id_token,
                signing_key,
                algorithms=["RS256"],
                audience=config["client_id"],
                issuer=accepted_issuers,
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            )
            if claims.get("nonce") != attempt.nonce:
                raise ValueError("OIDC nonce did not match")
            access_token = token_data.get("access_token")
            if not isinstance(access_token, str):
                raise ValueError("Provider response omitted the access token")
            user_response = await client.get(
                config["userinfo_endpoint"],
                headers={"Authorization": f"Bearer {access_token}"},
            )
            user_response.raise_for_status()
            profile = user_response.json()
            if profile.get("sub") != claims["sub"]:
                raise ValueError("ID token and userinfo subjects did not match")
            email = profile.get("email") or claims.get("email")
            email_verified = profile.get("email_verified", claims.get("email_verified"))
            return {
                "subject": str(claims["sub"]),
                "email": (
                    email.strip().lower()
                    if isinstance(email, str)
                    and email.strip()
                    and email_verified in (True, "true")
                    else None
                ),
                "display_name": str(profile.get("name") or "").strip()[:200],
                "picture_url": _profile_picture_url(profile.get("picture")),
            }
    except HTTPException:
        raise
    except Exception as error:
        logger.warning("OIDC login failed for %s: %s", provider, error)
        raise HTTPException(
            status_code=401, detail="Sign-in could not be completed."
        ) from error


async def _create_session(
    provider: Provider, identity_data: dict[str, str | None]
) -> tuple[str, User]:
    """Resolve the immutable provider subject and create a fresh opaque session."""
    session_token = secrets.token_urlsafe(48)
    expires_at = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
    async with db._write_session() as session:
        await session.execute(
            delete(LoginSession).where(
                LoginSession.expires_at < datetime.now(timezone.utc).isoformat()
            )
        )
        identity = await session.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == provider,
                OAuthIdentity.subject == identity_data["subject"],
            )
        )
        user = await session.get(User, identity.user_id) if identity else None
        if user is None:
            user = User(
                user_id=str(uuid4()),
                email=identity_data["email"],
                display_name=identity_data["display_name"],
                profile_picture_url=identity_data.get("picture_url"),
            )
            session.add(user)
            session.add(
                OAuthIdentity(
                    identity_id=str(uuid4()),
                    provider=provider,
                    subject=identity_data["subject"],
                    user_id=user.user_id,
                )
            )
        else:
            user.email = identity_data["email"]
            user.display_name = identity_data["display_name"] or user.display_name
            user.profile_picture_url = (
                identity_data.get("picture_url") or user.profile_picture_url
            )
        session.add(
            LoginSession(
                token_hash=_digest(session_token),
                user_id=user.user_id,
                provider=provider,
                expires_at=expires_at,
            )
        )
        await session.commit()
    await sync_allowlisted_admin_entitlement(db, user, provider)
    return session_token, user


@router.get("/{provider}/callback")
async def finish_login(
    provider: Provider,
    request: Request,
) -> RedirectResponse:
    """Complete OIDC login and set an HttpOnly, SameSite=Lax session cookie."""
    if provider not in PROVIDER_CONFIG:
        raise HTTPException(status_code=404, detail="Login provider not found")
    if request.query_params.get("error"):
        response = RedirectResponse(
            f"{settings.frontend_base_url.rstrip('/')}/?auth_error=cancelled"
        )
        response.delete_cookie(
            OAUTH_STATE_COOKIE_NAME,
            path=f"/api/v1/auth/{provider}/callback",
            secure=settings.frontend_base_url.lower().startswith("https://"),
            httponly=True,
            samesite="lax",
        )
        response.headers["Cache-Control"] = "no-store"
        return response
    state = request.query_params.get("state", "")
    code = request.query_params.get("code", "")
    try:
        if not state or request.cookies.get(OAUTH_STATE_COOKIE_NAME) != state:
            raise HTTPException(status_code=400, detail="Login state did not match")
        attempt = await _consume_attempt(state, provider)
        if not code:
            raise HTTPException(status_code=400, detail="Authorization code is missing")
        identity_data = await _exchange_code(provider, code, attempt)
        session_token, _user = await _create_session(provider, identity_data)
    except HTTPException:
        logger.info("OAuth callback rejected for %s", provider)
        response = RedirectResponse(
            f"{settings.frontend_base_url.rstrip('/')}/?auth_error=failed"
        )
        response.delete_cookie(
            OAUTH_STATE_COOKIE_NAME,
            path=f"/api/v1/auth/{provider}/callback",
            secure=settings.frontend_base_url.lower().startswith("https://"),
            httponly=True,
            samesite="lax",
        )
        response.headers["Cache-Control"] = "no-store"
        return response
    response = RedirectResponse(
        f"{settings.frontend_base_url.rstrip('/')}/dashboard", status_code=303
    )
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session_token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        secure=settings.frontend_base_url.lower().startswith("https://"),
        samesite="lax",
        path="/",
    )
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "Referrer-Policy": "no-referrer",
        }
    )
    response.delete_cookie(
        OAUTH_STATE_COOKIE_NAME,
        path=f"/api/v1/auth/{provider}/callback",
        secure=settings.frontend_base_url.lower().startswith("https://"),
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/me")
async def current_user(request: Request) -> dict[str, str]:
    """Return the signed-in account's basic profile."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return {
        "user_id": user.user_id,
        "email": user.email or "",
        "display_name": user.display_name,
        "profile_picture_url": user.profile_picture_url or "",
        "profile_photo_data_url": user.profile_photo_data_url or "",
    }


@router.put("/me/photo")
async def update_profile_photo(
    request: Request,
    photo_data_url: str = Body(..., embed=True, max_length=500_000),
) -> dict[str, str]:
    """Store a small, normalized WebP profile photo for the signed-in user."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    prefix = "data:image/webp;base64,"
    if not photo_data_url.startswith(prefix):
        raise HTTPException(status_code=422, detail="Profile photo must be WebP")
    try:
        image_bytes = base64.b64decode(photo_data_url[len(prefix) :], validate=True)
    except (ValueError, base64.binascii.Error) as error:
        raise HTTPException(status_code=422, detail="Invalid profile photo") from error
    if not image_bytes.startswith(b"RIFF") or image_bytes[8:12] != b"WEBP":
        raise HTTPException(status_code=422, detail="Invalid profile photo")
    async with db._write_session() as session:
        stored_user = await session.get(User, user.user_id)
        if stored_user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        stored_user.profile_photo_data_url = photo_data_url
        await session.commit()
    return {"profile_photo_data_url": photo_data_url}


@router.delete("/me/photo")
async def delete_profile_photo(request: Request) -> dict[str, str]:
    """Remove a custom profile photo and fall back to the provider avatar."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    async with db._write_session() as session:
        stored_user = await session.get(User, user.user_id)
        if stored_user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        stored_user.profile_photo_data_url = None
        await session.commit()
        return {"profile_picture_url": stored_user.profile_picture_url or ""}


@router.post("/logout")
async def logout(request: Request) -> RedirectResponse:
    """Revoke the current session and expire its cookie."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        async with db._write_session() as session:
            await session.execute(
                delete(LoginSession).where(LoginSession.token_hash == _digest(token))
            )
            await session.commit()
    response = RedirectResponse(
        f"{settings.frontend_base_url.rstrip('/')}/", status_code=303
    )
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return response


async def resolve_session(token: str | None) -> User | None:
    """Find a nonexpired session without exposing its bearer value to the database."""
    if not token:
        return None
    async with db._session() as session:
        result = await session.execute(
            select(User, LoginSession.provider)
            .join(LoginSession, LoginSession.user_id == User.user_id)
            .where(
                LoginSession.token_hash == _digest(token),
                LoginSession.expires_at > datetime.now(timezone.utc).isoformat(),
            )
        )
        row = result.first()
        if row is None:
            return None
        user, provider = row
        user._oauth_provider = provider
        return user


async def create_internal_render_session(user_id: str) -> str:
    """Issue a short-lived internal session for background PDF rendering."""
    session_token = secrets.token_urlsafe(48)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    async with db._write_session() as session:
        await session.execute(
            delete(LoginSession).where(
                LoginSession.expires_at < datetime.now(timezone.utc).isoformat()
            )
        )
        session.add(
            LoginSession(
                token_hash=_digest(session_token),
                user_id=user_id,
                provider="internal",
                expires_at=expires_at,
            )
        )
        await session.commit()
    return session_token
