"""Complaint item field edits complement, rather than duplicate, decision history."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.commercial.infrastructure.complaint_models import Complaint, ComplaintItem, ComplaintItemProperty
from app.commercial.application.complaint_service import ComplaintService


def register_rest():
    def item(row, db):
        return parent_record(db, row, ComplaintItem, 'item_id')
    def complaint(row, db):
        return parent_record(db, row, Complaint, 'complaint_id')
    register_record_history('complaint', 'commercial:complaints:read', lambda db, tenant, identity:
        db.scalar(ComplaintService(db, tenant).query().where(Complaint.id == identity).with_only_columns(Complaint.id)) is not None)
    register_model(ComplaintItem, 'complaint', parent=complaint)
    register_model(ComplaintItemProperty, 'complaint', parent=lambda row, db: complaint(item(row, db), db),
                   field_key=lambda row, field: f'properties.{row.key}.{field}',
                   line_number=lambda row, db: item(row, db).line_no)
    instrument(ComplaintService, {'update_items': 'updated'})
