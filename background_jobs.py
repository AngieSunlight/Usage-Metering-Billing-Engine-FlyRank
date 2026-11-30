import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete

from database import SessionLocal
from models import ProcessedWebhookEvent

log = logging.getLogger("uvicorn.error")  # shows up in the uvicorn window

RETENTION_DAYS = 30
INTERVAL_SECONDS = 3600
MAX_ATTEMPTS = 3


def purge_old_webhook_events() -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)
    db = SessionLocal()
    try:
        result = db.execute(
            delete(ProcessedWebhookEvent).where(ProcessedWebhookEvent.processed_at < cutoff)
        )
        db.commit()
        return result.rowcount
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def run_with_retries(job, max_attempts: int = MAX_ATTEMPTS):
    for attempt in range(1, max_attempts + 1):
        try:
            result = job()
            log.info("job %s ok (result=%s)", job.__name__, result)
            return result
        except Exception:
            log.warning("job %s failed (attempt %d/%d)", job.__name__, attempt, max_attempts, exc_info=True)
            if attempt == max_attempts:
                log.error("ALERT: job %s failed after %d attempts", job.__name__, max_attempts)
                return None
            time.sleep(2 ** attempt)  # back off: 2s, then 4s


async def job_loop():
    log.info("background job started: purge_old_webhook_events every %ds", INTERVAL_SECONDS)
    while True:
        # The job is synchronous, so run it in a thread to keep the API responsive.
        await asyncio.to_thread(run_with_retries, purge_old_webhook_events)
        await asyncio.sleep(INTERVAL_SECONDS)