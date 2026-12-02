"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_earlier_steps, register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.procurement.infrastructure.models import GoodsReceipt, GoodsReceiptLine, Material, PurchaseOrder, PurchaseOrderLine, Supplier


def register_rest():
    register_record_history('supplier', 'procurement:suppliers:read', lambda db, tenant, identity, model=Supplier: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Supplier, 'supplier')
    register_record_history('material', 'procurement:materials:read', lambda db, tenant, identity, model=Material: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Material, 'material')
    register_record_history('purchase_order', 'procurement:purchase_orders:read', lambda db, tenant, identity, model=PurchaseOrder: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(PurchaseOrder, 'purchase_order')
    register_record_history('goods_receipt', 'procurement:receipts:read', lambda db, tenant, identity, model=GoodsReceipt: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(GoodsReceipt, 'goods_receipt')
    register_earlier_steps('purchase_order', lambda db, tenant, identity: _steps(db, tenant, 'purchase_order', identity, 'procurement.orders.events'))
    register_earlier_steps('goods_receipt', lambda db, tenant, identity: _steps(db, tenant, 'receipt', identity, 'procurement.events'))
    register_earlier_steps('supplier', lambda db, tenant, identity: _steps(db, tenant, 'supplier', identity, 'procurement.events'))
    register_model(PurchaseOrderLine, 'purchase_order', parent=lambda row, db: parent_record(db, row, PurchaseOrder, 'order_id'))
    register_model(GoodsReceiptLine, 'goods_receipt', parent=lambda row, db: parent_record(db, row, GoodsReceipt, 'receipt_id'))
    from app.procurement.application.services import SupplierService
    instrument(SupplierService, {'create': 'created', 'update': 'updated', 'set_status': 'status_changed'})
    from app.procurement.application.services import MaterialService
    instrument(MaterialService, {'create': 'created', 'update': 'updated'})
    from app.procurement.application.purchase_order_service import PurchaseOrderService
    instrument(PurchaseOrderService, {'create': 'created', 'update': 'updated', 'approve': 'approved', 'send': 'sent', 'close': 'closed', 'cancel': 'cancelled', 'refresh_received': 'updated'})
    from app.procurement.application.services import ReceiptService
    instrument(ReceiptService, {'create': 'created', 'update': 'updated', 'receive': 'received', 'cancel': 'cancelled'})


def _steps(db, tenant, kind, identity, words):
    """The procurement events kept before the record history."""
    from app.procurement.infrastructure.models import ProcurementEvent
    rows = db.scalars(select(ProcurementEvent).where(ProcurementEvent.organization_id == tenant.organization_id,
                                                     ProcurementEvent.entity_type == kind, ProcurementEvent.entity_id == identity))
    return [dict(at=e.occurred_at, label=f'{words}.{e.action}', actor_id=e.actor_user_id, reason=e.reason,
                 from_status=e.from_status, to_status=e.to_status) for e in rows]
