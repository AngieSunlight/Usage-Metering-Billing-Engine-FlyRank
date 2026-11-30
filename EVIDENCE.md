# Evidence

One proof per requirement in the capstone brief. All runs were done locally against
`uvicorn app:app`, PostgreSQL in Docker, and Stripe in test mode. Screenshots are in the
`evidence/` folder, and the key lines are repeated as text under each one.

## Metering

### 1. A billable action creates exactly one usage event, even under retries

`POST /generate` with `Idempotency-Key: first_test` returned 200 with
`{"api_call": 1, "ai_tokens": 2500}`. The database holds exactly two rows for that key, one
`api_call` and one `ai_tokens`: one row per quota category for a single request.

For tenant `...0002`, key `b1` was sent once and then replayed (the final 200 in the API log).
The replay did not create a second row: the database holds exactly one row for `b1`.

![First request](evidence/Picture2.png)
![Two rows for first_test](evidence/Picture1.png)
![Replay of b1 in the API log](evidence/Picture26.png)
![One row for key b1](evidence/Picture25.png)

Key lines: `first_test` has 2 rows (`api_call | 1`, `ai_tokens | 2500`); `b1` has 1 row (`api_call | 1`).

## Quotas

### 2. Usage is checked against the plan; requests over the limit are rejected

The Free plan's API-call limit was temporarily set to 3 for this test, then restored to 1,000.
Requests `b1`, `b2` and `b3` returned 200 (the third lands exactly on the limit). Request `b4`
was rejected.

![Limit set to 3](evidence/Picture5.png)
![b1 returns 200](evidence/Picture20.png)
![b2 returns 200](evidence/Picture21.png)
![b3 returns 200](evidence/Picture22.png)

Key line: call 3 of 3 returns `200`; call 4 returns `429`.

### 3. Responses carry the correct status codes (429 / 402) and a message explaining why

**429, quota exhausted.** Request `b4` was rejected with a body naming the quota, usage and
limit, an upgrade suggestion, and a `retry-after` header (seconds until the monthly quota resets).

![429 quota exceeded](evidence/Picture23.png)

Key line: `429 {"error":"quota_exceeded","quota":"api_call","used":3,"limit":3,...}`

**402, subscription not in good standing.** The demo subscription was set to `past_due`, and
a new `/generate` request was rejected. It was set back to `active` afterwards.

![402 payment required](evidence/Picture13.png)

Key line: `402 {"error":"payment_required", ...}`

## Cost calculation

### 4. Monthly usage rolls up into a cost figure per tenant

![GET /usage for the demo tenant](evidence/Picture28.png)

Key lines: `ai_tokens.cost_micro = 16100`, `api_call.cost_micro = 1000`,
`total_cost_micro = 17100`.

### 5. AI token pricing handles cached input, reasoning tokens and output correctly

Worked example: 10,000 fresh input + 20,000 cached input + 2,000 output + 3,000 reasoning.

- input: 10,000 x 0.30 per 1M = 3,000 micro-units
- cached input: 20,000 x 0.03 per 1M = 600 micro-units
- output and reasoning (billed at the output rate): 5,000 x 2.50 per 1M = 12,500 micro-units
- total = 16,100 micro-units = 0.016100

The `/usage` result in section 4 shows the same breakdown and total. The tests cover the worked
example, reasoning billed as output, and cached input being cheaper than fresh input.

![pytest: 4 passed](evidence/Picture12.png)

Key line: `4 passed`.

### 6. Pricing constants are pinned in config, with proof of correct totals

All rates are pinned in `pricing.py`, and `cost.py` uses only integer math. The totals from
section 4 match the worked example above (16,100 for tokens, 1,000 for the API call, 17,100 in total).

## Stripe integration

### 7. Subscription checkout works end to end in Stripe test mode

`POST /checkout` created a Checkout session. After paying with the `4242 4242 4242 4242` test
card, Stripe sent `checkout.session.completed` and `customer.subscription.created`. Both were
forwarded to the app and returned `[200]`, and the tenant's plan changed to Pro with a billing
period filled in.

![stripe listen forwarding events](evidence/Picture9.png)
![API log for checkout and webhooks](evidence/Picture10.png)
![Tenant is now pro](evidence/Picture11.png)

Key line: `pro | active | sub_... | 2026-11-26 01:56:25+00`. The subscription was created on
26 Oct, so the period end is one month later.

### 8. Webhooks verify signatures, ignore duplicate events, and update plan and status

**Forged signature is rejected.** A request with a fake `Stripe-Signature` header returned 400
and changed nothing.

![Forged signature returns 400](evidence/Picture14.png)

Key line: `HTTP/1.1 400` with `{"error":"invalid_signature"}`.

**A replayed event is processed once.** The same signed event was sent twice. The first call was
processed, the second was recognised as a duplicate, and the event id appears once in
`processed_webhook_events`.

![Replay: processed, then duplicate](evidence/Picture15.png)

Key lines: `1 200 {'status': 'processed'}` then `2 200 {'status': 'duplicate'}`.

**Cancelling updates the plan.** The Pro subscription was cancelled in Stripe. The
`customer.subscription.deleted` event was forwarded with `[200]` and the tenant fell back from
Pro to Free.

![Cancel event forwarded](evidence/Picture30.png)
![Tenant back on free](evidence/Picture31.png)

Key line: `free | active` after the cancel.

## Data model, tests and documentation

### 9. The database includes tenants, plans, subscriptions and usage events; customer data is isolated per tenant

![All tables exist](evidence/Picture16.png)

Tables: `plans`, `tenants`, `subscriptions`, `usage_events`, `processed_webhook_events`.

Two tenants with different plans and usage were queried. Each only sees its own data.
Tenant `...0002` (Free) shows 3 API calls and 0 tokens against Free limits (the limit shows
1,000 because it was restored after the boundary test). The demo tenant (Pro, see section 4)
shows 1 API call and 35,000 tokens against Pro limits.

![Tenant ...0002 usage](evidence/Picture27.png)

Every query in the service layer filters on `tenant_id`, and the idempotency constraint is
scoped per tenant.

### 10. README, architecture diagram, setup instructions, and required files

Present in the repo root: `README.md` (architecture diagram, plan limits, setup, limitations),
`capstone.yaml`, `EVIDENCE.md`, `BUILDLOG.md`, `.env.example`, and `design.md`.

## Shared requirements

### Background job with retries and a failure alert

An hourly job purges webhook dedup rows older than 30 days (`background_jobs.py`). It retries
3 times with a growing delay and logs an `ALERT` line if it still fails. The retry and alert
behaviour is covered by `tests/test_jobs.py`.

The job starts with the API and runs once at startup:

![Job startup lines](evidence/Picture17.png)

A row dated 40 days ago was inserted, then removed by running the purge function:

![Purge removes the old row](evidence/Picture29.png)

Key line: the purge printed `1`.

### Secrets stay out of the repo

`.env` is git-ignored, `.env.example` holds placeholders only, and the git history was searched
for the Stripe key and webhook secret prefixes with no matches.