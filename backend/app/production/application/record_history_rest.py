"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.production.domain import permissions as P
from app.core.interfaces.record_history import register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.production.infrastructure.models import DowntimeEvent, ProductionResultEntry, ShiftDefinition, WasteRecord, WasteRecordCategory, WorkCenter
from app.production.infrastructure.execution_models import ProductionRun, ProductionRunMember, ShiftRoster, ShiftRosterMember


def register_rest():
    register_record_history('production_downtime', P.DOWNTIME_READ, lambda db, tenant, identity, model=DowntimeEvent: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(DowntimeEvent, 'production_downtime')
    register_record_history('production_waste', P.WASTE_READ, lambda db, tenant, identity, model=WasteRecord: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(WasteRecord, 'production_waste')
    register_record_history('production_result', P.RESULTS_READ, lambda db, tenant, identity, model=ProductionResultEntry: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ProductionResultEntry, 'production_result')
    register_record_history('work_center', P.WORK_CENTERS_READ, lambda db, tenant, identity, model=WorkCenter: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(WorkCenter, 'work_center')
    register_record_history('shift', P.SHIFTS_READ, lambda db, tenant, identity, model=ShiftDefinition: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ShiftDefinition, 'shift')
    register_record_history('shift_roster', P.ROSTERS_READ, lambda db, tenant, identity, model=ShiftRoster: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ShiftRoster, 'shift_roster')
    register_record_history('production_run', P.RUNS_READ, lambda db, tenant, identity, model=ProductionRun: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ProductionRun, 'production_run')
    register_model(ShiftRosterMember, 'shift_roster', parent=lambda row, db: parent_record(db, row, ShiftRoster, 'shift_roster_id'))
    register_model(ProductionRunMember, 'production_run', parent=lambda row, db: parent_record(db, row, ProductionRun, 'production_run_id'))
    register_model(WasteRecordCategory, 'production_waste', parent=lambda row, db: parent_record(db, row, WasteRecord, 'waste_record_id'))
    from app.production.application.downtime_service import DowntimeService
    instrument(DowntimeService, {'create': 'created', 'update': 'updated', 'close': 'closed', 'delete': 'deleted'})
    from app.production.application.waste_service import WasteService
    instrument(WasteService, {'create': 'created', 'update': 'updated', 'delete': 'deleted'})
    from app.production.application.result_service import OrderResultService
    instrument(OrderResultService, {'create': 'created', 'update': 'updated', 'delete': 'deleted', 'correct': 'corrected'})
    from app.production.application.services import WorkCenterService
    instrument(WorkCenterService, {'create_work_center': 'updated', 'update_work_center': 'updated', 'delete_work_center': 'updated'})
    from app.production.application.services import ShiftDefinitionService
    instrument(ShiftDefinitionService, {'create_shift_definition': 'updated', 'update_shift_definition': 'updated', 'delete_shift_definition': 'updated'})
    from app.production.application.execution_service import ExecutionService, TRANSITION_EVENTS
    instrument(ExecutionService, {'create_roster': 'updated', 'replace_roster': 'replaced', 'close_roster': 'closed', 'set_roster_member': 'members_updated', 'create_run': 'updated', 'update_run': 'updated', 'set_run_member': 'members_updated', 'load_roster': 'members_loaded', 'transition': lambda values: TRANSITION_EVENTS.get(values['action'], 'updated')})
