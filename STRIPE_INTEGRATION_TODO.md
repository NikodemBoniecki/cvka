# Stripe Embedded Checkout setup

This file is the single source of truth for the remaining Stripe setup.

## Values to Replace

The Checkout Session uses the trusted package catalog and an existing `return_url`. These Stripe account values are still empty until configured for the chosen test or live mode.

**Files containing placeholders or deployment settings:**

- [apps/backend/.env.example](apps/backend/.env.example)
- [apps/frontend/.env.sample](apps/frontend/.env.sample)
- [docker-compose.yml](docker-compose.yml)
- [docker-compose.production.yml](docker-compose.production.yml)

| Field | Current Value | What to Set |
|-------|--------------|-------------|
| `STRIPE_SECRET_KEY` | empty | Stripe test secret key for initial testing; use the live secret key only for a live deployment. Server only. |
| `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` | empty | The matching Stripe test or live publishable key. This public key is embedded into the frontend image at build time. |
| `STRIPE_WEBHOOK_SECRET` | empty | The signing secret for the configured webhook endpoint. |
| `STRIPE_PRICE_MATCH_10` | empty | Active one-time PLN Price ID whose amount matches the backend catalog. |
| `STRIPE_PRICE_MATCH_20` | empty | Active one-time PLN Price ID whose amount matches the backend catalog. |
| `STRIPE_PRICE_MATCH_50` | empty | Active one-time PLN Price ID whose amount matches the backend catalog. |

The session `mode` is already `payment`, and `line_items` already come from the selected trusted package's Price ID. The session return destination is already built from `FRONTEND_BASE_URL` as `/settings?billing=return`; set that host configuration to the actual application URL. No sample Price ID or return URL remains in the Checkout Session call.

## Configured Parameters

**Files containing these parameters:**

- [apps/backend/app/services/stripe_payments.py](apps/backend/app/services/stripe_payments.py)
- [apps/backend/app/services/billing.py](apps/backend/app/services/billing.py)
- [apps/frontend/components/settings/billing-panel.tsx](apps/frontend/components/settings/billing-panel.tsx)

| Parameter | Value |
|-----------|-------|
| `ui_mode` | `form` |
| `billing_address_collection` | `auto` |
| `phone_number_collection.enabled` | `false` |
| `automatic_tax.enabled` | `false` |
| `submit_type` | `auto` |
| `integration_identifier` | `custom_embedded_web_0001` |
| `payment_method_collection` | omitted because `mode` is one-time `payment` |
| `Stripe-Version` | `2026-07-29.dahlia` |
| client appearance | Stripe theme, automatic labels, spaced inputs, and the specified appearance variables |

Card and BLIK are selected by Stripe from payment methods enabled in the Stripe Dashboard. The server does not constrain `payment_method_types`.

## Setup and Next Steps

1. In Stripe test mode, create active one-time PLN Prices that match the three package amounts shown in the application catalog.
2. Put the matching test keys and Price IDs in the deployment host's environment. Keep `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` server-side. `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` is public and must be available when building the frontend image.
3. Enable card and BLIK in the Stripe Dashboard for the same account and mode.
4. Configure an HTTPS webhook endpoint at `https://cvka.221studio.pl/api/v1/billing/webhook` for `checkout.session.completed` and `checkout.session.async_payment_succeeded`; copy that endpoint's signing secret into `STRIPE_WEBHOOK_SECRET`.
5. Rebuild and restart the application after changing the public key or server settings. Verify a successful test payment grants the package once, and verify an unpaid session grants nothing.
6. After test mode works, repeat the setup with live Prices, live keys, and a live webhook endpoint. Do not mix test and live values.

### Project flow

The billing page asks the backend to create a Checkout Session for a catalog package. The backend returns its `client_secret`; Stripe.js loads from Stripe's hosted `dahlia` script and mounts the embedded payment form. A signed paid-session webhook grants the match credits and 30-day AI access idempotently.

### Test mode

Use Stripe's test keys and test payment details. Stripe documents `4242 4242 4242 4242` as a basic successful test card; use a future expiry date and any three-digit CVC. Test BLIK with Stripe's documented test flow. Never use real card details in test mode.

### Resources

- [Stripe support](https://support.stripe.com)
- [Stripe documentation MCP](https://docs.stripe.com/mcp)
- [Stripe webhooks](https://docs.stripe.com/webhooks)
- [Stripe testing](https://docs.stripe.com/testing)
- [Stripe BLIK](https://docs.stripe.com/payments/blik)
