from app.commercial.api.schemas import CommercialOrderCreate, CommercialOrderItemCreate
from app.core.utils import utc_now
from .order_service import OrderService
from .sales_order_source import CommercialSalesOrderSource


class CommercialQuickSalesOrder:
    def create(self, db, tenant, customer_id, shipment_number, lines):
        data = CommercialOrderCreate(order_date=utc_now(), customer_reference=shipment_number, items=[
            CommercialOrderItemCreate(line_no=line.line_no, product_type=line.product_type,
                                      requested_spec_json=line.properties, quantity=line.quantity, unit=line.unit)
            for line in lines
        ])
        order = OrderService(db).create_order(tenant, customer_id, data, shipment_number=shipment_number)
        return CommercialSalesOrderSource.snapshot(order) if order else None
