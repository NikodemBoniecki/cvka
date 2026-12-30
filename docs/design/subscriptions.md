# CVKA subscriptions and entitlements

## Product decisions

- The homepage is the source of truth for the existing one-time offer: 3 for free, then packs of 10 for 4.99 PLN, 20 for 8.99 PLN, and 50 for 19.99 PLN. Keep those packs available. The homepage's old “no subscription” copy is superseded by this document; the packs remain one-time purchases.
- A free account starts with 3 successful tailored CVs, once per account. It does not reset monthly. Redeeming public promo code `221` changes that account's free lifetime allowance from 3 to 5; repeated redemption does not stack.
- Each successful tailoring of one job into one saved tailored CV consumes one match. Ranking, ATS viewing, saving an offer, previewing, and preparing questions do not consume. Queue submission reserves one match. Successful completion commits it; failed work releases it. Repeated operation IDs do not consume twice.
- Plus and Pro are monthly subscriptions. Their allowance resets at the Stripe subscription period start. Active and trialing subscriptions are entitled until period end. A canceled or otherwise inactive subscription falls back to the remaining free allowance.
- Google admin accounts bypass product match limits. This does not disable infrastructure or provider safety limits.
- Proposed prices and allowances are launch configuration, not business-approved prices: Plus 29 PLN/month for 30 matches; Pro 59 PLN/month for 100 matches. Environment variables configure the catalog values. The one-time packs above are retained separately.
- Product match usage is distinct from the OpenRouter resume-creation quota. The latter remains a provider-specific technical quota and is not included in billing usage.

## Checkout and taxes

Use Stripe-hosted Checkout in subscription mode, with PLN recurring Prices configured in Stripe. Request both `card` and `blik` payment methods. Stripe's current Poland pricing lists standard EEA cards at 1.5% + 1 PLN, BLIK at 1.6% + 1 PLN, and Stripe Billing at 0.7% of subscription volume. Stripe lists BLIK as supporting recurring payments, PLN, and Checkout. These methods must be enabled/approved on the actual Stripe account before live checkout. Sources: [Stripe Poland pricing](https://stripe.com/en-pl/pricing), [Stripe BLIK](https://stripe.com/en-pl/payment-method/blik).

Stripe is the selected provider for the stated lowest-fee criterion. CVKA remains responsible for its tax, invoicing, consumer, and accounting obligations; Stripe's hosted Checkout does not make Stripe the Merchant of Record. No Stripe products, Prices, or live payments were created by this implementation. Before opening Checkout, CVKA verifies the configured Price is in PLN, has the configured amount, and recurs monthly. Live Checkout needs an API secret, two existing recurring PLN Price IDs, and a webhook signing secret.

## Module interface and lifecycle

`app.services.billing` is the backend seam. It exposes entitlement snapshots, idempotent usage reservation/settlement, one-time promo redemption, Stripe Checkout session creation, signature verification, and verified webhook application. Routers do not implement quota math. The SQLAlchemy tables are `billing_accounts`, `billing_subscriptions`, `match_usage`, `stripe_webhook_events`, and `admin_bootstrap`; startup `create_all` creates them for SQLite and PostgreSQL.

- `GET /api/v1/billing/catalog`: current monthly plans plus existing one-time pack values.
- `GET /api/v1/billing/entitlements`: plan, period, feature entitlement, usage, and remaining matches.
- `POST /api/v1/billing/promo`: body `{ "code": "221" }`; one redemption per account.
- `POST /api/v1/billing/checkout`: body `{ "plan_id": "plus" | "pro" }`; returns a Stripe-hosted URL. Missing credentials or Price IDs return a configuration error. The browser return URL does not grant entitlement.
- `POST /api/v1/billing/webhook`: verifies the Stripe timestamped HMAC against the raw body, rejects stale signatures, and deduplicates event IDs. Signed subscription created/updated/deleted events are the source of subscription state. Unknown or repeated events do not grant access.
- `POST /api/v1/billing/admin/bootstrap`: an active Google login session plus one-time code. Login sessions now retain their provider, so a LinkedIn or internal render session cannot claim admin. The database atomically claims the single bootstrap slot and stores only account ID and claim time, never the code.

The match ledger has a unique `(user_id, operation_id)` constraint. Queue and direct tailoring routes reserve before expensive work; background workers settle after the result is persisted. Database write serialization keeps concurrent reservations under the allowance. Webhook event IDs make provider retries idempotent. Local tests use the in-process Stripe transport mock and do not call Stripe.

## Runtime configuration

See `apps/backend/.env.example` for names and defaults:

- `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`
- `STRIPE_PRICE_PLUS_MONTHLY`, `STRIPE_PRICE_PRO_MONTHLY` (must identify recurring PLN Prices)
- `BILLING_PLUS_PRICE_PLN`, `BILLING_PLUS_MATCH_LIMIT`, `BILLING_PRO_PRICE_PLN`, `BILLING_PRO_MATCH_LIMIT`
- `ADMIN_BOOTSTRAP_CODE`

The admin code must be supplied through the deployment's secret configuration, only works for an active Google login, can be claimed once, and is never written to CVKA's database/config file or logs. Existing sessions without provider metadata need to sign in again after rollout. Do not commit the deployed value. Rotating a consumed bootstrap requires an explicit operational database reset/procedure rather than reusing the code.

