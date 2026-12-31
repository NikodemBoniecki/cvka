"""One-time match credits and separate expiring AI access entitlements."""

from datetime import UTC, datetime, timedelta

import pytest

from app.database import Database
from app.models import (
    BillingAccount,
    BillingPackagePurchase,
    BillingSubscription,
    MatchUsage,
)
from app.services.billing import (
    BillingAIAccessError,
    BillingLimitError,
    apply_free_promo,
    apply_stripe_event,
    entitlement_snapshot,
    require_ai_access,
    reserve_match,
    settle_match,
)
from app.services.package_entitlements import package_catalog


@pytest.mark.asyncio
async def test_trial_and_promo_credits_are_lifetime_and_matching_needs_no_ai_access(
    isolated_db: Database,
) -> None:
    snapshot = await entitlement_snapshot(isolated_db, "credits-trial")
    assert snapshot["trial_matches_remaining"] == 3
    assert snapshot["purchased_matches_remaining"] == 0
    assert snapshot["matches_remaining"] == 3
    assert snapshot["ai_access_active"] is False

    for index in range(3):
        await reserve_match(isolated_db, "credits-trial", f"trial-{index}")
        await settle_match(isolated_db, "credits-trial", f"trial-{index}", success=True)
    with pytest.raises(BillingLimitError):
        await reserve_match(isolated_db, "credits-trial", "trial-over")

    assert await apply_free_promo(isolated_db, "credits-trial", "221")
    promo_snapshot = await entitlement_snapshot(isolated_db, "credits-trial")
    assert promo_snapshot["trial_matches_remaining"] == 2
    await reserve_match(isolated_db, "credits-trial", "promo-1")
    await settle_match(isolated_db, "credits-trial", "promo-1", success=True)
    assert (await entitlement_snapshot(isolated_db, "credits-trial"))[
        "trial_matches_remaining"
    ] == 1
    assert (await entitlement_snapshot(isolated_db, "credits-trial"))["ai_access_active"] is False


@pytest.mark.asyncio
async def test_paid_package_adds_nonexpiring_credits_and_extends_access_idempotently(
    isolated_db: Database,
) -> None:
    now = datetime(2032, 1, 1, tzinfo=UTC)
    package = next(item for item in package_catalog() if item["package_id"] == "match_10")
    assert (package["match_count"], package["price_pln_grosz"]) == (10, 499)
    async with isolated_db._write_session() as session:
        session.add(
            BillingAccount(
                user_id="credits-purchase",
                model_features_expires_at=(now + timedelta(days=10)).isoformat(),
            )
        )
        session.add(
            BillingPackagePurchase(
                purchase_id="purchase-before-10",
                checkout_session_id="session-before-10",
                user_id="credits-purchase",
                package_id="match_10",
                match_count=3,
                matches_remaining=3,
                amount_total=499,
                currency="pln",
                paid_at=now.isoformat(),
                ai_access_until=(now + timedelta(days=10)).isoformat(),
            )
        )
        await session.commit()

    event = {
        "id": "evt-package-match-10",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "session-match-10",
                "mode": "payment",
                "payment_status": "paid",
                "client_reference_id": "credits-purchase",
                "amount_total": package["price_pln_grosz"],
                "currency": "pln",
                "metadata": {"user_id": "credits-purchase", "package_id": "match_10"},
            }
        },
    }
    assert await apply_stripe_event(isolated_db, event) is True
    assert await apply_stripe_event(isolated_db, event) is False
    snapshot = await entitlement_snapshot(isolated_db, "credits-purchase")
    assert snapshot["purchased_matches_remaining"] == 13
    assert snapshot["matches_remaining"] == 16
    assert snapshot["ai_access_active"] is True
    expected_expiry = now + timedelta(days=40)
    actual_expiry = datetime.fromisoformat(snapshot["ai_access_until"])
    assert abs((actual_expiry - expected_expiry).total_seconds()) < 2


@pytest.mark.asyncio
async def test_legacy_active_subscription_does_not_grant_package_entitlements(
    isolated_db: Database,
) -> None:
    now = datetime(2033, 5, 1, tzinfo=UTC)
    period_start = now - timedelta(days=12)
    period_end = now + timedelta(days=18)
    async with isolated_db._write_session() as session:
        session.add(
            BillingAccount(
                user_id="legacy-billing",
                model_features_expires_at=None,
            )
        )
        session.add(
            BillingSubscription(
                user_id="legacy-billing",
                plan_id="plus",
                status="active",
                current_period_start=period_start.isoformat(),
                current_period_end=period_end.isoformat(),
            )
        )
        for index in range(2):
            session.add(
                MatchUsage(
                    usage_id=f"legacy-used-{index}",
                    user_id="legacy-billing",
                    operation_id=f"legacy-op-{index}",
                    period_start=period_start.isoformat(),
                    status="completed",
                )
            )
        await session.commit()

    first = await entitlement_snapshot(isolated_db, "legacy-billing", now=now)
    assert first["ai_access_active"] is False
    assert first["ai_access_until"] is None
    assert first["purchased_matches_remaining"] == 0
    assert first["plan_id"] == "free"

    async with isolated_db._write_session() as session:
        subscription = await session.get(BillingSubscription, "legacy-billing")
        assert subscription is not None
        subscription.status = "canceled"
        await session.commit()
    later = await entitlement_snapshot(isolated_db, "legacy-billing", now=now)
    assert later["ai_access_active"] is False
    assert later["purchased_matches_remaining"] == 0


@pytest.mark.asyncio
async def test_non_match_model_access_requires_active_ai_entitlement(
    isolated_db: Database,
) -> None:
    with pytest.raises(BillingAIAccessError):
        await require_ai_access(isolated_db, "no-ai-access")

    await reserve_match(isolated_db, "no-ai-access", "allowed-match")
    assert (await entitlement_snapshot(isolated_db, "no-ai-access"))[
        "matches_remaining"
    ] == 2

    now = datetime(2034, 8, 1, tzinfo=UTC)
    async with isolated_db._write_session() as session:
        account = await session.get(BillingAccount, "no-ai-access")
        if account is None:
            account = BillingAccount(user_id="no-ai-access")
            session.add(account)
        account.model_features_expires_at = (now + timedelta(days=1)).isoformat()
        await session.commit()
    assert await require_ai_access(isolated_db, "no-ai-access", now=now) is None
