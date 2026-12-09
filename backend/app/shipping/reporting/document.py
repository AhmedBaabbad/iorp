from app.core.specifications import format_spec_value, thickness_value
from app.core.interfaces.customer_delivery import localized_customer_names
"""The delivery note (SHIP-001, SHIP-004), rendered by the reporting core with the company's external identity. Nothing is stored."""
from uuid import UUID
import json
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.db import Base
from app.core.reporting.contracts import CommonParams, ReportData, ReportDefinition, SectionDefinition
from app.core.reporting.registry import registry
from app.core.reporting.service import template_roots
from app.core.units import unit_label
from app.core.interfaces.reference_lists import names as list_names
from app.shipping.application.support import user_names
from app.shipping.domain import permissions as P
from app.shipping.domain import rules
from app.shipping.infrastructure.models import Shipment, ShipmentReturn

KEY = "shipping.delivery_note"
METHODS = {rules.PICKUP: ("استلام من المصنع", "Collection at the factory"), rules.FACTORY_DELIVERY: ("توصيل بسيارة المصنع", "Factory delivery"),
           rules.CARRIER: ("شركة شحن", "Carrier"), rules.CUSTOMER_PICKUP: ("استلام العميل", "Customer pickup")}


class DeliveryNoteParams(CommonParams):
    shipment_id: UUID


def _num(value):
    if value is None:
        return ""
    text = format(value.normalize(), "f")
    return text


def _product_name(line, catalog, lang):
    """The line's product in the note's language (SHIP-PR1b); a legacy line prints its typed description."""
    product = catalog.get(line.product_type) if line.product_type else None
    return (product.name(lang) if product else None) or line.description


def _other_spec(line, catalog, lang):
    """The specification beyond width and thickness (which have their own columns), as "Colour: Black · …"."""
    spec = line.spec_json or {}
    product = catalog.get(line.product_type) if line.product_type else None
    props = {p.key: p for p in product.properties} if product else {}
    columns = rules.dimension_keys(spec, {key: prop.unit for key, prop in props.items()})
    parts = []
    for key, value in spec.items():
        if key in columns or value in (None, ""):
            continue
        prop = props.get(key)
        label = (prop.name_ar if lang == "ar" else prop.name_en) if prop else key
        if prop and prop.kind == "choice":
            value = next(((o[1] if lang == "ar" else o[2]) for o in prop.options if o[0] == value), value)
        parts.append(f"{label}: {format_spec_value(value, prop.unit if prop else None, lang)}")
    return " · ".join(parts)


def build(db, tenant, params, selected) -> ReportData:
    from app.shipping.application.fulfilment import Fulfilment
    from app.shipping.application.trip_service import TripService

    ar = params.lang == "ar"
    tr = lambda a, e: a if ar else e  # noqa: E731
    s = db.scalar(select(Shipment).options(selectinload(Shipment.lines)).where(Shipment.id == params.shipment_id,
                                                                               Shipment.organization_id == tenant.organization_id))
    if s is None:
        raise HTTPException(404, "SHIPMENT_NOT_FOUND")
    orgs = Base.metadata.tables["foundation_organizations"].c
    zone = ZoneInfo(db.scalar(select(orgs.timezone).where(orgs.id == tenant.organization_id)) or "UTC")
    moment = lambda v: v.astimezone(zone).strftime("%d / %m / %Y  %H:%M") if v else ""  # noqa: E731
    names = user_names(db, tenant.organization_id, [s.created_by_user_id])
    customer_name = localized_customer_names(db, tenant.organization_id, [s.customer_id], params.lang).get(s.customer_id, s.customer_name)
    party = [(tr("العميل", "Customer"), customer_name), (tr("مرجع العميل / أمر الشراء", "Customer reference / PO"), s.customer_reference or "—"),
             (tr("المستلم", "Recipient"), s.consignee_name or customer_name), (tr("جوال المستلم", "Recipient phone"), s.consignee_phone or "—"),
             (tr("المدينة", "City"), list_names(db, tenant.organization_id, "city", [s.delivery_city], params.lang).get(s.delivery_city) or "—"), (tr("عنوان التسليم", "Delivery address"), s.delivery_address or "—")]
    method = rules.effective_method(s)
    transport_row = s.current_trip if s.current_trip and s.current_trip.status == "planning" else s
    if method == rules.CARRIER:
        transport = [(tr("شركة الشحن", "Carrier"), transport_row.carrier_name or "—"), (tr("رقم البوليصة / التتبع", "Waybill / tracking no."), transport_row.tracking_no or "—")]
    else:
        who = tr("المستلم من المصنع", "Collected by") if method in (rules.PICKUP, rules.CUSTOMER_PICKUP) else tr("السائق", "Driver")
        transport = [(who, transport_row.driver_name or "—"), (tr("الجوال", "Phone"), transport_row.driver_phone or "—"),
                     (tr("رقم اللوحة", "Vehicle plate"), transport_row.vehicle_plate or "—"), (tr("نوع المركبة", "Vehicle type"), list_names(db, tenant.organization_id, "vehicle_type", [s.vehicle_type], params.lang).get(s.vehicle_type) or "—")]
        if method in (rules.PICKUP, rules.CUSTOMER_PICKUP):
            transport.append((tr("رقم الهوية / الإقامة", "ID / Iqama no."), transport_row.driver_id_no or "—"))
        transport.append((tr("صفة السائق", "Driver affiliation"), tr("داخلي", "Internal") if s.driver_affiliation=="internal" else tr("خارجي", "External") if s.driver_affiliation=="external" else tr("غير محدد — سجل قديم", "Unclassified — legacy record")))
    transport.append((tr("وقت الخروج", "Left the factory"), moment(s.dispatched_at) or "—"))
    totals = rules.totals(s.lines)
    labels = json.loads((Path(__file__).parent / 'locales' / params.lang / 'shipping.json').read_text(encoding='utf-8'))
    unit = lambda code: unit_label(code, params.lang)  # noqa: E731
    weight = lambda value, code: dict(number=_num(value), unit=unit(code)) if value is not None else None  # noqa: E731
    from app.core.interfaces.product_catalog import products
    catalog = products(db, tenant.organization_id, [line.product_type for line in s.lines if line.product_type])
    batches = {row["order_id"]: row for row in Fulfilment(db, tenant).batches(s)}
    trip = TripService(db, tenant).summaries([s]).get(s.id)
    lines = [dict(no=line.line_no, description=_product_name(line, catalog, params.lang), spec=_other_spec(line, catalog, params.lang), width=_num(line.width_mm) or "—", thickness=format_spec_value(thickness_value(line.thickness_mm, line.thickness_max_mm)) or "—",
                  quantity=_num(line.quantity), unit=unit(line.unit), weight=weight(line.weight, line.weight_unit),
                  unit_net_weight=weight(line.unit_net_weight, line.weight_unit), legacy_production_order=line.production_order_no,
                  order_no=line.order_no, batch=batches.get(line.order_id, {}).get("batch"),
                  batch_total=batches.get(line.order_id, {}).get("total"),
                  delivered=_num(line.delivered_quantity) if s.status == rules.PARTIALLY_DELIVERED else None) for line in s.lines]
    returns = db.scalars(select(ShipmentReturn.return_no).where(ShipmentReturn.organization_id == tenant.organization_id,
                                                                ShipmentReturn.shipment_id == s.id).order_by(ShipmentReturn.created_at)).all()
    document = dict(
        number=s.shipment_no, date=s.shipment_date.strftime("%d / %m / %Y"), method=METHODS.get(method, ("", ""))[0 if ar else 1],
        party=party, transport=transport, lines=lines, notes=s.notes, status=s.status, trip=trip,
        quantities=" · ".join(f"{_num(q)} {unit(u)}" for u, q in totals["quantities"].items()),
        weight=weight(totals["weight_kg"], "kg"),
        labels=labels, gross_weight=weight(s.gross_weight_kg, 'kg') if s.gross_weight_kg is not None else None,
        packaging_weight=weight(s.packaging_weight_kg, 'kg'), other_weight=weight(s.other_weight_kg, 'kg'),
        prepared_by=names.get(s.created_by_user_id) or "", driver=s.driver_name if method != rules.CARRIER else s.carrier_name,
        received_by=s.received_by_name, received_at=moment(s.delivered_at), cancel_reason=s.cancel_reason, close_reason=s.close_reason,
        attempt=s.attempt, returns=" · ".join(returns))
    return ReportData(sections=[], orientation="portrait", subject=s.shipment_no, document=document)


def watermark(data, lang):
    status = data.document.get("status")
    if status == rules.DRAFT:
        return "مسودة" if lang == "ar" else "DRAFT"
    if status == rules.CANCELLED:
        return "ملغى" if lang == "ar" else "CANCELLED"
    if status == rules.NOT_DELIVERED:
        return "لم تُسلَّم" if lang == "ar" else "NOT DELIVERED"
    return ""


def register_delivery_note():
    if registry.get(KEY):
        return
    template_roots.append(Path(__file__).parent / "templates")
    registry.register(ReportDefinition(
        KEY, "shipping", "إشعار تسليم", "Delivery Note", DeliveryNoteParams, (SectionDefinition("document", "الإشعار", "Delivery note"),),
        P.SHIPMENTS_READ, build, "dn_body.html", watermark=watermark, filename_prefix="DN",
        # The corporate header and footer are the core's shared external variant (DOC-IDENTITY-001).
        layout_templates=("dn_document.html", "header.html", "footer.html"), listed=False, classification="external"))
