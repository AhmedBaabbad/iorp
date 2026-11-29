"""Public tenant identity reads for module reporting; no user contact details are exposed."""
from sqlalchemy import select
from app.foundation.infrastructure.models import Organization


class ReportIdentityQueries:
    def __init__(self, db, tenant):
        self.db, self.tenant = db, tenant

    def timezone(self):
        return self.db.scalar(select(Organization.timezone).where(Organization.id == self.tenant.organization_id)) or 'UTC'

    def user_names(self, ids, search=None):
        from app.core.interfaces.user_directory import directory
        if search is None:
            return directory().names(self.db, self.tenant.organization_id, ids)
        wanted = set(ids)
        return {row['id']: row['name'] for row in directory().search_users(
            self.db, self.tenant.organization_id, search=search, active_only=False
        ) if row['id'] in wanted}
