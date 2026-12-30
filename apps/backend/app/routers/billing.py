"""Product plans, account entitlements, hosted checkout, and admin bootstrap."""

import json

from fastapi import APIRouter, Body, HTTPException, Request

from app.config import settings
from app.services.billing import (
    apply_free_promo,
    apply_stripe_event,
    claim_admin_bootstrap,
    create_checkout_session,
    entitlement_snapshot,
    plan_catalog,
    verify_stripe_signature,
)
from app.tenancy import current_tenant_id

router = APIRouter(prefix="/billing", tags=["Billing"])

ONE_TIME_PACKS = [
    {"count": 3, "price_pln": 0},
    {"count": 10, "price_pln": 499},
    {"count": 20, "price_pln": 899},
    {"count": 50, "price_pln": 1999},
]


def _account_id(request: Request) -> str:
    user = getattr(request.state, "user", None)
    return user.user_id if user is not None else (current_tenant_id() or "local")


@router.get("/catalog")
async def catalog() -> dict:
    """Return existing one-time package anchors and configurable monthly plans."""
    return {
        "currency": "PLN",
        "one_time_packs": ONE_TIME_PACKS,
        "plans": plan_catalog(),
    }


@router.get("/entitlements")
async def get_entitlements(request: Request) -> dict:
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
async def checkout(request: Request, plan_id: str = Body(embed=True)) -> dict:
    try:
        url = await create_checkout_session(
            request.app.state.billing_db, _account_id(request), plan_id
        )
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return {"checkout_url": url}


@router.post("/webhook")
async def stripe_webhook(request: Request) -> dict:
    payload = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    if not verify_stripe_signature(payload, signature, settings.stripe_webhook_secret):
        raise HTTPException(status_code=400, detail="Invalid Stripe signature")
    try:
        event = json.loads(payload)
        applied = await apply_stripe_event(request.app.state.billing_db, event)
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
