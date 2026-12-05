"""A commercial order created within a shipment's transaction."""
from typing import Protocol
from uuid import UUID
from sqlalchemy.orm import Session
from app.core.tenancy import TenantContext
from .sales_order_source import SalesLine, SalesOrder

CREATE_PERMISSION = "commercial:orders:create"
CONFIRM_PERMISSION = "commercial:orders:confirm"


class QuickSalesOrder(Protocol):
    def create(self, db: Session, tenant: TenantContext, customer_id: UUID, shipment_number: str,
               lines: tuple[SalesLine, ...]) -> SalesOrder | None: ...


provider: QuickSalesOrder | None = None


def register_quick_sales_order(implementation: QuickSalesOrder):
    global provider
    provider = implementation
