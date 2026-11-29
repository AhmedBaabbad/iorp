from uuid import UUID
from types import SimpleNamespace
from app.core.interfaces.user_directory import directory

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.commercial.application.workforce_enrichment import get_workforce_summary_row
from app.core.tenancy import TenantContext


# Single source of truth for who may be assigned as a customer's Sales Owner.
# Permission-based only -- never hardcode role names/codes here.
REQUIRED_SALES_OWNER_PERMISSIONS: frozenset[str] = frozenset(
    {"commercial:customers:read", "commercial:customers:update"}
)


class SalesOwnerEligibilityService:
    """Centralized Sales Owner eligibility policy.

    Used by the eligible-sales-owners endpoint and by customer create/update
    validation -- do not re-implement this query anywhere else.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_eligible_users(self, organization_id):
        eligible = set.intersection(*(directory().holders(self.db, organization_id, p) for p in REQUIRED_SALES_OWNER_PERMISSIONS))
        return [SimpleNamespace(**{**row, 'status': SimpleNamespace(value='active')})
                for row in directory().search_users(self.db, organization_id, limit=None) if row['id'] in eligible]

    def is_user_eligible(self, user_id, organization_id):
        return all(user_id in directory().holders(self.db, organization_id, p) for p in REQUIRED_SALES_OWNER_PERMISSIONS)

    def is_current_user_eligible(self, tenant: TenantContext) -> bool:
        return REQUIRED_SALES_OWNER_PERMISSIONS.issubset(tenant.permissions)

    def get_workforce_summary_row(self, user_id: UUID, organization_id: UUID) -> dict | None:
        return get_workforce_summary_row(self.db, user_id, organization_id)
