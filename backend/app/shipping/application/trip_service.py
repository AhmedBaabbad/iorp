"""One transaction for a truck departure and all of its delivery notes."""
from collections import defaultdict
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.interfaces import audit_trail
from app.core.interfaces.customer_delivery import localized_customer_names
from app.core.interfaces.transport_directory import apply_transport
from app.core.utils import utc_now
from app.shipping.domain import rules
from app.shipping.infrastructure.models import Shipment, Trip, TripCounter, TripEvent, TripNote, TripStop
from .fulfilment import Fulfilment
from .support import _next, record, settings


TRANSPORT_FIELDS = (
    "driver_id", "vehicle_id", "carrier_id", "driver_name", "driver_phone", "driver_id_no", "driver_affiliation",
    "vehicle_plate", "vehicle_type", "carrier_name", "tracking_no",
)


def customer_key(row):
    return ("id", row.customer_id) if row.customer_id else ("name", " ".join(row.customer_name.split()).casefold())


def destination(note):
    return customer_key(note), note.delivery_country, note.delivery_city, note.delivery_address, note.location_url


class TripService:
    def __init__(self, db, tenant):
        self.db, self.tenant, self.org = db, tenant, tenant.organization_id
        self.fulfilment = Fulfilment(db, tenant)

    def get(self, trip_id, *, lock=False):
        query = select(Trip).where(Trip.organization_id == self.org, Trip.id == trip_id)
        trip = self.db.scalar(query.with_for_update() if lock else query)
        if trip is None:
            raise rules.ShippingError("TRIP_NOT_FOUND", 404)
        return trip

    @staticmethod
    def assert_planning(trip):
        if trip.status != "planning":
            raise rules.ShippingError("TRIP_NOT_PLANNING", 400)

    def event(self, trip, verb, reason=None):
        action = f"shipping_trip.{verb}"
        self.db.add(TripEvent(trip_id=trip.id, action=action, actor_user_id=self.tenant.user_id, reason=reason))
        audit_trail.record(self.db, self.org, action, "shipping_trip", trip.id, trip.trip_no, self.tenant.user_id,
                           {"reason": reason} if reason else None)

    def create(self, mode, trip_date, values, *, auto=False):
        trip = Trip(organization_id=self.org, trip_no=_next(self.db, TripCounter, self.org, "TRP-"),
                    mode=mode, trip_date=trip_date, created_by_user_id=self.tenant.user_id)
        self._transport(trip, values, auto=auto)
        self.db.add(trip)
        self.db.flush()
        self.event(trip, "created")
        return trip

    def _transport(self, trip, values, *, auto=False):
        if not auto:
            values = apply_transport(self.db, self.org, trip, values, require_driver_affiliation=trip.mode != rules.CUSTOMER_PICKUP)
            if trip.mode != rules.CUSTOMER_PICKUP and not values.get('driver_id') and 'driver_phone' in values:
                values['driver_phone'] = rules.normalize_phone(values['driver_phone'])
        for key in (*TRANSPORT_FIELDS, "trip_date", "notes"):
            if key in values:
                setattr(trip, key, values[key])

    def update(self, trip, values):
        """While the trip is ready for transport: a new date, driver, vehicle, carrier or even another trip type."""
        self.assert_planning(trip)
        values = dict(values)
        mode = values.pop("mode", None)
        if mode and mode != trip.mode:
            # Another type of trip: the previous one's transport no longer applies unless it is sent again.
            for key in TRANSPORT_FIELDS:
                values.setdefault(key, None)
                setattr(trip, key, None)
            trip.mode = mode
        before = {key: getattr(trip, key) for key in ("driver_name", "vehicle_plate", "carrier_name", "trip_date")}
        self._transport(trip, values)
        changed = [f"{before[key] or '—'} ← {getattr(trip, key) or '—'}" for key in before if before[key] != getattr(trip, key)]
        self.event(trip, "updated", " · ".join(str(item) for item in changed) or None)

    def stops(self, trip):
        return list(self.db.scalars(select(TripStop).where(TripStop.trip_id == trip.id).order_by(TripStop.sequence)))

    def members(self, trip, *, lock=False):
        query = (select(TripNote, Shipment).join(Shipment, Shipment.id == TripNote.shipment_id)
                 .where(TripNote.trip_id == trip.id, Shipment.organization_id == self.org)
                 .options(selectinload(Shipment.lines)).order_by(Shipment.id))
        return self.db.execute(query.with_for_update(of=Shipment) if lock else query).all()

    def add(self, trip, shipment_ids):
        self.assert_planning(trip)
        notes = list(self.db.scalars(select(Shipment).where(
            Shipment.organization_id == self.org, Shipment.id.in_(shipment_ids),
        ).order_by(Shipment.id).with_for_update()))
        if len(notes) != len(set(shipment_ids)):
            raise rules.ShippingError("SHIPMENT_NOT_FOUND", 404)
        stops = self.stops(trip)
        stop_by_id = {stop.id: stop for stop in stops}
        sequence = max((stop.sequence for stop in stops), default=0)
        stop_by_destination = {destination(note): stop_by_id[member.stop_id] for member, note in self.members(trip)}
        for note in notes:
            if note.status != rules.READY:
                raise rules.ShippingError("NOTE_NOT_READY", 400, shipment_id=str(note.id))
            if note.trip_id is not None:
                raise rules.ShippingError("NOTE_IN_TRIP", 400, shipment_id=str(note.id))
            key = destination(note)
            stop = stop_by_destination.get(key)
            if stop is None:
                sequence += 1
                stop = TripStop(organization_id=self.org, trip_id=trip.id, sequence=sequence,
                                customer_id=note.customer_id, customer_name=note.customer_name)
                self.db.add(stop)
                self.db.flush()
                stop_by_destination[key] = stop
            self.db.add(TripNote(trip_id=trip.id, stop_id=stop.id, shipment_id=note.id, attempt=note.attempt))
            note.current_trip = trip
            note.trip_id = trip.id
            record(self.db, note, "trip.added", note.status, note.status, self.tenant.user_id, trip.trip_no)
        self.event(trip, "notes_added")
        self.db.flush()

    def remove(self, trip, shipment_id):
        self.assert_planning(trip)
        for member, note in self.members(trip, lock=True):
            if member.shipment_id != shipment_id:
                continue
            note.current_trip = None
            note.trip_id = None
            self.db.delete(member)
            self.db.flush()
            if not self.db.scalar(select(TripNote.shipment_id).where(TripNote.stop_id == member.stop_id).limit(1)):
                self.db.delete(self.db.get(TripStop, member.stop_id))
            record(self.db, note, "trip.removed", note.status, note.status, self.tenant.user_id, trip.trip_no)
            self.event(trip, "notes_removed")
            return
        raise rules.ShippingError("SHIPMENT_NOT_FOUND", 404)

    def reorder(self, trip, stop_ids):
        self.assert_planning(trip)
        stops = {stop.id: stop for stop in self.stops(trip)}
        if len(stop_ids) != len(stops) or set(stop_ids) != set(stops):
            raise rules.ShippingError("TRIP_STOP_ORDER_INVALID", 400)
        for stop in stops.values():
            stop.sequence = -stop.sequence
        self.db.flush()
        for sequence, stop_id in enumerate(stop_ids, 1):
            stops[stop_id].sequence = sequence
        self.event(trip, "reordered")

    def cancel(self, trip, reason):
        self.assert_planning(trip)
        trip.status, trip.cancelled_at, trip.cancel_reason = "cancelled", utc_now(), reason
        for member, note in self.members(trip, lock=True):
            note.current_trip = None
            member.released_at, note.trip_id = trip.cancelled_at, None
            record(self.db, note, "trip.removed", note.status, note.status, self.tenant.user_id, trip.trip_no)
        self.event(trip, "cancelled", reason)

    def depart(self, trip, gate_weight, overrides=None, *, can_override=False, auto=False, received_by=None):
        self.assert_planning(trip)
        members = self.members(trip, lock=True)
        if not members:
            raise rules.ShippingError("TRIP_EMPTY", 400)
        transport = {key: getattr(trip, key) for key in TRANSPORT_FIELDS}
        gaps = rules.method_gaps(SimpleNamespace(delivery_method=trip.mode, **transport))
        if trip.mode == rules.CARRIER and not auto and not trip.tracking_no:
            gaps.append("tracking_no")
        if gaps:
            raise rules.ShippingError("TRIP_TRANSPORT_MISSING", 400, fields=",".join(gaps))
        pickup = trip.mode == rules.CUSTOMER_PICKUP
        receiver = (received_by or trip.driver_name or "").strip()
        if pickup and not receiver:
            raise rules.ShippingError("RECEIVER_REQUIRED", 400)
        if not pickup:
            for _, note in members:
                if not ((note.delivery_address or "").strip() or (note.location_url or "").strip()):
                    raise rules.ShippingError("NOTE_ADDRESS_MISSING", 400, shipment_id=str(note.id))
        trip.departed_at, trip.departed_by_user_id = utc_now(), self.tenant.user_id
        trip.gate_weight_kg = gate_weight
        # Acquire shared order locks in a stable order for trips covering several orders.
        order_ids = sorted({line.order_id for _, note in members for line in note.lines if line.order_id})
        for order_id in order_ids:
            self.fulfilment.order(order_id, lock=True)
        tolerance_lines = []
        override_allowed = False
        for member, note in members:
            if note.status != rules.READY or note.attempt != member.attempt:
                raise rules.ShippingError("NOTE_NOT_READY", 400, shipment_id=str(note.id))
            try:
                self.fulfilment.check(note, overrides, can_override=can_override)
            except rules.ShippingError as exc:
                if exc.code != "OVER_TOLERANCE":
                    raise
                tolerance_lines.extend(dict(line, shipment_id=str(note.id)) for line in exc.detail["lines"])
                override_allowed = exc.detail["override_allowed"]
            for key, value in transport.items():
                setattr(note, key, value)
            note.status = rules.DISPATCHED
            note.dispatched_at, note.dispatched_by_user_id = trip.departed_at, trip.departed_by_user_id
            note.gate_weight_kg = gate_weight if auto else None
            record(self.db, note, "trip.departed", rules.READY, rules.DISPATCHED, self.tenant.user_id, trip.trip_no)
            record(self.db, note, "shipment.dispatched", rules.READY, rules.DISPATCHED, self.tenant.user_id)
            # A later note on this truck must see the quantity just dispatched.
            self.db.flush()
        if tolerance_lines:
            raise rules.ShippingError("OVER_TOLERANCE", 400, lines=tolerance_lines, override_allowed=override_allowed)
        trip.status = "departed"
        self.event(trip, "departed")
        if pickup:
            for _, note in members:
                note.status = rules.DELIVERED
                note.delivered_at = trip.departed_at
                note.received_by_name = receiver
                note.delivered_recorded_by_user_id = self.tenant.user_id
                for line in note.lines:
                    line.delivered_quantity = line.quantity
                record(self.db, note, "shipment.delivered", rules.DISPATCHED, rules.DELIVERED, self.tenant.user_id)
            self.db.flush()
            self.complete(trip, automatic=True)

    def complete(self, trip, *, automatic=False):
        if trip.status != "departed":
            if automatic or trip.status == "completed":
                return
            raise rules.ShippingError("TRIP_NOT_DEPARTED", 400)
        if any(note.attempt == member.attempt and note.status == rules.DISPATCHED for member, note in self.members(trip)):
            if automatic:
                return
            raise rules.ShippingError("TRIP_NOTES_PENDING", 400)
        trip.status, trip.completed_at = "completed", utc_now()
        self.event(trip, "completed")

    def summaries(self, shipments):
        trip_ids = {note.trip_id for note in shipments if note.trip_id}
        if not trip_ids:
            return {}
        rows = self.db.execute(select(Trip, TripStop, TripNote).join(TripStop, TripStop.trip_id == Trip.id)
                               .join(TripNote, TripNote.stop_id == TripStop.id)
                               .where(Trip.organization_id == self.org, Trip.id.in_(trip_ids))).all()
        customers, stops, counts, members = defaultdict(set), defaultdict(dict), defaultdict(int), {}
        for trip, stop, member in rows:
            customers[trip.id].add(customer_key(stop))
            stops[trip.id][stop.id] = stop.sequence
            counts[trip.id] += 1
            members[(trip.id, member.shipment_id)] = (trip, stop)
        result = {}
        for note in shipments:
            pair = members.get((note.trip_id, note.id))
            if pair:
                trip, stop = pair
                count = len(customers[trip.id])
                sequences = sorted(stops[trip.id].values())
                result[note.id] = dict(id=trip.id, number=trip.trip_no, status=trip.status, mode=trip.mode, shared=count > 1,
                                       **{key: getattr(trip, key) for key in TRANSPORT_FIELDS},
                                       customer_count=count, stop=sequences.index(stop.sequence) + 1,
                                       stop_count=len(sequences), note_count=counts[trip.id])
        return result

    def order_trip_counts(self, shipment_ids):
        if not shipment_ids:
            return 0, 0
        trips = select(TripNote.trip_id).join(Trip, Trip.id == TripNote.trip_id).where(
            Trip.organization_id == self.org, TripNote.shipment_id.in_(shipment_ids), Trip.status != "cancelled",
            TripNote.released_at.is_(None),
        )
        customers = defaultdict(set)
        for stop in self.db.scalars(select(TripStop).where(TripStop.trip_id.in_(trips))):
            customers[stop.trip_id].add(customer_key(stop))
        return len(customers), sum(len(keys) > 1 for keys in customers.values())

    def view(self, trip, *, detail=False, lang=None):
        stops = self.stops(trip)
        members = self.members(trip)
        count = len({customer_key(stop) for stop in stops})
        result = dict(id=trip.id, trip_no=trip.trip_no, status=trip.status, mode=trip.mode, trip_date=trip.trip_date,
                      departed_at=trip.departed_at, completed_at=trip.completed_at,
                      customer_count=count, note_count=len(members), shared=count > 1, notes=trip.notes,
                      has_exceptions=any(note.attempt == member.attempt and note.status in
                                         (rules.PARTIALLY_DELIVERED, rules.NOT_DELIVERED, rules.RETURNED) for member, note in members),
                      **{key: getattr(trip, key) for key in TRANSPORT_FIELDS})
        if not detail:
            return result
        customer_names = localized_customer_names(self.db, self.org, (stop.customer_id for stop in stops), lang)
        grouped = defaultdict(list)
        for member, note in members:
            totals = rules.totals(note.lines)
            grouped[member.stop_id].append(dict(
                id=note.id, number=note.shipment_no, status=note.status if note.attempt == member.attempt else rules.RETURNED, attempt=member.attempt,
                current_attempt=note.attempt == member.attempt, address=note.delivery_address, city=note.delivery_city,
                location_url=note.location_url, recipient=note.consignee_name, phone=note.consignee_phone,
                quantities={unit: str(value) for unit, value in totals["quantities"].items()},
                net_weight=str(totals["weight_kg"]) if totals["weight_kg"] is not None else None,
                packaging_weight=str(note.packaging_weight_kg or 0),
                other_weight=str(note.other_weight_kg or 0),
                gross_weight=str(note.gross_weight_kg if note.gross_weight_kg is not None else totals["weight_kg"] or 0),
                batches=self.fulfilment.batches(note),
            ))
        totals = rules.totals([line for _, note in members for line in note.lines])
        rows = [row for notes in grouped.values() for row in notes]
        packaging = sum((Decimal(row["packaging_weight"]) for row in rows), Decimal(0))
        other = sum((Decimal(row["other_weight"]) for row in rows), Decimal(0))
        gross = sum((Decimal(row["gross_weight"]) for row in rows), Decimal(0))
        check = rules.weight_check(gross, None, trip.gate_weight_kg,
                                   settings(self.db, self.org).weight_tolerance_pct) if trip.gate_weight_kg is not None else None
        result.update(
            stops=[dict(id=stop.id, sequence=position, customer_name=customer_names.get(stop.customer_id, stop.customer_name), notes=grouped[stop.id])
                   for position, stop in enumerate(stops, 1)],
            quantities={unit: str(value) for unit, value in totals["quantities"].items()},
            net_weight=str(totals["weight_kg"]) if totals["weight_kg"] is not None else None,
            packaging_weight=str(packaging), other_weight=str(other), gross_weight=str(gross),
            gate_weight_kg=str(trip.gate_weight_kg) if trip.gate_weight_kg is not None else None,
            weight_check={key: str(value) if isinstance(value, Decimal) else value for key, value in check.items()} if check else None,
            history=[dict(action=row.action, reason=row.reason, at=row.created_at) for row in self.db.scalars(
                select(TripEvent).where(TripEvent.trip_id == trip.id).order_by(TripEvent.created_at, TripEvent.id))],
        )
        return result
