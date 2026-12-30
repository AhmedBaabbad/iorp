"""AI switched on or off per organization, and its monthly cost cap (AI-001 spec §7.2).

No row means disabled. A change needs a reason; it takes the same lock as the budget transitions (a new cap never
interleaves with a reservation) and is written to the activity log in the same transaction, so a change is never
left without its record. The organization always comes from the tenant context.

The cap never drops below what the month has already committed (spent + reserved, read under that lock): the budget's
invariant, spent + reserved <= monthly_cost_cap, holds after every commit. Switching off is always allowed and keeps
the commitments: requests in flight still settle against the cap they were reserved under.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai.application.budget import lock, month_start, totals
from app.ai.infrastructure.models import AiOrganizationSettings
from app.core.config import settings as config
from app.core.interfaces.activity_log import get_registered_activity_logger
from app.core.tenancy import TenantContext
from app.core.utils import utc_now

ACTION = "ai_settings.updated"
_PLACES = Decimal("0.000001")
MAX_CAP = Decimal("999999.999999")  # Numeric(12, 6)
ENTITY = "ai_settings"


class CapBelowCommitments(ValueError):
    """The new cap is below this month's spent + reserved (the AI-001c route answers it as a validation error)."""

    def __init__(self, committed: Decimal) -> None:
        self.committed = committed
        super().__init__(f"The monthly cost cap cannot be lower than this month's spent and reserved cost ({committed})")


@dataclass(frozen=True)
class OrganizationAiSettings:
    enabled: bool
    monthly_cost_cap: Decimal
    changed_by: UUID | None
    changed_at: datetime | None
    change_reason: str | None


def read(db: Session, organization_id: UUID) -> OrganizationAiSettings:
    row = db.query(AiOrganizationSettings).filter(AiOrganizationSettings.organization_id == organization_id).first()
    if row is None:
        return OrganizationAiSettings(False, config.ai_default_monthly_cap, None, None, None)
    return OrganizationAiSettings(row.enabled, row.monthly_cost_cap, row.changed_by, row.changed_at, row.change_reason)


def update(db: Session, tenant: TenantContext, *, enabled: bool, monthly_cost_cap: Decimal, change_reason: str,
           now: datetime | None = None) -> OrganizationAiSettings:
    reason = (change_reason or "").strip()
    if not reason:
        raise ValueError("A reason is required to change the AI settings")
    if monthly_cost_cap < 0:
        raise ValueError("The monthly cost cap cannot be negative")
    if monthly_cost_cap > MAX_CAP:
        raise ValueError("The monthly cost cap is too large")
    monthly_cost_cap = Decimal(monthly_cost_cap).quantize(_PLACES)
    organization_id = tenant.organization_id
    try:
        row = lock(db, organization_id)
        now = now or utc_now()
        reserved, spent = totals(db, organization_id, month_start(now))
        if monthly_cost_cap < spent + reserved:
            raise CapBelowCommitments(spent + reserved)
        before_enabled, before_cap = (None, None) if row is None else (row.enabled, str(row.monthly_cost_cap))
        if row is None:
            row = AiOrganizationSettings(organization_id=organization_id)
            db.add(row)
        row.enabled, row.monthly_cost_cap = enabled, monthly_cost_cap
        row.changed_by, row.changed_at, row.change_reason = tenant.user_id, now, reason
        db.flush()
        get_registered_activity_logger().log_activity_strict(
            db, organization_id, ACTION, ENTITY, row.id, None, tenant.user_id, None,
            # One {before, after} per field: the activity screens write it as "label: before → after" (N-02).
            {"enabled": {"before": before_enabled, "after": enabled},
             "monthly_cost_cap": {"before": before_cap, "after": str(monthly_cost_cap)}, "reason": reason},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return read(db, organization_id)
