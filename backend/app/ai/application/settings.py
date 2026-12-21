"""AI switched on or off per organization, and its monthly cost cap (AI-001 spec §7.2).

No row means disabled. A change needs a reason; it takes the same lock as the budget transitions (a new cap never
interleaves with a reservation) and is written to the activity log in the same transaction, so a change is never
left without its record. The organization always comes from the tenant context.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai.application.budget import lock
from app.ai.infrastructure.models import AiOrganizationSettings
from app.core.config import settings as config
from app.core.interfaces.activity_log import get_registered_activity_logger
from app.core.tenancy import TenantContext
from app.core.utils import utc_now

ACTION = "ai_settings.updated"
_PLACES = Decimal("0.000001")
MAX_CAP = Decimal("999999.999999")  # Numeric(12, 6)
ENTITY = "ai_settings"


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


def update(db: Session, tenant: TenantContext, *, enabled: bool, monthly_cost_cap: Decimal, change_reason: str) -> OrganizationAiSettings:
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
        before = None if row is None else {"enabled": row.enabled, "monthly_cost_cap": str(row.monthly_cost_cap)}
        if row is None:
            row = AiOrganizationSettings(organization_id=organization_id)
            db.add(row)
        row.enabled, row.monthly_cost_cap = enabled, monthly_cost_cap
        row.changed_by, row.changed_at, row.change_reason = tenant.user_id, utc_now(), reason
        db.flush()
        get_registered_activity_logger().log_activity_strict(
            db, organization_id, ACTION, ENTITY, row.id, None, tenant.user_id, None,
            {"before": before, "after": {"enabled": enabled, "monthly_cost_cap": str(monthly_cost_cap)}, "reason": reason},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return read(db, organization_id)
