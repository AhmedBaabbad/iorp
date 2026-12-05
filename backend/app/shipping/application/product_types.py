"""The product types shipping stores (MD-001, SHIP-PR1b): the product of a delivery note line. Registered at the
composition root so master data can show and map legacy values without touching this table itself."""
from sqlalchemy import select

from app.core.interfaces.product_types import holder_for
from app.shipping.infrastructure.models import Shipment, ShipmentLine

HOLDER = holder_for("shipping", (
    (ShipmentLine, ShipmentLine.product_type,
     lambda org: ShipmentLine.shipment_id.in_(select(Shipment.id).where(Shipment.organization_id == org))),
))
