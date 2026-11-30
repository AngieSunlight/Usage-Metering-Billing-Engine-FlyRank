# Design: Usage Metering & Billing Engine

## Non-Goal
- No invoicing, proration, or overage billing in the core build

## The Problem
- A multi-tenant service that meters usage (API calls, AI tokens), enforces plan quotas, calculates cost, and syncs subscription state from Stripe test mode, with exactly-once guarantees under retries.

## Layer Sketch
- Layers: HTTP (app.py / routes) -> services (MeterService, BillingService, UsageService) -> data (models.py, database.py)
- Pricing lives in `pricing.py` and `cost.py` (pure functions, no database access).
- `background_jobs.py` runs a periodic cleanup job started from the app's lifespan.

## Database Schema
All money is stored as integers. Plan prices are stored in cents. Money is never stored as floats.

### Tenants
- id (PK)
- name
- created_at

### Plans
- id (PK)
- name
- api_call_limit
- ai_token_limit
- price_cents

### Subscriptions
- id (PK)
- tenant_id (FK)
- plan_id (FK)
- status ('active' / 'past_due' / 'canceled')
- stripe_customer_id
- stripe_subscription_id
- current_period_start
- current_period_end

### Usage Events
- id (PK)
- tenant_id (FK)
- type
- quantity
- idempotency_key
- meta
- created_at
- Unique constraint on (tenant_id, type, idempotency_key)

### Processed Webhook Events
- stripe_event_id (PK)
- processed_at

## Plans and Quotas

| Plan | API calls/month | AI tokens/month |  Price  |
|------|-----------------|-----------------|---------|
| Free | 1,000           | 100,000         |    0    |
| Pro  | 10,000          | 1,000,000       |£50/month|

## Quota Rules
- A request is allowed if used + requested <= limit. On Free, call #1,000 succeeds and call #1,001 is rejected.
- 429 Too Many Requests: quota exhausted. The body states which quota, usage, limit, and suggests upgrading. Includes a Retry-After header.
- 402 Payment Required: subscription status blocks the action (past_due or canceled).
- 404 Not Found: the tenant does not exist.
- Usage is counted per calendar month.
- For a new request, the order of checks is: idempotency replay, subscription status, quota, then insert. A replay is answered before the quota check, so a retry of an already-counted request still succeeds when the quota is now full.

## API Contract

| Endpoint | Purpose |
|----------|---------|
| `POST /generate` | Billable action. Checks quota, records usage, returns cost. |
| `GET /usage?tenant_id=...` | Returns `{ used, limit, cost }` per usage type. |
| `POST /checkout` | Creates a Stripe Checkout session for the Pro upgrade. |
| `GET /checkout/success`, `GET /checkout/cancel` | Landing pages after Checkout. They never change the plan. |
| `POST /webhooks/stripe` | Receives Stripe events. Verifies the signature, deduplicates, and updates the tenant's plan and status. |

## Idempotency Strategy
- Client sends Idempotency-Key header on POST /generate.
- Handler tries INSERT ... usage_events with that key. If it hits the unique constraint (IntegrityError), fetch and return the original event's result instead of erroring — same response either way.
- Enforcement lives in the database, not in check-then-insert application code, so concurrent retries cannot race.

## Cost Model
- Money is stored as integer micro-units (1 unit of currency = 1,000,000 micro-units). Rates are pinned in `pricing.py`.
- Each token category is priced at its own rate: fresh input, cached input (cheaper), output. Reasoning tokens are billed at the output rate. Categories are never added together before pricing.
- `input_tokens` means fresh, non-cached input. `cached_input_tokens` is counted separately and is not included in `input_tokens`.
- Quota counts all four token categories together. Cost prices each category separately.
- Cost is not stored per event. `GET /usage` sums the month's tokens per category from the stored events, prices them in integer math, and rounds half-up once at the end.
- API calls have an informational per-call rate. There is no overage billing, so the plan price is flat.
- Usage cost figures use the currency of the rates in `pricing.py`. The plan price is set in the Stripe price.

## Stripe and Webhook Rules
- The plan only changes through verified webhooks. The checkout success page never changes it.
- Webhooks are verified against the raw request body. A bad signature returns 400 and changes nothing.
- The Stripe event id is the primary key of `processed_webhook_events`, so a replayed event is ignored. The dedup row and the plan change commit in one transaction.
- Handled events: `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`.
- A cancelled Pro subscription falls back to the Free plan.

## Background Job
- An hourly job deletes `processed_webhook_events` rows older than 30 days, so the dedup table does not grow forever.
- It retries 3 times with a growing delay and logs an `ALERT` line if every attempt fails.