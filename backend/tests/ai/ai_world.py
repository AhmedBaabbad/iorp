"""Shared pieces of the AI-001b tests: a tenant context, AI switched on for an organization, and its ledger rows."""
from decimal import Decimal

from app.ai.application import settings as ai_settings
from app.ai.domain import permissions as AP
from app.ai.infrastructure.models import AiUsageEvent
from app.ai.providers.base import Price
from app.core.tenancy import TenantContext
from tests.insights_world import ALL_READS

FULL = ALL_READS | {AP.GENERATE}
PRICED = Price(Decimal("0.000010"), Decimal("0.000030"))  # a non-zero price, so a reservation costs something


def tenant(org, user, permissions=FULL) -> TenantContext:
    return TenantContext(user_id=user.id, organization_id=org.id, permissions=frozenset(permissions))


def switch_on(db, org, user, cap=Decimal(0), enabled=True):
    return ai_settings.update(db, tenant(org, user, {AP.SETTINGS_MANAGE}), enabled=enabled, monthly_cost_cap=cap,
                              change_reason="switched for the test")


def events(db, org) -> list[AiUsageEvent]:
    db.expire_all()
    return db.query(AiUsageEvent).filter(AiUsageEvent.organization_id == org.id).order_by(AiUsageEvent.created_at).all()
