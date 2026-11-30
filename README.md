# Usage Metering & Billing Engine

A multi-tenant backend that answers three questions for a SaaS product: how much has this
customer used, what does it cost, and have they hit their plan limit?

- **Meters** API calls and AI tokens with exactly-once guarantees under retries
- **Enforces plan quotas** (429 when exhausted, 402 when the subscription is unpaid)
- **Prices usage** with AI-token rules (cached input is cheaper, reasoning tokens are billed as output)
- **Syncs plans with Stripe test mode** through signed, deduplicated webhooks

Built for the FlyRank Internship, Backend Track capstone. Python, FastAPI, PostgreSQL.

## Architecture

```
Client
  |  POST /generate        GET /usage          POST /checkout
  v                           v                     v
+---------------- FastAPI routes (app.py): validation, status codes ----------------+
        |                      |                       |
   MeterService           UsageService           BillingService
 (row lock, replay       (monthly rollup,       (Checkout session,
  check, quota, insert)   cost via cost.py)      webhook dedup + plan sync)
        \_____________________|_______________________/
                              v
          PostgreSQL: tenants, plans, subscriptions,
          usage_events, processed_webhook_events

Stripe Checkout (test mode) --signed webhook--> POST /webhooks/stripe
   verify signature (forged -> 400) -> dedupe event id -> update tenant plan/status
```

Routes only validate input and map errors to status codes. Services hold the business logic.
Models only talk to the database. Full reasoning is in [design.md](design.md) and the proofs
are in [EVIDENCE.md](EVIDENCE.md).

## Plans and quotas

| Plan | API calls / month | AI tokens / month | Price |
|------|-------------------|-------------------|-------|
| Free | 1,000 | 100,000 | 0 |
| Pro  | 10,000 | 1,000,000 | £50.00 / month |

- A request is allowed if `used + requested <= limit`. Call 1,000 succeeds on Free; call 1,001 gets 429.
- Usage is counted per calendar month (UTC).
- **429** means the quota is exhausted (the response includes a `Retry-After` header).
- **402** means the subscription is `past_due`.
- The Pro price is stored as `5000` (pence) in `price_cents`. Usage costs returned by `/usage`
  are illustrative and use the USD token rates pinned in `pricing.py`.

## Setup (clean machine)

Requires Docker Desktop and Python 3.11+. The Stripe part is only needed for the Checkout demo:
a free Stripe account in **test mode** and the Stripe CLI. No credit card is needed anywhere.

```bash
git clone https://github.com/<your-username>/Usage-Metering-Billing-Engine-FlyRank.git
cd Usage-Metering-Billing-Engine-FlyRank
python -m venv .venv
# Windows (PowerShell): .venv\Scripts\Activate.ps1      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
```

Start Postgres, apply migrations, and launch the API on port 8000 (one command):

```bash
docker compose up -d --wait && alembic upgrade head && uvicorn app:app --port 8000
```

In a second terminal (venv active), seed the demo data:

```bash
python seed.py
```

This creates the Free and Pro plans and a demo tenant with the fixed id
`9fd7c4f9-719f-40d8-b5e6-4bb7b922010a`, on the Free plan.

Run the tests with `python -m pytest -q`. Interactive API docs are at http://localhost:8000/docs.

### Stripe test mode (only for Checkout and webhooks)

1. In your Stripe **test mode** dashboard, create a recurring monthly "Pro" price. Put its
   `price_...` id and your `sk_test_...` secret key in `.env`.
2. Run `stripe login`, then:
   ```bash
   stripe listen --events checkout.session.completed,customer.subscription.created,customer.subscription.updated,customer.subscription.deleted --forward-to localhost:8000/webhooks/stripe
   ```
3. Copy the `whsec_...` signing secret it prints into `.env` as `STRIPE_WEBHOOK_SECRET`, then restart the API.
4. Call `POST /checkout` with the demo tenant id, open the returned URL, and pay with test
   card `4242 4242 4242 4242` (any future expiry, any CVC). Never use live mode.

## Try it

```bash
curl -X POST http://localhost:8000/generate \
  -H "Content-Type: application/json" -H "Idempotency-Key: demo-1" \
  -d '{"tenant_id": "9fd7c4f9-719f-40d8-b5e6-4bb7b922010a", "input_tokens": 1000, "output_tokens": 500}'

curl "http://localhost:8000/usage?tenant_id=9fd7c4f9-719f-40d8-b5e6-4bb7b922010a"
```

On Windows PowerShell use `curl.exe`, or use the Swagger UI at `/docs`. Repeating the first
call with the same `Idempotency-Key` returns the same response and records nothing new.

## Design notes

- **Exactly-once metering:** a unique constraint on `(tenant_id, type, idempotency_key)`, plus a
  per-tenant row lock so concurrent requests cannot both pass the quota check. A replay is
  detected before the quota check, so retrying a request that used the last unit still succeeds.
- **Money is stored as integers:** plan prices in the currency's minor unit, usage costs in
  micro-units. Rates are pinned in `pricing.py`.
- **Token pricing:** each category (fresh input, cached input, output) is priced at its own rate.
  Reasoning tokens are billed at the output rate. Categories are never added together before pricing.
- **Webhooks:** raw-body signature verification, the Stripe event id as a primary key for
  dedup, and the dedup row and plan change committed in one transaction.
- **Background job:** an hourly purge of webhook dedup rows older than 30 days, with 3 retries
  and an `ALERT` log line if it still fails (`background_jobs.py`).

## Limitations

- No authentication: `tenant_id` is sent in the request body. A real service would derive it from an API key.
- Webhook events that arrive badly out of order or very late could overwrite newer subscription
  state. A reconciliation job against Stripe would catch this; it is not built.
- Token rates in `pricing.py` are illustrative, not a real provider's price list.
- API-call "cost" is informational at a pinned per-call rate. There is no overage billing,
  invoicing or proration.
- The per-tenant row lock serialises metering for one tenant, which is fine at this scale but
  limits per-tenant throughput.
- The background job runs inside the API process, so several API instances would each run it.
- Stripe test mode only.