"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.workforce.infrastructure.models import WorkforceMember


def register_rest():
    register_record_history('workforce_member', 'workforce:members:read', lambda db, tenant, identity, model=WorkforceMember: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(WorkforceMember, 'workforce_member')
    from app.workforce.application.services import WorkforceService
    instrument(WorkforceService, {'create_workforce_member': 'updated', 'update_workforce_member': 'updated', 'delete_workforce_member': 'updated', 'link_user_to_member': 'user_linked', 'unlink_user_from_member': 'user_unlinked'})
