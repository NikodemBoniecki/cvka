"""Sign in with ChatGPT endpoints: start sign-in, callback, status, sign-out, models.

The browser goes ``Settings -> auth.openai.com -> 127.0.0.1:<port>/auth/callback
-> Settings``, where ``<port>`` is the one it opened the app on (the frontend,
which proxies ``/auth/callback`` to this backend) or the backend's own. The
callback path is fixed by OpenAI's loopback-redirect rule (only the port may
change), so it is served at the app root rather than under ``/api/v1``.
"""

import ipaddress
import logging
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app import chatgpt_auth, chatgpt_inference
from app.config import settings

logger = logging.getLogger(__name__)


def _require_single_user_mode() -> None:
    """Keep the shared ChatGPT token store unavailable to public accounts."""
    if settings.auth_enabled:
        raise HTTPException(
            status_code=404, detail="ChatGPT account login is unavailable."
        )


router = APIRouter(
    prefix="/config/chatgpt",
    tags=["ChatGPT plan"],
    dependencies=[Depends(_require_single_user_mode)],
)
callback_router = APIRouter(tags=["ChatGPT plan"])


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return (mapped or address).is_loopback


def _require_loopback(request: Request) -> None:
    """Only accept OAuth callbacks received through a local loopback hop."""
    if not _is_loopback(request.client.host if request.client else None):
        raise HTTPException(
            status_code=403,
            detail="Sign in with ChatGPT only works from the machine running CVKA.",
        )


def _origin_is_loopback(origin: str) -> bool:
    """Whether a browser origin uses a local loopback hostname."""
    parts = urlsplit(origin)
    return bool(
        parts.scheme == "http"
        and parts.hostname
        and (parts.hostname == "localhost" or _is_loopback(parts.hostname))
    )


def _caller_origin(request: Request) -> str | None:
    """The origin the browser declares: ``Origin``, else the ``Referer``'s origin."""
    origin = request.headers.get("origin")
    if origin is None:
        referer = request.headers.get("referer")
        if not referer:
            return None
        parts = urlsplit(referer)
        origin = f"{parts.scheme}://{parts.netloc}" if parts.netloc else "null"
    return origin.strip().rstrip("/").lower()


def _is_trusted_origin(request: Request, origin: str) -> bool:
    """Same-origin, a configured frontend/CORS origin, or a loopback page."""
    parts = urlsplit(origin)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False  # includes the opaque "null" origin
    if origin in {o.rstrip("/").lower() for o in settings.effective_cors_origins}:
        return True
    if parts.hostname == "localhost" or _is_loopback(parts.hostname):
        return True
    # Same-origin: the Next.js proxy rewrites Host, so also accept the browser's
    # own Host that it forwards.
    hosts = (request.headers.get("host"), request.headers.get("x-forwarded-host"))
    return parts.netloc in {h.strip().lower() for h in hosts if h}


def _require_trusted_origin(request: Request) -> None:
    """Refuse cross-site form posts to the state-changing routes.

    Browsers always send ``Origin`` (or at least ``Referer``) on a cross-site
    POST, and CORS does not stop a simple form post from being delivered.
    Requests with neither header are not from a browser page, so they pass.
    """
    origin = _caller_origin(request)
    if origin is not None and not _is_trusted_origin(request, origin):
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")


def _callback_port(request: Request) -> int:
    """The port the browser reaches this app on, for the loopback redirect.

    A local page returns the browser to its own frontend port. For a remote
    trusted origin, use the local port users forward with SSH to the published
    frontend. Otherwise use the backend's accepted port, as in bare uvicorn.
    """
    origin = _caller_origin(request)
    if origin and _origin_is_loopback(origin):
        parts = urlsplit(origin)
        try:
            return parts.port or 80
        except ValueError:
            pass
    if (
        origin
        and settings.chatgpt_remote_login_enabled
        and _is_trusted_origin(request, origin)
    ):
        # The browser receives the OAuth callback on its local forwarded port;
        # SSH carries that loopback request to the app's published frontend.
        return settings.chatgpt_callback_port
    server = request.scope.get("server")
    return int(server[1]) if server and server[1] else settings.port


def _require_login_origin(request: Request) -> None:
    """Allow remote OAuth starts only for the configured, trusted app origin."""
    if settings.auth_enabled:
        raise HTTPException(
            status_code=404,
            detail="ChatGPT account login is unavailable in shared-account mode.",
        )
    origin = _caller_origin(request)
    if origin is None and _is_loopback(request.client.host if request.client else None):
        _require_loopback(request)
        return
    if origin and _origin_is_loopback(origin):
        _require_trusted_origin(request)
        return
    if (
        settings.chatgpt_remote_login_enabled
        and origin is not None
        and _is_trusted_origin(request, origin)
    ):
        return
    raise HTTPException(
        status_code=403,
        detail=(
            "Remote ChatGPT sign-in is disabled or the browser origin is not "
            "trusted. Use local CVKA or enable the protected SSH-tunnel flow."
        ),
    )


@router.post("/login")
async def start_chatgpt_login(request: Request) -> dict[str, str]:
    """Return the OpenAI authorization URL for the browser to open."""
    _require_login_origin(request)
    try:
        url = chatgpt_auth.start_login(_callback_port(request))
    except Exception:
        logger.exception("Could not start Sign in with ChatGPT")
        raise HTTPException(
            status_code=500, detail="Could not start ChatGPT sign-in. Please try again."
        )
    return {"authorization_url": url}


@callback_router.get(chatgpt_auth.CALLBACK_PATH, include_in_schema=False)
async def chatgpt_callback(request: Request) -> RedirectResponse:
    """OpenAI's redirect target. Finishes sign-in, then returns to Settings."""
    if settings.auth_enabled:
        raise HTTPException(
            status_code=404, detail="ChatGPT account login is unavailable."
        )
    _require_loopback(request)
    try:
        outcome = await chatgpt_auth.complete_login(dict(request.query_params))
    except chatgpt_auth.ChatGPTLoginError as error:
        logger.warning("Sign in with ChatGPT did not complete: %s", error)
        outcome = error.outcome
    except Exception:
        logger.exception("Sign in with ChatGPT failed")
        outcome = "error"
    target = settings.frontend_base_url.rstrip("/")
    return RedirectResponse(
        f"{target}/settings?{urlencode({'chatgpt': outcome})}",
        status_code=303,
        # The callback URL carried an authorization code.
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/status")
async def chatgpt_status() -> dict[str, Any]:
    """Whether a ChatGPT plan is connected. Never returns a token."""
    return chatgpt_auth.status()


@router.post("/logout")
async def chatgpt_logout(request: Request) -> dict[str, bool]:
    """Revoke the session at OpenAI and forget the tokens locally."""
    _require_trusted_origin(request)
    try:
        revoked = await chatgpt_auth.disconnect()
    except Exception:
        logger.exception("Sign out from ChatGPT failed")
        raise HTTPException(
            status_code=500, detail="Could not disconnect ChatGPT. Please try again."
        )
    return {"revoked": revoked}


@router.post("/switch-account")
async def chatgpt_switch_account(request: Request) -> dict[str, bool]:
    """Forget the account-bound registration before signing into another one."""
    _require_trusted_origin(request)
    try:
        revoked = await chatgpt_auth.reset_account()
    except Exception:
        logger.exception("Switching ChatGPT account failed")
        raise HTTPException(
            status_code=500,
            detail="Could not switch ChatGPT account. Please try again.",
        )
    return {"revoked": revoked}


@router.get("/models")
async def chatgpt_models() -> dict[str, list[dict[str, str]]]:
    """The signed-in account's models for the picker."""
    try:
        models = await chatgpt_inference.list_models()
    except chatgpt_auth.ChatGPTNotConnectedError:
        raise HTTPException(status_code=409, detail="Sign in with ChatGPT first.")
    except Exception:
        logger.exception("Listing ChatGPT plan models failed")
        raise HTTPException(
            status_code=502, detail="Could not load your ChatGPT models."
        )
    return {"models": models}
