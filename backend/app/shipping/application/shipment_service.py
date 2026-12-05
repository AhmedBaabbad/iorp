"""Shipments (SHIP-001, SHIP-004): the single writer of a delivery note, its lines and its lifecycle.

draft ─ready→ ready ─dispatch→ dispatched ─deliver→ delivered | partially_delivered; ─fail→ returned ─reschedule→ ready
(attempt 2 …) or ─close→ not_delivered; a pickup is delivered from ready; draft and ready (first attempt) can be
cancelled with a reason. What does not reach the customer opens a delivery return (ReturnService). Every step writes
a shipment event (history and notification outbox) and the activity log.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.pagination import newest_first, paginate
from app.core.units import to_kilograms
from app.core.utils import utc_now
from app.core.interfaces.reference_lists import unknown_list_values
from app.core.interfaces import quick_sales_order
from app.core.interfaces.sales_order_source import SalesLine
from app.shipping.domain import permissions as P
from app.shipping.domain import returns as R
from app.shipping.domain import rules
from app.shipping.domain.rules import ShippingError
from app.shipping.infrastructure.models import Shipment, ShipmentLine, ShipmentReturn
from .return_service import ReturnService, available, taken_back
from .fulfilment import Fulfilment
from .support import (CustomerReads, attachments, history, log_activity, next_number, record, settings,
                      user_names)

HEADER = ("note_type", "driver_id", "vehicle_id", "carrier_id", "driver_affiliation", "customer_contact_id", "delivery_site_id", "delivery_method", "shipment_date", "customer_reference", "consignee_name", "consignee_email", "notify_consignee",
          "delivery_address", "delivery_country", "delivery_city", "location_url", "driver_name", "driver_id_no", "vehicle_plate", "vehicle_type",
          "carrier_name", "tracking_no", "notes")
PHONES = ("consignee_phone", "driver_phone")
# What a rescheduled note may change: who carries it, and when (never its customer or its lines).
TRANSPORT = ("driver_id", "vehicle_id", "carrier_id", "driver_affiliation", "delivery_method", "shipment_date", "driver_name", "driver_phone", "driver_id_no", "vehicle_plate", "vehicle_type",
             "carrier_name", "tracking_no")
DESTINATION = {"address": "delivery_address", "country": "delivery_country", "city": "delivery_city", "location_url": "location_url"}
RECIPIENT = {"name": "consignee_name", "phone": "consignee_phone", "email": "consignee_email"}
LINE_FIELDS = ("description", "product_type", "spec_json", "width_mm", "thickness_mm", "thickness_max_mm", "quantity", "unit", "unit_net_weight", "weight_unit", "order_item_id")


def _kg(value, unit):
    return to_kilograms(value, unit).quantize(Decimal("0.001")) if value is not None else None


class ShipmentService:
    def __init__(self, db, tenant):
        self.db, self.tenant, self.org = db, tenant, tenant.organization_id
        self.customers = CustomerReads(db, self.org)
        self.fulfilment = Fulfilment(db, tenant)
        self.returns = ReturnService(db, tenant)

    # ── reads ───────────────────────────────────────────────────────────────────────────────────
    def _get(self, shipment_id, lock=False) -> Shipment:
        query = select(Shipment).options(selectinload(Shipment.lines)).where(Shipment.id == shipment_id, Shipment.organization_id == self.org)
        shipment = self.db.scalar(query.with_for_update() if lock else query)
        if shipment is None:
            raise ShippingError("SHIPMENT_NOT_FOUND", 404)
        return shipment

    def get(self, shipment_id) -> Shipment:
        return self._get(shipment_id)

    def list(self, status=None, method=None, customer_id=None, date_from=None, date_to=None, search=None, limit=500, *, page=None):
        query = select(Shipment).options(selectinload(Shipment.lines)).where(Shipment.organization_id == self.org)
        for column, value in ((Shipment.status, status), (Shipment.delivery_method, method), (Shipment.customer_id, customer_id)):
            if value:
                query = query.where(column == value)
        if date_from:
            query = query.where(Shipment.shipment_date >= date_from)
        if date_to:
            query = query.where(Shipment.shipment_date <= date_to)
        if search:
            query = query.where(Shipment.shipment_no.icontains(search, autoescape=True) | Shipment.customer_name.icontains(search, autoescape=True)
                                | Shipment.customer_reference.icontains(search, autoescape=True) | Shipment.vehicle_plate.icontains(search, autoescape=True))
        query = query.order_by(*newest_first(Shipment, Shipment.shipment_date, page.sort if page is not None else "newest"))
        if page is not None:
            return paginate(self.db, query, page)
        return list(self.db.scalars(query.limit(limit)))

    def _returns_of(self, shipments) -> dict:
        ids = [s.id for s in shipments]
        found = list(self.db.scalars(select(ShipmentReturn).options(selectinload(ShipmentReturn.lines))
                                     .where(ShipmentReturn.organization_id == self.org, ShipmentReturn.shipment_id.in_(ids))
                                     .order_by(ShipmentReturn.created_at))) if ids else []
        out: dict = {i: [] for i in ids}
        for r in found:
            out[r.shipment_id].append(r)
        return out

    @staticmethod
    def _back_at_factory(returns) -> bool:
        """No delivery return still on its way back."""
        return not any(r.kind == R.DELIVERY and r.status == R.APPROVED for r in returns)

    def views(self, shipments, can, detail=False) -> list[dict]:
        names = user_names(self.db, self.org, [u for s in shipments for u in (s.created_by_user_id, s.dispatched_by_user_id, s.delivered_recorded_by_user_id)])
        returns_by = self._returns_of(shipments)
        tolerance = settings(self.db, self.org).weight_tolerance_pct if detail else None
        out = []
        for s in shipments:
            totals, returns = rules.totals(s.lines), returns_by[s.id]
            left = available(s, returns)
            view = dict(created_by_name=names.get(s.created_by_user_id), dispatched_by_name=names.get(s.dispatched_by_user_id),
                        delivered_recorded_by_name=names.get(s.delivered_recorded_by_user_id),
                        quantities=[dict(unit=u, quantity=q) for u, q in totals["quantities"].items()], weight_total_kg=totals["weight_kg"],
                        packaging_weight_kg=rules.packaging_weight(s.gross_weight_kg, totals["weight_kg"]),
                        missing_details=rules.method_gaps(s) + rules.destination_gaps(s) if s.status == rules.DRAFT else [],
                        open_returns=sum(1 for r in returns if r.status in R.OPEN),
                        actions=rules.actions(s.status, s.delivery_method, lambda a: can(P.SHIPMENT_ACTIONS[a]), s.attempt,
                                              self._back_at_factory(returns), any(q > 0 for q in left.values())))
            if detail:
                back = taken_back(returns)
                sources = self.fulfilment.sources({line.order_item_id for line in s.lines if line.order_item_id})
                for line in s.lines:
                    source = sources.get(line.order_item_id)
                    line.order_line_no = source[1].line_no if source else None
                view.update(batches=self.fulfilment.batches(s), history=history(self.db, self.org, shipment_id=s.id), attachments=attachments(self.db, self.org, shipment_id=s.id),
                            returns=[dict(id=r.id, return_no=r.return_no, kind=r.kind, status=r.status, reason=r.reason, attempt=r.attempt,
                                          requested_at=r.requested_at) for r in returns],
                            line_returns={str(line.id): dict(returned=back.get(line.id, Decimal("0")), returnable=left.get(line.id, Decimal("0")))
                                          for line in s.lines},
                            weight_check=rules.weight_check(s.gross_weight_kg, s.gate_weight_kg, s.received_weight_kg, tolerance))
            out.append(view)
        return out

    def customer_options(self, text=""):
        return self.customers.search(text)

    # ── writes ──────────────────────────────────────────────────────────────────────────────────
    def _apply(self, shipment, values: dict, fields=HEADER):
        if "gross_weight" in values:
            shipment.gross_weight_kg = _kg(values["gross_weight"], values.get("gross_weight_unit", "kg"))
        from app.core.interfaces.transport_directory import apply_transport
        values = apply_transport(self.db, self.org, shipment, values)
        site_cities = self._delivery_selection(shipment, values)
        if values.get("location_url"):
            from app.core.location_fields import https_location
            try:
                https_location(values["location_url"])
            except ValueError as exc:
                raise ShippingError("LOCATION_URL_INVALID", 422) from exc
        if "customer_id" in values:
            shipment.customer_id = None
            if values["customer_id"]:
                customer = self.customers.get(values["customer_id"])
                shipment.customer_id = customer["id"]
                if not (values.get("customer_name") or "").strip():
                    values["customer_name"] = customer["name"]
        # MD-002: the delivery city is one of the organization's cities; the stored one, or a saved site's, may stay.
        if values.get("delivery_city") and unknown_list_values(self.db, self.org, "city", [values["delivery_city"]],
                                                               [shipment.delivery_city, *site_cities]):
            raise ShippingError("LIST_VALUE_UNKNOWN", 400, field="delivery_city", value=values["delivery_city"])
        if values.get("customer_name") is not None:
            shipment.customer_name = values["customer_name"].strip()
        for field in fields:
            if field in values and field not in PHONES and not (field in ("notify_consignee", "delivery_method", "shipment_date") and values[field] is None):
                setattr(shipment, field, values[field])
        for field in PHONES:
            if field in values:
                setattr(shipment, field, rules.normalize_phone(values[field]))
        if shipment.delivery_method == rules.CARRIER:
            shipment.driver_name = shipment.driver_phone = shipment.driver_id_no = None
            shipment.driver_id = shipment.driver_affiliation = None
        else:
            shipment.carrier_name = shipment.tracking_no = shipment.carrier_id = None

    def _write_lines(self, shipment, lines, can_override=False):
        previous = {line.id: line for line in shipment.lines}
        sources = self.fulfilment.sources({data.order_item_id for data in lines if data.order_item_id})
        calculated = []
        seen = set()
        for number, data in enumerate(lines, 1):
            if data.id is not None and (data.id not in previous or data.id in seen):
                raise ShippingError("LINE_NOT_FOUND", 400)
            seen.add(data.id)
            if data.order_item_id:
                if shipment.note_type != "sale":
                    raise ShippingError("NOTE_TYPE_NO_ORDER", 400)
                if data.order_item_id not in sources:
                    raise ShippingError("ORDER_ITEM_NOT_FOUND", 404, line=number)
                order, item = sources[data.order_item_id]
                self.fulfilment.validate_link(shipment, order)
                if data.unit != item.unit:
                    raise ShippingError("LINE_UNIT_MISMATCH", 400, line=number)
                data.product_type, data.spec_json = item.product_type, item.properties
                data.width_mm = data.thickness_mm = data.thickness_max_mm = None
            calculated.append(rules.line_weight(data, previous.get(data.id)))
        self._describe_lines(lines, previous.values())
        for old in list(shipment.lines):
            if old.id in seen:
                # Move retained line numbers out of the way while applying the submitted order.
                old.line_no = -old.line_no
            else:
                shipment.lines.remove(old)
        self.db.flush()
        for number, data in enumerate(lines, 1):
            line = previous.get(data.id)
            if line is None:
                line = ShipmentLine()
                shipment.lines.append(line)
            line.line_no = number
            for field in LINE_FIELDS:
                setattr(line, field, getattr(data, field))
            line.weight, line.weight_unit = calculated[number - 1]
            if line.order_item_id:
                order, _ = sources[line.order_item_id]
                line.order_id, line.order_no = order.id, order.number
            else:
                line.order_id = line.order_no = None
            rules.assert_line(line)
        shipment.lines.sort(key=lambda line: line.line_no)
        if any(data.override_reason for data in lines):
            if not can_override:
                raise ShippingError("OVERRIDE_FORBIDDEN", 403)
            self.db.flush()
            self.fulfilment.check(shipment, {line.id: data.override_reason for line, data in zip(shipment.lines, lines)},
                                  can_override=True, enforce=False)

    def _describe_lines(self, lines, previous):
        """SHIP-PR1b: a line names a product from master data (its key) and that product's specification; its
        description is then the product's name as written at save time, and width/thickness come from the
        specification. A legacy line without a product keeps its typed description."""
        from app.core.interfaces.product_catalog import ProductSpecificationError, products, unknown_product_types, validate_specification_values
        manual = [data for data in lines if not data.order_item_id]
        unknown = unknown_product_types(self.db, self.org, [d.product_type for d in manual if d.product_type],
                                        [line.product_type for line in previous if line.product_type])
        if unknown:
            raise ShippingError("PRODUCT_UNKNOWN", 400, value=unknown[0])
        try:
            validate_specification_values(self.db, self.org, manual, spec_attr="spec_json")
        except ProductSpecificationError as exc:
            raise ShippingError(exc.code, 400, field=exc.property_key) from None
        known = products(self.db, self.org, [d.product_type for d in lines if d.product_type])
        for number, data in enumerate(lines, 1):
            if data.product_type:
                product = known.get(data.product_type)
                if product is None:  # an organization without a catalogue writes the product as text
                    data.description = data.product_type
                else:
                    name = product.name_ar if product.name_ar == product.name_en else f"{product.name_ar} / {product.name_en}"
                    data.description = name[:255]
                units = {p.key: p.unit for p in product.properties} if product else {}
                width, low, high = rules.spec_dimensions(data.spec_json or {}, units)
                if width is not None or low is not None:
                    data.width_mm, data.thickness_mm, data.thickness_max_mm = width, low, high
            elif not (data.description or "").strip():
                raise ShippingError("LINE_PRODUCT_REQUIRED", 400, line=number)
            if not data.order_item_id:
                data.spec_json = data.spec_json or None

    def _delivery_selection(self, shipment, values) -> list:
        """The recipient and the destination are the shipment's own copy (SHIP-PR1).

        A saved site or contact of the customer fills them when it is chosen, but only the fields not given in the
        same request: what is typed for this shipment wins and never changes the saved record. A new customer brings
        its default site and contact (nothing else of the customer is copied: the destination is often elsewhere);
        an unregistered customer has none. A pickup keeps its declared destination too (SHIP-PR1b). Returns the cities
        taken from a site.
        """
        from app.core.interfaces.customer_delivery import directory
        customer_id = values.get("customer_id", shipment.customer_id)
        changed = "customer_id" in values and customer_id != shipment.customer_id
        contact_chosen = "customer_contact_id" in values  # given in this request (even as none): a site does not replace it
        for key, kind in (("customer_contact_id", "contacts"), ("delivery_site_id", "sites")):
            if not customer_id:
                values[key] = None
            elif changed and key not in values:
                default = directory().default(self.db, self.org, customer_id, kind)
                values[key] = default["id"] if default else None
        cities = []
        for key, kind, mapping in (("delivery_site_id", "sites", DESTINATION), ("customer_contact_id", "contacts", RECIPIENT)):
            selected, previous = values.get(key, getattr(shipment, key)), getattr(shipment, key)
            if selected and (selected != previous or changed):
                source = directory().resolve(self.db, self.org, customer_id, kind, selected)
                for field, target in mapping.items():
                    if target not in values:
                        values[target] = source[field]
                        if target == "consignee_phone":
                            try:  # a saved phone in an old format is simply not copied (a typed one is still checked)
                                values[target] = rules.normalize_phone(values[target])
                            except ShippingError:
                                values[target] = None
                if kind == "sites":
                    cities.append(source["city"])
                    if source.get("contact_id") and not contact_chosen and not values.get("customer_contact_id", shipment.customer_contact_id):
                        values["customer_contact_id"] = source["contact_id"]
            elif changed and not selected:
                for target in mapping.values():
                    values.setdefault(target, None)  # the previous customer's recipient or destination does not stay
        return cities

    def create(self, data, *, can_override=False) -> Shipment:
        values = data.model_dump(exclude={"lines"},exclude_unset=True)
        if not values.get("customer_id") and not (values.get("customer_name") or "").strip():
            raise ShippingError("CUSTOMER_REQUIRED", 400)
        shipment = Shipment(organization_id=self.org, shipment_no=next_number(self.db, self.org), status=rules.DRAFT, attempt=1,
                            delivery_method=data.delivery_method, shipment_date=data.shipment_date, customer_name="",
                            created_by_user_id=self.tenant.user_id)
        self._apply(shipment, values)
        self.db.add(shipment)
        self.db.flush()
        self._write_lines(shipment, data.lines, can_override)
        rules.assert_gross(shipment.gross_weight_kg, rules.totals(shipment.lines)["weight_kg"])
        record(self.db, shipment, "shipment.created", None, rules.DRAFT, self.tenant.user_id)
        self.db.commit()
        log_activity(self.db, self.org, self.tenant.user_id, "shipment.created", shipment.id, shipment.shipment_no)
        return self._get(shipment.id)

    def update(self, shipment_id, data, *, can_override=False) -> Shipment:
        shipment = self._get(shipment_id, lock=True)
        rules.assert_editable(shipment.status)
        values = data.model_dump(exclude_unset=True, exclude={"lines"})
        if any(line.order_item_id for line in shipment.lines):
            if "customer_id" in values and values["customer_id"] != shipment.customer_id:
                raise ShippingError("ORDER_CUSTOMER_MISMATCH", 400)
            if values.get("note_type", shipment.note_type) != "sale" and (
                data.lines is None or any(line.order_item_id for line in data.lines)
            ):
                raise ShippingError("NOTE_TYPE_NO_ORDER", 400)
        if "customer_name" in values and not (values["customer_name"] or "").strip() and not (values.get("customer_id") or shipment.customer_id):
            raise ShippingError("CUSTOMER_REQUIRED", 400)
        self._apply(shipment, values)
        if data.lines is not None:
            self._write_lines(shipment, data.lines, can_override)
        rules.assert_gross(shipment.gross_weight_kg, rules.totals(shipment.lines)["weight_kg"])
        self.db.commit()
        return self._get(shipment.id)

    def _move(self, shipment, to_status, event, reason=None, before=None):
        before = before or shipment.status
        shipment.status = to_status
        record(self.db, shipment, event, before, to_status, self.tenant.user_id, reason)
        self.db.commit()
        log_activity(self.db, self.org, self.tenant.user_id, event, shipment.id, shipment.shipment_no)
        return self._get(shipment.id)

    def ready(self, shipment_id, reasons=None, *, can_override=False) -> Shipment:
        shipment = self._get(shipment_id, lock=True)
        rules.assert_ready(shipment, len(shipment.lines))
        self.fulfilment.check(shipment, reasons, can_override=can_override, require_link=True)
        shipment.ready_at = utc_now()
        return self._move(shipment, rules.READY, "shipment.ready")

    def quick_order(self, shipment_id, line_ids):
        shipment = self._get(shipment_id, lock=True)
        rules.assert_editable(shipment.status)
        if not self.fulfilment.policy().allow_quick_order:
            raise ShippingError("QUICK_ORDER_DISABLED", 400)
        if shipment.note_type != "sale":
            raise ShippingError("NOTE_TYPE_NO_ORDER", 400)
        if shipment.customer_id is None:
            raise ShippingError("CUSTOMER_REQUIRED", 400)
        selected = [line for line in shipment.lines if line.id in line_ids]
        if len(selected) != len(line_ids) or any(line.order_item_id for line in selected):
            raise ShippingError("LINE_NOT_FOUND", 400)
        offending = [line.line_no for line in selected if line.quantity != line.quantity.quantize(Decimal("0.01"))]
        if offending:
            raise ShippingError("QUICK_ORDER_PRECISION", 400, line_numbers=offending)
        if any(not line.product_type for line in selected):
            raise ShippingError("LINE_PRODUCT_REQUIRED", 400)
        lines = tuple(SalesLine(line.id, number, line.product_type, line.spec_json, line.quantity, line.unit)
                      for number, line in enumerate(selected, 1))
        try:
            order = quick_sales_order.provider.create(self.db, self.tenant, shipment.customer_id, shipment.shipment_no, lines)
        except ValueError as exc:
            raise ShippingError("QUICK_ORDER_INVALID", 400) from exc
        if order is None:
            raise ShippingError("CUSTOMER_NOT_FOUND", 404)
        for line, item in zip(selected, order.lines, strict=True):
            line.order_item_id, line.order_id, line.order_no = item.id, order.id, order.number
        return self._move(shipment, shipment.status, "shipment.quick_order", order.number)

    def reopen(self, shipment_id) -> Shipment:
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_reopen(shipment.status, shipment.attempt)
        shipment.ready_at = None
        return self._move(shipment, rules.DRAFT, "shipment.reopened")

    def dispatch(self, shipment_id, data=None, *, can_override=False) -> Shipment:
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_dispatch(shipment.status, shipment.delivery_method)
        self.fulfilment.check(shipment, data.overrides if data else None, can_override=can_override)
        shipment.dispatched_at, shipment.dispatched_by_user_id = utc_now(), self.tenant.user_id
        shipment.gate_weight_kg = _kg(data.gate_weight, data.gate_weight_unit) if data is not None else None
        return self._move(shipment, rules.DISPATCHED, "shipment.dispatched")

    def deliver(self, shipment_id, data) -> Shipment:
        """Received in full, or in part: the refused part rides back with the driver as a delivery return."""
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_deliver(shipment.status, shipment.delivery_method, data.received_by_name)
        if shipment.status == rules.READY:
            self.fulfilment.check(shipment)
        refused = rules.split_delivery(shipment.lines, {item.line_id: item.delivered_quantity for item in data.lines}, shipment.delivery_method)
        if refused:
            if not data.refusal_reason:
                raise ShippingError("REFUSAL_REASON_REQUIRED", 400)
            self.returns.open_delivery_return(shipment, data.refusal_reason or "", data.refusal_details, refused)
        short = dict((line.id, quantity) for line, quantity in refused)
        for line in shipment.lines:
            line.delivered_quantity = line.quantity - short.get(line.id, Decimal("0"))
        shipment.delivered_at = data.received_at or utc_now()
        shipment.received_by_name, shipment.delivery_notes = data.received_by_name.strip(), data.delivery_notes
        shipment.received_weight_kg = _kg(data.received_weight, data.received_weight_unit)
        shipment.delivered_recorded_by_user_id = self.tenant.user_id
        if shipment.delivery_method == rules.PICKUP:
            shipment.dispatched_at = shipment.delivered_at  # collected at the gate: it left when it was received
        return self._move(shipment, rules.PARTIALLY_DELIVERED if refused else rules.DELIVERED,
                          "shipment.partially_delivered" if refused else "shipment.delivered")

    def fail(self, shipment_id, data) -> Shipment:
        """Not received: the whole load comes back to the factory under a delivery return."""
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_fail(shipment.status, data.reason)
        R.assert_reason(R.DELIVERY, data.reason, data.details)
        self.returns.open_delivery_return(shipment, data.reason, data.details, [(line, line.quantity) for line in shipment.lines])
        shipment.failed_at = utc_now()
        return self._move(shipment, rules.RETURNED, "shipment.returned", (data.details or "").strip() or data.reason)

    def reschedule(self, shipment_id, data) -> Shipment:
        """The same note sets out again (attempt n + 1), possibly with another driver, vehicle, carrier or date."""
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_reschedule(shipment.status, self._back_at_factory(self.returns.for_shipment(shipment.id)))
        self._apply(shipment, data.model_dump(exclude_unset=True), TRANSPORT)
        missing = rules.method_gaps(shipment)
        if missing:
            raise ShippingError("METHOD_DETAILS_REQUIRED", 400, fields=",".join(missing))
        shipment.attempt += 1
        shipment.ready_at, shipment.dispatched_at, shipment.dispatched_by_user_id, shipment.gate_weight_kg = utc_now(), None, None, None
        return self._move(shipment, rules.READY, "shipment.rescheduled")

    def close(self, shipment_id, reason) -> Shipment:
        """Not delivered after all: the goods stay at the factory, the note is closed."""
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_close(shipment.status, shipment.attempt, self._back_at_factory(self.returns.for_shipment(shipment.id)), reason)
        shipment.close_reason = reason.strip()
        return self._move(shipment, rules.NOT_DELIVERED, "shipment.closed", shipment.close_reason)

    def cancel(self, shipment_id, reason) -> Shipment:
        shipment = self._get(shipment_id, lock=True)
        rules.assert_can_cancel(shipment.status, reason, shipment.attempt)
        shipment.cancel_reason = reason.strip()
        return self._move(shipment, rules.CANCELLED, "shipment.cancelled", reason.strip())

    # ── settings ────────────────────────────────────────────────────────────────────────────────
    def settings(self):
        current = settings(self.db, self.org)
        self.db.commit()
        return current

    def update_settings(self, data):
        current = settings(self.db, self.org)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(current, field, value)
        self.db.commit()
        return current
