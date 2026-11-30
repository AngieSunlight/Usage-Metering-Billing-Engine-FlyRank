from datetime import datetime, timezone

from sqlalchemy import BigInteger, cast, func
from sqlalchemy.orm import Session

from cost import format_micro, token_cost_micro
from meter_service import TenantNotFound, month_start
from models import Subscription, UsageEvent
from pricing import API_CALL_RATE, CURRENCY, TOKEN_RATES


class UsageService:
    def __init__(self, db: Session):
        self.db = db

    def rollup(self, tenant_id) -> dict:
        sub = self.db.query(Subscription).filter(Subscription.tenant_id == tenant_id).one_or_none()
        if sub is None:
            raise TenantNotFound()

        since = month_start(datetime.now(timezone.utc))
        calls = self._used(tenant_id, "api_call", since)
        tokens = self._used(tenant_id, "ai_tokens", since)
        breakdown = self._token_breakdown(tenant_id, since)

        call_cost = calls * API_CALL_RATE
        token_cost = token_cost_micro(breakdown)
        total = call_cost + token_cost

        return {
            "tenant_id": str(tenant_id),
            "plan": sub.plan.name,
            "status": sub.status,
            "period_start": since.isoformat(),
            "currency": CURRENCY,
            "usage": {
                "api_call": {
                    "used": calls, "limit": sub.plan.api_call_limit,
                    "cost_micro": call_cost, "cost": format_micro(call_cost),
                },
                "ai_tokens": {
                    "used": tokens, "limit": sub.plan.ai_token_limit,
                    "breakdown": breakdown,
                    "cost_micro": token_cost, "cost": format_micro(token_cost),
                },
            },
            "total_cost_micro": total,
            "total_cost": format_micro(total),
        }

    def _used(self, tenant_id, usage_type, since):
        return (
            self.db.query(func.coalesce(func.sum(UsageEvent.quantity), 0))
            .filter(UsageEvent.tenant_id == tenant_id, UsageEvent.type == usage_type,
                    UsageEvent.created_at >= since)
            .scalar()
        )

    def _token_breakdown(self, tenant_id, since):
        # Sum each category out of the JSONB `meta` column stored in Phase 2.
        fields = list(TOKEN_RATES)
        cols = [func.coalesce(func.sum(cast(UsageEvent.meta[f].astext, BigInteger)), 0) for f in fields]
        row = (
            self.db.query(*cols)
            .filter(UsageEvent.tenant_id == tenant_id, UsageEvent.type == "ai_tokens",
                    UsageEvent.created_at >= since)
            .one()
        )
        return {f: int(v) for f, v in zip(fields, row)}