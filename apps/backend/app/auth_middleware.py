"""Cookie authentication and tenant scope for protected API requests."""

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import settings
from app.routers.auth import SESSION_COOKIE_NAME, resolve_session
from app.tenancy import (
    reset_session_cookie,
    reset_tenant_id,
    set_session_cookie,
    set_tenant_id,
)

PUBLIC_PATHS = {
    "/api/v1/health",
    "/api/v1/auth/providers",
    "/api/v1/billing/webhook",
}


class AuthenticationMiddleware:
    """Authenticate the frontend session before any private API handler runs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if not path.startswith("/api/v1/") or path in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)
        if not settings.auth_enabled:
            token = set_tenant_id(None)
            cookie_token = set_session_cookie(None)
            try:
                await self.app(scope, receive, send)
            finally:
                reset_session_cookie(cookie_token)
                reset_tenant_id(token)
            return

        provider_start_or_callback = path.startswith("/api/v1/auth/") and path.endswith(
            ("/start", "/callback")
        )
        if provider_start_or_callback:
            await self.app(scope, receive, send)
            return

        session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        user = await resolve_session(session_cookie)
        if user is None:
            response = JSONResponse(
                {"detail": "Authentication required"},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return

        if scope.get("method", "GET").upper() not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin not in settings.effective_cors_origins:
                response = JSONResponse(
                    {"detail": "Request origin is not allowed"}, status_code=403
                )
                await response(scope, receive, send)
                return

        scope.setdefault("state", {})["user"] = user
        token = set_tenant_id(user.user_id)
        cookie_token = set_session_cookie(session_cookie)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_session_cookie(cookie_token)
            reset_tenant_id(token)
