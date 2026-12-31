# CVKA packages and AI access

## Product rules

- Every account gets **3 free lifetime matches**. They do not expire and are not renewed monthly.
- Paid packs are one-time purchases: **10 matches for 4.99 PLN**, **20 for 8.99 PLN**, or **50 for 19.99 PLN**. A purchase adds its matches permanently and grants **30 days of access to model-backed features that do not consume a match**. There is no automatic renewal.
- One match pays for one completed CV tailored to one job. All model calls needed to produce that CV, including job-keyword extraction and question preparation, belong to that match. Reserve it when work starts, consume it on success, and return it on failure. Matches never expire, including unused paid matches after the 30-day AI-access window ends.
- A non-match model-backed feature requires an active 30-day AI-access window. It does not consume a match.
- A feature that makes no model call needs neither matches nor an AI-access window. Provider availability, provider quotas, and rate limits remain separate technical constraints.
- When another paid pack is purchased during an active AI-access window, its 30 days extend the existing expiry.

The homepage also mentions monthly plans, while the package rules above define one-time purchases only. Do not infer monthly prices or renewal terms from this document. The monthly-plan reference and the current billing implementation need product reconciliation before they are presented as part of this offer.

## Feature matrix

| Feature or flow | Uses a model? | Access rule |
| --- | --- | --- |
| Manual CV editing, section ordering, templates, preview, and PDF rendering/export | No | Available without an entitlement |
| Job-search import, rule-based offer metadata parsing, saving offers, and queue management | No | Available without an entitlement |
| Rule-based writing audit | No | Available without an entitlement |
| ATS score calculated from already extracted and cached job keywords | No | Available without an entitlement |
| Tailor one CV to one job, including keyword extraction, company research, question preparation, preview, generation, and factual audit | Yes | Every model call in the matching flow belongs to the same match; no 30-day window required |
| Parse or re-parse an uploaded CV into structured data | Yes | Active 30-day AI access; no match consumed |
| Resume wizard generation | Yes | Active 30-day AI access; no match consumed |
| Improve writing, enrich a CV, or regenerate selected content | Yes | Active 30-day AI access; no match consumed |
| Generate a cover letter, outreach message, or interview preparation separately from tailoring | Yes | Active 30-day AI access; no match consumed |
| Extract job keywords outside a tailoring operation | Yes | Active 30-day AI access; no match consumed |
| Add an application manually when company or role is missing | Sometimes | Current code may call the model to infer company and role. Treat it as a 30-day AI feature or remove the model fallback; current endpoint has no AI-access gate. |
| Score ATS fit from cached keywords | No | Available without an entitlement |
| Test an AI provider connection | Yes | Classification is unresolved; decide whether this setup call is covered by the 30-day AI-access window |

## Current implementation status

- The backend exposes the trusted one-time package catalog and a Stripe Checkout endpoint. Checkout takes a package ID; price and match count are resolved server-side from the catalog. The hosted Checkout is configured for card and BLIK in PLN. Stripe must have both methods activated for the live account.
- A verified successful Checkout Session grants the matching lifetime credits and a 30-day model-feature window. Webhook signature verification and event/session idempotency protect the grant. Returning from Checkout by itself grants nothing.
- The entitlement snapshot exposes trial, purchased, and combined match balances plus the current AI-access expiry. Matching reserves free trial credits first and then purchased credits; failed matches restore the reservation. Legacy monthly subscription records do not grant package credits or AI access.
- Non-match model routes reserve one user-visible action per request and settle it on completion; provider retries remain inside that action, while failed actions return the action slot. Each purchased 30-day window has a separate allowance of 10 actions, 100,000 input tokens, 20,000 output tokens, and five web searches. Token and search usage is recorded per model response; search-enabled requests reserve one search slot and cap the OpenRouter server tool at one use.
- Tailoring preparation reserves the same match operation later transferred to Queue/Tailor or persisted with a preview for confirmation. Successful preparation responses are checkpointed and replayed for the same operation ID; cancellation and failed preparation return the reservation. The manual-application model fallback is in the dormant, unmounted applications router.
- Promo code `221` raises the free lifetime allowance from 3 to 5 once per account. OpenRouter provider quota remains a separate technical limit.
- Live checkout still requires Stripe runtime credentials and a configured webhook secret. No credentials or live products are stored in the repository. The stated package prices are the current homepage catalog values.

## Billing API contract

- `GET /api/v1/billing/catalog` returns one-time `packages` with `package_id`, `match_count`, `price_pln_grosz`, `ai_access_days: 30`, and `match_expiry: "never"`.
- `GET /api/v1/billing/entitlements` includes `is_admin`, `trial_matches_remaining`, `purchased_matches_remaining`, `matches_remaining`, `ai_access_active`, and `ai_access_until` (ISO-8601 or `null`). It also includes `ai_actions_remaining`, `ai_input_tokens_remaining`, `ai_output_tokens_remaining`, `ai_web_searches_remaining`, `ai_quota_window_starts_at`, and `ai_quota_window_ends_at`. Quota counts are `null` for admins, `0` when no access window is active, and otherwise reflect the currently active package window. `ai_access_until` is the overall stacked expiry; `ai_quota_window_ends_at` is the boundary at which the current quota resets to the next purchased window.
- `POST /api/v1/billing/checkout` accepts `{ "package_id": "match_10" | "match_20" | "match_50" }` and returns `{ "checkout_url": "https://..." }`.

## RONALDINHO model cost estimate

The normal Tailor queue journey has **six logical model completions** for one successful RONALDINHO CV:

| Order | Code path | Completion |
| --- | --- | --- |
| 1 | `prepare_heavy_text` → `extract_job_keywords` | Extract requirements before the user answers questions |
| 2 | `prepare_heavy_plus_interview` | Research the company with `web_search` |
| 3 | `prepare_heavy_plus_interview` | Generate the offer analysis and questions |
| 4 | `_execute_tailoring_pipeline_inner` → `extract_job_keywords` | Extract the same job keywords again in the worker |
| 5 | `rewrite_ronaldinho` | Generate the final CV |
| 6 | `audit_ronaldinho` | Check factual claims and return corrections |

The current Tailor page uses the queue path above; it does not call `/improve/preview`. That endpoint is an alternate matching path: on a cache miss it performs keyword extraction, then RONALDINHO generation and factual audit (three completions); with a valid keyword cache it performs the latter two (two completions). These calls belong to that same match. Do not add the alternate preview path on top of the queue's generation and audit unless telemetry shows both ran for one successful CV. The ordinary free-text queue path does not persist the keyword cache during `prepare_heavy_text`; the worker then extracts keywords unconditionally. Confirmation has auxiliary cover-letter, outreach, and interview-prep generation disabled. Company research can make zero or multiple searches; `max_results=5` limits results per search, not searches per request. The current payload sets neither `max_uses` nor `max_tool_calls`; OpenRouter documents a default budget of up to 30 server-tool steps. [OpenRouter web-search docs](https://openrouter.ai/docs/guides/features/server-tools/web-search)

`prepare_heavy_text` and `prepare_heavy` reserve one match before their first model call. The same operation ID is kept through queueing or preview confirmation. A successful preparation response is persisted for retries with the same operation ID, so a client retry does not repeat model preparation. A failed or explicitly cancelled preparation releases its match. The unmounted manual-application router retains its best-effort model fallback but is not part of the active API surface.

`complete_json` allows two content retries, for up to three application attempts per logical completion. The OpenRouter/LiteLLM router also retries rate limits up to three times and timeouts or server errors up to two times. Actual provider requests and search queries can therefore exceed the six logical completions, especially after invalid output or transport failures. No production usage log is available here to measure retry frequency, provider region, cached tokens, reasoning tokens, or web-search query counts.

### Rates and synthetic estimate

The configured model is `google/gemini-3.8-flash`, sent through OpenRouter. Output rates include response and reasoning tokens.

| OpenRouter route/provider | Through December 31, 2026: input / output per 1M | Starting January 1, 2027: input / output per 1M |
| --- | ---: | ---: |
| Google AI Studio, global | $0.75 / $3.75 | $1.50 / $7.50 |
| Google Vertex, global | $0.75 / $3.75 | $1.50 / $7.50 |
| Google Vertex, non-global | $0.825 / $4.125 | $1.65 / $8.25 |

OpenRouter's current model page shows the provider rates and its routing options. Google's pricing table publishes the January 1 increase. OpenRouter does not state on the model page when its pass-through price will update, so the January estimate assumes it follows Google's schedule. [OpenRouter model/provider rates](https://openrouter.ai/google/gemini-3.8-flash) · [Google pricing schedule](https://cloud.google.com/model-garden/pricing)

OpenRouter's model page lists web search at **$14 per 1,000 search requests** ($0.014 each), in addition to model tokens. The effective search engine and provider pass-through can change the charge. [OpenRouter model pricing](https://openrouter.ai/google/gemini-3.8-flash) · [OpenRouter web-search pricing](https://openrouter.ai/docs/guides/features/server-tools/web-search)

To estimate tokens, five distinct rendered input templates were measured with synthetic data only: a CV with two roles and seven bullets, a five-paragraph fictional platform-engineering offer, fictional company research, four short answers, and a synthetic rewritten CV. The six rendered prompts plus system prompts totaled about **50,700 characters**, estimated at **12,700–15,900 input tokens** using 3.2–4 characters per token. Synthetic structured responses were budgeted at **4,000–7,000 output tokens**. These are planning estimates, not tokenizer/API measurements; fetched search-result text is not included. The current application does not expose per-call input-token telemetry in the inspected code, and no production usage or billing logs were available.

| Successful RONALDINHO CV, one research search | Baseline variable cost estimate | 10× cost for 90% gross margin before payment fees |
| --- | ---: | ---: |
| Current rates, assuming one search | **$0.04–$0.06** | **$0.40–$0.60 per match** |
| January 1 rates, assuming one search | **$0.06–$0.10** | **$0.60–$1.00 per match** |

These are baseline estimates for the six-completion queue path, including one $0.014 search, and excluding retries and abandoned preparations. They use 12,700–15,900 input and 4,000–7,000 output tokens across the six completions. A complete repeat of all six completions and one search would bring the two-attempt total to roughly **$0.08–$0.12 currently** or **$0.12–$0.20 from January 1**. `complete_json` permits up to three application attempts per completion; repeating the full path three times would be roughly **$0.12–$0.18 currently** or **$0.18–$0.30 from January 1**, before router retries. These are retry stress cases, not observed averages. Actual retry patterns can be uneven, and router retries/tool execution can raise cost further.

Let `A` be abandoned pre-match preparations per successful CV and `Cprep` their average model/search cost. Add `A × Cprep` to the successful-CV cost. The six-completion prompt estimate does not include per-call token telemetry, so `Cprep` cannot be isolated reliably from the current synthetic aggregate. With the default web-search budget, 30 searches add up to $0.42 per research attempt; a full three-attempt research retry could spend up to $1.26 on search alone. This is a documented tool budget scenario, not an observed amount or a hard ceiling across transport retries.

The 30-day entitlement uses an initial fair-use quota of 10 completed user-visible AI actions, 100,000 input tokens, 20,000 output tokens, and five web-search requests per 30-day package window. Internal provider retries remain inside the action; failed actions return their action slot. Each stacked package contributes a fresh window and quota. The arithmetic is 100,000 × input rate + 20,000 × output rate + 5 × $0.014: current global **$0.075 + $0.075 + $0.070 = $0.22**, current non-global **$0.0825 + $0.0825 + $0.070 = $0.235** (about **$0.24**), January global **$0.15 + $0.15 + $0.070 = $0.37**, and January non-global **$0.165 + $0.165 + $0.070 = $0.40**. Cap each search-enabled non-match model request at one search.

#### Package cost at a 90% gross-margin target

For package size `n`, let `C` be `FX × (n × expected match cost + one 30-day non-match access allowance)` in PLN. Without payment fees, 90% margin of customer-paid price requires `P = C / 0.10`. For Stripe BLIK at rate `r = 0.016` and fixed fee `f = PLN 1`, the requested interpretation—profit after model and Stripe costs equals 90% of customer-paid price—requires `P = (C + f) / (0.10 − r)`. A separate interpretation, 90% margin measured against proceeds after Stripe fees, is `P = (10 × C + f) / (1 − r)`. These are different targets; the first is the requested stricter customer-paid-price definition. The calculation uses the NBP December 31, 2026 reference of **PLN 4.1874/USD** and Stripe's published Poland fees: EEA card **1.5% + PLN 1**, BLIK **1.6% + PLN 1**. Both Stripe columns use the higher BLIK rate. It assumes one capped 30-day access allowance per package purchase, no taxes or FX settlement spread, and baseline one-search match cost; it does not include retry/abandonment stress costs above.

| Rate basis | Package | No fee: 90% of paid price | Stripe BLIK: 90% of paid price | Stripe BLIK: 90% of post-fee proceeds |
| --- | ---: | ---: | ---: | ---: |
| Current | 10 matches | PLN 25.96–34.96 | PLN 42.81–53.53 | PLN 27.40–36.55 |
| Current | 20 matches | PLN 42.71–60.09 | PLN 62.75–83.44 | PLN 44.42–62.08 |
| Current | 50 matches | PLN 92.96–135.46 | PLN 122.57–173.17 | PLN 95.49–138.68 |
| January 1 | 10 matches | PLN 40.62–58.62 | PLN 60.26–81.69 | PLN 42.29–60.59 |
| January 1 | 20 matches | PLN 65.74–100.50 | PLN 90.17–131.54 | PLN 67.83–103.15 |
| January 1 | 50 matches | PLN 141.12–226.12 | PLN 179.90–281.09 | PLN 144.43–230.81 |

These are cost-based target-price calculations, not recommended published prices. Existing homepage prices remain unchanged. The displayed pack prices are below these preliminary targets; actual required prices may be lower or higher once measured cache use, retries, abandonment, and non-match action mix replace the assumptions. The access allowance is granted with each purchase and stacks, so each purchase also adds another window's fair-use budget.

OpenRouter passes through inference rates without model markup, but its Standard account currently charges 5.5% on credit purchases with an $0.80 minimum; this credit-top-up fee is outside the Stripe package-price calculations and can further reduce margin. [OpenRouter pricing](https://openrouter.ai/pricing/) · [OpenRouter fee details](https://openrouter.ai/docs/faq)

Without production API usage and billing records, CVKA cannot know the actual per-CV token distribution, reasoning-token share, retries, search-engine mix, search count, cache hit rate, or actual per-provider routing. The estimate should not be used as a final price without instrumentation.
