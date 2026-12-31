"""Product plans, account entitlements, hosted checkout, and admin bootstrap."""

import json

from fastapi import APIRouter, Body, HTTPException, Request

from app.config import settings
from app.routers.auth import sync_allowlisted_admin_entitlement
from app.services.billing import (
    apply_free_promo,
    claim_admin_bootstrap,
    entitlement_snapshot,
)
from app.services.package_entitlements import package_catalog
from app.services.stripe_payments import (
    BillingConfigurationError,
    apply_stripe_package_event,
    create_package_checkout_session,
    verify_stripe_signature,
)
from app.tenancy import current_tenant_id

router = APIRouter(prefix="/billing", tags=["Billing"])


def _account_id(request: Request) -> str:
    user = getattr(request.state, "user", None)
    return user.user_id if user is not None else (current_tenant_id() or "local")


@router.get("/catalog")
async def catalog() -> dict:
    """Return only the trusted one-time package catalog."""
    return {
        "currency": "PLN",
        "packages": package_catalog(),
    }


@router.get("/entitlements")
async def get_entitlements(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if user is not None:
        await sync_allowlisted_admin_entitlement(
            request.app.state.billing_db,
            user,
            getattr(user, "_oauth_provider", None),
        )
    return await entitlement_snapshot(
        request.app.state.billing_db, _account_id(request)
    )


@router.post("/promo")
async def redeem_promo(request: Request, code: str = Body(embed=True)) -> dict:
    try:
        redeemed = await apply_free_promo(
            request.app.state.billing_db, _account_id(request), code
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {
        "redeemed": redeemed,
        "entitlements": await entitlement_snapshot(
            request.app.state.billing_db, _account_id(request)
        ),
    }


@router.post("/checkout")
async def checkout(request: Request, package_id: str = Body(embed=True)) -> dict:
    try:
        client_secret = await create_package_checkout_session(
            request.app.state.billing_db, _account_id(request), package_id
        )
    except BillingConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"client_secret": client_secret}


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict:
    payload = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    if not verify_stripe_signature(payload, signature, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")
    try:
        event = json.loads(payload)
        applied = await apply_stripe_package_event(request.app.state.billing_db, event)
    except (ValueError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail="Invalid Stripe event") from error
    return {"received": True, "applied": applied}


@router.post("/admin/bootstrap")
async def bootstrap_admin(request: Request, code: str = Body(embed=True)) -> dict:
    user = getattr(request.state, "user", None)
    if user is None or getattr(user, "_oauth_provider", None) != "google":
        raise HTTPException(status_code=401, detail="Google sign-in required")
    try:
        await claim_admin_bootstrap(request.app.state.billing_db, user.user_id, code)
    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except PermissionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"is_admin": True}
