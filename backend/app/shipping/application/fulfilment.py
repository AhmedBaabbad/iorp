"""Tenant-scoped quantity accounting for linked sales orders."""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.interfaces import audit_trail, sales_order_source
from app.core.interfaces.record_history import record_event
from app.core.utils import utc_now
from app.shipping.domain import returns as R, rules
from app.shipping.infrastructure.models import (
    FulfilmentOverride, OrderItemClosure, ShippingPolicy, Shipment, ShipmentLine, ShipmentReturn, ShipmentReturnLine,
)
from .support import record


SHIPPABLE = {"confirmed", "converted_to_production"}
PLANNED = {rules.DRAFT, rules.READY}
LEFT = {rules.DISPATCHED, rules.DELIVERED, rules.PARTIALLY_DELIVERED, rules.RETURNED, rules.NOT_DELIVERED}
ZERO = Decimal(0)


class Fulfilment:
    def __init__(self, db, tenant):
        self.db, self.tenant, self.org = db, tenant, tenant.organization_id

    def policy(self):
        return self.db.get(ShippingPolicy, self.org) or ShippingPolicy(
            require_sales_order=True, over_tolerance_pct=Decimal(5), under_tolerance_pct=Decimal(5),
            over_action="warn", allow_quick_order=True,
        )

    def update_policy(self, data):
        # Initialize the policy at most once, then lock it before taking the audit snapshot.
        insert = postgres_insert if self.db.get_bind().dialect.name == "postgresql" else sqlite_insert
        self.db.execute(insert(ShippingPolicy).values(organization_id=self.org, updated_by_user_id=self.tenant.user_id)
                        .on_conflict_do_nothing(index_elements=[ShippingPolicy.organization_id]))
        policy = self.db.scalar(select(ShippingPolicy).where(ShippingPolicy.organization_id == self.org).with_for_update()
                                .execution_options(populate_existing=True))
        values = data.model_dump()
        before = {name: getattr(policy, name) for name in values}
        for name, value in values.items():
            setattr(policy, name, value)
        policy.updated_by_user_id, policy.updated_at = self.tenant.user_id, utc_now()
        audit_trail.record(self.db, self.org, "shipping_policy.updated", "shipping_policy", self.org,
                           actor_id=self.tenant.user_id, details={
                               "before": {key: str(value) if isinstance(value, Decimal) else value for key, value in before.items()},
                               "after": data.model_dump(mode="json"),
                           })
        self.db.commit()
        return policy

    def order(self, order_id, *, lock=False):
        order = sales_order_source.source.get(self.db, self.org, order_id, lock=lock)
        if order is None:
            raise rules.ShippingError("ORDER_NOT_FOUND", 404)
        return order

    def sources(self, item_ids):
        orders = sales_order_source.source.for_items(self.db, self.org, item_ids) if item_ids else []
        return {item.id: (order, item) for order in orders for item in order.lines}

    def validate_link(self, shipment, order):
        if shipment.note_type != "sale":
            raise rules.ShippingError("NOTE_TYPE_NO_ORDER", 400)
        if shipment.customer_id != order.customer_id:
            raise rules.ShippingError("ORDER_CUSTOMER_MISMATCH", 400)
        if order.status not in SHIPPABLE:
            raise rules.ShippingError("ORDER_NOT_SHIPPABLE", 400)

    def _rows(self, order_ids):
        return list(self.db.execute(select(Shipment, ShipmentLine).join(ShipmentLine).where(
            Shipment.organization_id == self.org, Shipment.note_type == "sale",
            Shipment.status.in_(PLANNED | LEFT), ShipmentLine.order_id.in_(order_ids),
        )))

    def _returned(self, line_ids):
        amounts = defaultdict(lambda: ZERO)
        if line_ids:
            returns = self.db.execute(select(ShipmentReturn.status, ShipmentReturnLine).join(ShipmentReturnLine).where(
                ShipmentReturn.organization_id == self.org, ShipmentReturn.status.in_((R.APPROVED, R.RECEIVED)),
                ShipmentReturnLine.shipment_line_id.in_(line_ids),
            ))
            for status, line in returns:
                amount = line.received_quantity if status == R.RECEIVED else line.quantity
                amounts[line.shipment_line_id] += amount or ZERO
        return amounts

    @staticmethod
    def _batches(rows):
        dispatched = {s.id: s for s, _ in rows if s.status in LEFT and s.dispatched_at is not None}
        return {s.id: rank for rank, s in enumerate(
            sorted(dispatched.values(), key=lambda s: (s.dispatched_at, s.id)), 1
        )}

    def batches(self, shipment):
        order_numbers = {line.order_id: line.order_no for line in shipment.lines if line.order_id}
        if not order_numbers:
            return []
        rows_by_order = self._rows_by_order(order_numbers)
        result = []
        for order_id, number in order_numbers.items():
            rows = rows_by_order[order_id]
            total = len({note.id for note, _ in rows})
            if total and shipment.status in PLANNED | LEFT:
                result.append(dict(order_id=order_id, order_no=number, batch=self._batches(rows).get(shipment.id), total=total))
        return result

    def _closures(self, item_ids):
        return {row.order_item_id: row for row in self.db.scalars(select(OrderItemClosure).where(
            OrderItemClosure.organization_id == self.org, OrderItemClosure.order_item_id.in_(item_ids),
            OrderItemClosure.reopened_at.is_(None),
        ))}

    def _rows_by_order(self, order_ids):
        grouped = defaultdict(list)
        for shipment, line in self._rows(order_ids):
            grouped[line.order_id].append((shipment, line))
        return grouped

    def _view(self, order, rows, back, closures, under):
        planned, shipped = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
        for shipment, line in rows:
            if shipment.status in PLANNED:
                planned[line.order_item_id] += line.quantity
            else:
                shipped[line.order_item_id] += line.quantity - back[line.id]
        batches = self._batches(rows)
        items = []
        for item in order.lines:
            remaining = item.quantity - shipped[item.id]
            status = "complete" if remaining <= 0 else "complete_within_tolerance" if remaining <= item.quantity * under / 100 else "open"
            closure = closures.get(item.id)
            if closure:
                status = "closed_short"
            items.append(dict(id=item.id, line_no=item.line_no, product_type=item.product_type, spec_json=item.properties,
                              unit=item.unit, ordered=str(item.quantity), planned=str(planned[item.id]), shipped=str(shipped[item.id]),
                              remaining=str(remaining), status=status, closure_reason=closure.reason if closure else None))
        from .trip_service import TripService

        notes = {s.id: s for s, _ in rows}
        trip_service = TripService(self.db, self.tenant)
        trips = trip_service.summaries(notes.values())
        trip_count, shared_trip_count = trip_service.order_trip_counts(notes)
        shipments = [dict(id=s.id, number=s.shipment_no, status=s.status, batch=batches.get(s.id),
                          total=len(notes), trip=trips.get(s.id)) for s in notes.values()]
        return dict(id=order.id, number=order.number, items=items, shipments=shipments,
                    batch_count=len(notes), trip_count=trip_count, shared_trip_count=shared_trip_count)

    def view(self, order):
        return self.views([order])[0]

    def views(self, orders):
        if not orders:
            return []
        grouped = self._rows_by_order([order.id for order in orders])
        back = self._returned([line.id for rows in grouped.values() for shipment, line in rows if shipment.status in LEFT])
        closures = self._closures([item.id for order in orders for item in order.lines])
        under = self.policy().under_tolerance_pct
        return [self._view(order, grouped[order.id], back, closures, under) for order in orders]

    def orders_for_customer(self, customer_id):
        return self.views(sales_order_source.source.list_for_shipping(self.db, self.org, customer_id))

    def close_item(self, order_id, item_id, reason=None):
        order = self.order(order_id, lock=True)
        item = next((item for item in self.view(order)["items"] if item["id"] == item_id), None)
        if item is None:
            raise rules.ShippingError("ORDER_ITEM_NOT_FOUND", 404)
        if reason is not None:
            if item["status"] != "open":
                raise rules.ShippingError("ORDER_ITEM_NOT_OPEN", 400)
            self.db.add(OrderItemClosure(organization_id=self.org, order_item_id=item_id, reason=reason, closed_by=self.tenant.user_id))
            action = "sales_order_item.closed_short"
        else:
            closure = self._closures([item_id]).get(item_id)
            if closure is None:
                raise rules.ShippingError("ORDER_ITEM_NOT_CLOSED", 400)
            closure.reopened_by, closure.reopened_at = self.tenant.user_id, utc_now()
            action = "sales_order_item.reopened"
        audit_trail.record(self.db, self.org, action, "sales_order_item", item_id, order.number, self.tenant.user_id,
                           {"order_id": str(order_id), "reason": reason})
        record_event(self.db, self.org, "sales_order", order.id, order.number,
                     "sales_order.shipping_closed_short" if reason is not None else "sales_order.shipping_reopened",
                     self.tenant, reason=reason)
        self.db.commit()
        return self.view(order)

    def check(self, shipment, reasons=None, *, can_override=False, enforce=True, require_link=False):
        if shipment.note_type != "sale":
            return
        policy = self.policy()
        if require_link and policy.require_sales_order and not shipment.predates_order_link and any(not line.order_item_id for line in shipment.lines):
            raise rules.ShippingError("SALES_ORDER_REQUIRED", 400)
        linked = [line for line in shipment.lines if line.order_item_id]
        if not linked:
            return
        order_ids = sorted({line.order_id for line in linked})
        sources = {}
        for order_id in order_ids:
            order = self.order(order_id, lock=True)
            self.validate_link(shipment, order)
            sources.update({item.id: item for item in order.lines})
        shipped = defaultdict(lambda: ZERO)
        rows = [(s, line) for s, line in self._rows(order_ids) if s.id != shipment.id and s.status in LEFT]
        back = self._returned([line.id for _, line in rows])
        for _, line in rows:
            shipped[line.order_item_id] += line.quantity - back[line.id]
        quantities = defaultdict(lambda: ZERO)
        for line in linked:
            quantities[line.order_item_id] += line.quantity
        previous = {row.shipment_line_id: row for row in self.db.scalars(select(FulfilmentOverride).where(
            FulfilmentOverride.organization_id == self.org, FulfilmentOverride.shipment_line_id.in_([line.id for line in linked]),
        ).order_by(FulfilmentOverride.created_at, FulfilmentOverride.id))}
        missing, approvals = [], []
        for line in linked:
            item_id = line.order_item_id
            if item_id not in sources:
                raise rules.ShippingError("ORDER_ITEM_NOT_FOUND", 404)
            ordered, current = sources[item_id].quantity, quantities[item_id]
            limit = ordered * (1 + policy.over_tolerance_pct / 100)
            excess = shipped[item_id] + current - limit
            if excess <= ZERO:
                continue
            reason = (reasons or {}).get(line.id)
            saved = previous.get(line.id)
            if policy.over_action == "warn" and saved and saved.order_item_id == item_id and saved.quantity_over >= excess:
                continue  # already authorized for at least this excess: saving again does not record a second override
            if policy.over_action == "warn" and can_override and reason:
                approvals.append((line, excess, reason))
            elif policy.over_action == "block" or not saved or saved.order_item_id != item_id or saved.quantity_over < excess:
                missing.append(dict(line_id=str(line.id), ordered=str(ordered), shipped=str(shipped[item_id]),
                                    this_shipment=str(current), limit=str(limit)))
        if missing and enforce:
            raise rules.ShippingError("OVER_TOLERANCE", 400, lines=missing, override_allowed=policy.over_action == "warn")
        for line, excess, reason in approvals:
            self.db.add(FulfilmentOverride(organization_id=self.org, shipment_line_id=line.id, order_item_id=line.order_item_id,
                                          quantity_over=excess, reason=reason, user_id=self.tenant.user_id))
            record(self.db, shipment, "shipment.fulfilment_override", shipment.status, shipment.status, self.tenant.user_id, reason)
