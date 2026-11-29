"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_record_history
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
