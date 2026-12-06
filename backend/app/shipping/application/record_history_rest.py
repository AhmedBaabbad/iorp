"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_earlier_steps, register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.shipping.infrastructure.models import Shipment, ShipmentLine, ShipmentReturn, ShipmentReturnLine
from app.shipping.infrastructure.directory_models import Carrier, Driver, Vehicle


def register_rest():
    register_record_history('shipment', 'shipping:shipments:read', lambda db, tenant, identity, model=Shipment: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Shipment, 'shipment')
    register_record_history('shipment_return', 'shipping:returns:read', lambda db, tenant, identity, model=ShipmentReturn: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ShipmentReturn, 'shipment_return')
    register_record_history('shipping_carrier', 'shipping:directory:read', lambda db, tenant, identity, model=Carrier: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Carrier, 'shipping_carrier')
    register_record_history('shipping_driver', 'shipping:directory:read', lambda db, tenant, identity, model=Driver: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Driver, 'shipping_driver')
    register_record_history('shipping_vehicle', 'shipping:directory:read', lambda db, tenant, identity, model=Vehicle: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Vehicle, 'shipping_vehicle')
    register_earlier_steps('shipment', lambda db, tenant, identity: _steps(db, tenant, shipment_id=identity))
    register_earlier_steps('shipment_return', lambda db, tenant, identity: _steps(db, tenant, return_id=identity))
    register_model(ShipmentLine, 'shipment', parent=lambda row, db: parent_record(db, row, Shipment, 'shipment_id'))
    register_model(ShipmentReturnLine, 'shipment_return', parent=lambda row, db: parent_record(db, row, ShipmentReturn, 'return_id'))
    from app.shipping.application.shipment_service import ShipmentService
    instrument(ShipmentService, {'create': 'created', 'update': 'updated', 'ready': 'ready', 'dispatch': 'dispatched', 'deliver': 'delivered', 'fail': 'failed', 'reschedule': 'rescheduled', 'reopen': 'reopened', 'close': 'closed', 'cancel': 'cancelled'})
    from app.shipping.application.return_service import ReturnService
    instrument(ReturnService, {'create': 'created', 'approve': 'approved', 'reject': 'rejected', 'receive': 'received', 'cancel': 'cancelled', 'open_delivery_return': 'updated'})


def _steps(db, tenant, shipment_id=None, return_id=None):
    """The shipping events kept before the record history (a shipment's include its returns')."""
    from app.shipping.infrastructure.models import ShipmentEvent
    query = select(ShipmentEvent).where(ShipmentEvent.organization_id == tenant.organization_id)
    query = query.where(ShipmentEvent.return_id == return_id) if return_id else query.where(ShipmentEvent.shipment_id == shipment_id)
    out = []
    for e in db.scalars(query):
        group, step = e.event_type.split('.', 1)
        out.append(dict(at=e.occurred_at, label=f"shipping.events.{step if group == 'shipment' else f'{group}_{step}'}",
                        values={'number': (e.payload or {}).get('return_no') or ''}, actor_id=e.actor_user_id, reason=e.reason))
    return out
