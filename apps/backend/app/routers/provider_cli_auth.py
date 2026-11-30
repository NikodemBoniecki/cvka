"""Sign-in endpoints for subscription-backed provider CLIs."""

from typing import Any, cast

from fastapi import APIRouter, HTTPException, Request

from app.provider_cli_auth import (
    ProviderCliAuthError,
    ProviderName,
    get_login_status,
    logout,
    start_login,
)
from app.routers.chatgpt import _require_trusted_origin

router = APIRouter(prefix="/config/provider-cli", tags=["Provider CLI sign-in"])
_PROVIDERS = {"copilot_cli", "cursor_cli"}


def _provider(value: str) -> ProviderName:
    if value not in _PROVIDERS:
        raise HTTPException(
            status_code=404, detail="Unknown subscription CLI provider."
        )
    return cast(ProviderName, value)


@router.get("/{provider}/status")
async def provider_cli_status(provider: str) -> dict[str, Any]:
    """Return connection state without exposing credentials or account details."""
    name = _provider(provider)
    return await get_login_status(name)


@router.post("/{provider}/login")
async def start_provider_cli_login(
    provider: str, request: Request, restart: bool = False
) -> dict[str, Any]:
    """Start a CLI login and return the browser URL and device code."""
    _require_trusted_origin(request)
    name = _provider(provider)
    try:
        return await start_login(name, restart=restart)
    except ProviderCliAuthError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Could not start provider sign-in. Please try again.",
        ) from None


@router.post("/{provider}/logout")
async def logout_provider_cli(provider: str, request: Request) -> dict[str, Any]:
    """Clear the saved provider CLI session."""
    _require_trusted_origin(request)
    name = _provider(provider)
    try:
        return await logout(name)
    except ProviderCliAuthError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except Exception:
        raise HTTPException(
            status_code=502,
            detail="Could not sign out from provider. Please try again.",
        ) from None
