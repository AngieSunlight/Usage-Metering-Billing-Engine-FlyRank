# Build Log: AI usage

I used Claude as a step-by-step guide for this capstone. I typed and ran the code myself,
asked for explanations when I didn't understand something, and tested everything locally.

## Where AI helped
- **Design:** explained the schema, why idempotency belongs in a database unique constraint,
- **Stripe:** explained raw-body signature verification, event dedup, and out-of-order events.
- **Tooling:** walked me through Alembic, Docker, the Stripe CLI and pytest on Windows.

## Where AI was wrong, and what I changed
| Problem | What happened | What I did |
|---|---|---|
| Settings file named `app.py` | Clashed with the FastAPI entry point | Renamed it to `database.py`, fixed imports |
| Database driver | Default driver failed to import. The first diagnosis I was given (a stray environment variable) was wrong: my `.env` still had the old URL | Set `postgresql+psycopg2://` explicitly in `.env` |
| Empty migration | Alembic autogenerate produced no changes although the schema had changed | Wrote the migration by hand and checked it with `\d` in psql |
| Stripe CLI | `stripe listen` needed `--events` on the newer CLI | Listed the four events explicitly |
| Missed event | The first version only handled `customer.subscription.updated`, so the billing period stayed empty on a first subscription | Added `customer.subscription.created` |
| Secrets | `.env` and `__pycache__` were staged before the first commit | Fixed `.gitignore` and unstaged them |
| `.env.example` and Docker | The example `DATABASE_URL` was missing `+psycopg2`, and `docker compose up --wait` did not wait because the database had no healthcheck | Fixed the URL and added a Postgres healthcheck to `docker-compose.yml` |
| Misplaced app setup | The `lifespan` block and a second `app = FastAPI(...)` ended up at the bottom of `app.py`, which would have wiped every route and left the background job never starting | Replaced it with one `app = FastAPI(..., lifespan=lifespan)` near the top and confirmed with `findstr` that only one definition exists |
| Background job test | `tests/test_jobs.py` failed with `module 'background_jobs' has no attribute 'time'` | Added `import time` to `background_jobs.py` |
| Pydantic settings | `database.py` had both `class Config` and `model_config`, which Pydantic rejects | Removed `class Config` and kept `SettingsConfigDict` |

## Decisions I made myself
- Used Python and FastAPI with PostgreSQL, built step by step so I could explain each phase.
- Set the plan limits as Free 1,000 calls / 100,000 tokens and Pro 10,000 calls / 1,000,000 tokens.
- Priced Pro at £50/month in pounds, instead of the $29 example, and stored the price in the minor unit (5000).
- A cancelled Pro subscription falls back to the Free plan.
- Money is stored as integers: the plan price in the minor unit, usage cost in micro-units.
- Plan changes only come from verified Stripe webhooks, never from the checkout success page.
- Added a second test tenant and temporarily lowered the Free limit to 3, so the quota boundary and tenant isolation could be demonstrated quickly.
- Chose an hourly purge of webhook dedup rows older than 30 days as the background job.
- Calculating Costs for meter, billing and usage services

## What I'd do differently
- Add real authentication. `tenant_id` currently comes in the request body, so any caller could meter usage for any tenant; I'd replace it with per-tenant API keys.
- Add automated integration tests. The 4 tests cover the cost maths and the job's retries and alert; idempotency, quotas and webhooks were proven by running them and keeping screenshots in `EVIDENCE.md`. I'd also add a reconciliation job that compares the database to Stripe.

## What I can explain without help
- Why `(tenant_id, type, idempotency_key)` is unique, and what happens on a replay.
- Why the quota check holds a row lock on the tenant's subscription.
- Why token categories are priced separately and reasoning tokens count as output.