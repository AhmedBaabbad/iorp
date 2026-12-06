"""Shipments and delivery notes (SHIP-001, SHIP-004). Pure: no database, no HTTP.

A shipment is one delivery note: who it is for, how it leaves, and what is in it.
  draft ─ready→ ready ─dispatch→ dispatched ─deliver→ delivered | partially_delivered
                ready ─reopen→ draft                    (a change before loading, first attempt only)
                ready ─deliver→ delivered               (pickup: the customer collects at the factory)
                       dispatched ─fail(reason)→ returned  (not received: the goods come back to the factory)
                       returned ─reschedule→ ready      (the same note, attempt 2, 3 …: its lines never change)
                       returned ─close(reason)→ not_delivered
  draft / ready ─cancel(reason)→ cancelled              (only before the goods ever left)
Only a draft is edited. Once dispatched the goods have left: the note's lines are frozen. What comes back is a
return (see returns.py): the refused part of a partial delivery, a failed delivery, or a customer's later return.
Delivered, partially delivered, not delivered and cancelled shipments are final.
The customer is always named, whether a registered customer or not. Delivery methods:
  pickup            the customer's driver collects: name, ID, phone and vehicle plate
  factory_delivery  the factory's driver delivers: name, phone and vehicle plate
  carrier           a carrier company delivers: its name and tracking number
"""
from decimal import Decimal

from app.core.phones import normalize_phone as _normalize_phone
from app.core.units import to_kilograms, WEIGHT_UNITS


class ShippingError(ValueError):
    def __init__(self, code: str, status: int = 409, **detail):
        super().__init__(code)
        self.code, self.status, self.detail = code, status, detail


DRAFT, READY, DISPATCHED, DELIVERED, CANCELLED = "draft", "ready", "dispatched", "delivered", "cancelled"
PARTIALLY_DELIVERED, RETURNED, NOT_DELIVERED = "partially_delivered", "returned", "not_delivered"
STATUSES = (DRAFT, READY, DISPATCHED, DELIVERED, PARTIALLY_DELIVERED, RETURNED, NOT_DELIVERED, CANCELLED)
FINAL = frozenset({DELIVERED, PARTIALLY_DELIVERED, NOT_DELIVERED, CANCELLED})
RECEIVED = frozenset({DELIVERED, PARTIALLY_DELIVERED})  # the customer holds (some of) the goods
PICKUP, FACTORY_DELIVERY, CARRIER = "pickup", "factory_delivery", "carrier"
CUSTOMER_PICKUP = "customer_pickup"
METHODS = (PICKUP, FACTORY_DELIVERY, CARRIER, CUSTOMER_PICKUP)


def effective_method(note):
    trip = note.current_trip if getattr(note, "trip_id", None) else None
    return trip.mode if trip is not None else note.delivery_method
DEFAULT_PREFIX = "DN-"
ZERO = Decimal("0")


# ── contacts ────────────────────────────────────────────────────────────────────────────────────

def normalize_phone(value: str | None) -> str | None:
    """A phone in international form (app/core/phones.py); PHONE_INVALID otherwise."""
    try:
        return _normalize_phone(value)
    except ValueError as exc:
        raise ShippingError("PHONE_INVALID", 400, value=str(value)) from exc


# ── lifecycle ───────────────────────────────────────────────────────────────────────────────────

def assert_editable(status) -> None:
    if status != DRAFT:
        raise ShippingError("SHIPMENT_NOT_DRAFT", shipment_status=status)


def assert_ready(shipment, line_count: int) -> None:
    """What a delivery note needs before it is printed for loading."""
    assert_editable(shipment.status)
    if not (shipment.customer_name or "").strip():
        raise ShippingError("CUSTOMER_REQUIRED", 400)
    if line_count == 0:
        raise ShippingError("LINES_REQUIRED", 400)


def destination_gaps(shipment) -> list[str]:
    """Where the goods go, before the note is printed for loading (SHIP-PR1): a city, and an address or a map link.
    A pickup still declares its destination city (for accounts, SHIP-PR1b); its address is the customer's own affair."""
    missing = [] if (shipment.delivery_city or "").strip() else ["delivery_city"]
    if effective_method(shipment) in (PICKUP, CUSTOMER_PICKUP):
        return missing
    if not ((shipment.delivery_address or "").strip() or (shipment.location_url or "").strip()):
        missing.append("delivery_address")
    return missing


def method_gaps(shipment) -> list[str]:
    """The method's own details still empty (who carries the goods, and how)."""
    needed = {PICKUP: ("driver_name", "vehicle_plate"), CUSTOMER_PICKUP: ("driver_name", "vehicle_plate"), FACTORY_DELIVERY: ("driver_name", "vehicle_plate"),
              CARRIER: ("carrier_name",)}.get(effective_method(shipment), ())
    return [field for field in needed if not (getattr(shipment, field) or "").strip()]


def assert_can_reopen(status, attempt=1) -> None:
    if status != READY:
        raise ShippingError("SHIPMENT_NOT_READY", shipment_status=status)
    if attempt > 1:
        raise ShippingError("SHIPMENT_LEFT_BEFORE")  # its goods went out once: the lines stay as dispatched


def assert_can_dispatch(status, method) -> None:
    if status != READY:
        raise ShippingError("SHIPMENT_NOT_READY", shipment_status=status)
    if method == PICKUP:
        raise ShippingError("PICKUP_IS_DELIVERED_AT_FACTORY")


def assert_can_deliver(status, method, received_by) -> None:
    allowed = (READY,) if method == PICKUP else (DISPATCHED,)
    if status not in allowed:
        raise ShippingError("SHIPMENT_NOT_DISPATCHED" if method != PICKUP else "SHIPMENT_NOT_READY", shipment_status=status)
    if not (received_by or "").strip():
        raise ShippingError("RECEIVER_REQUIRED", 400)


def assert_can_cancel(status, reason, attempt=1) -> None:
    if status not in (DRAFT, READY):
        raise ShippingError("SHIPMENT_ALREADY_LEFT" if status in (DISPATCHED, RETURNED) else "SHIPMENT_IS_FINAL", shipment_status=status)
    if attempt > 1:
        raise ShippingError("SHIPMENT_LEFT_BEFORE")  # close it as not delivered instead
    _reason(reason)


def _reason(reason) -> None:
    if not (reason or "").strip():
        raise ShippingError("REASON_REQUIRED", 400)


def split_delivery(lines, accepted: dict, method) -> list[tuple[object, Decimal]]:
    """What the customer accepted of each line (all of it unless said otherwise), and what was refused at the door:
    [(line, refused quantity)] for the lines with a refused part."""
    unknown = set(accepted) - {line.id for line in lines}
    if unknown:
        raise ShippingError("LINE_NOT_FOUND", 400)
    refused, taken_total = [], ZERO
    for line in lines:
        taken = accepted.get(line.id, line.quantity)
        if taken < ZERO or taken > line.quantity:
            raise ShippingError("DELIVERED_QUANTITY_INVALID", 400, line=line.line_no)
        taken_total += taken
        if taken < line.quantity:
            refused.append((line, line.quantity - taken))
    if refused and method in (PICKUP, CUSTOMER_PICKUP):
        raise ShippingError("PARTIAL_NOT_FOR_PICKUP", 400)  # what is not collected never left: edit the note
    if taken_total == ZERO:
        raise ShippingError("NOTHING_DELIVERED", 400)  # record a failed delivery instead
    return refused


def assert_can_fail(status, reason) -> None:
    if status != DISPATCHED:
        raise ShippingError("SHIPMENT_NOT_DISPATCHED", shipment_status=status)
    _reason(reason)


def assert_can_reschedule(status, back_at_factory) -> None:
    if status != RETURNED:
        raise ShippingError("SHIPMENT_NOT_RETURNED", shipment_status=status)
    if not back_at_factory:
        raise ShippingError("RETURN_NOT_RECEIVED")  # the goods must be back before they leave again


def assert_can_close(status, attempt, back_at_factory, reason) -> None:
    if not (status == RETURNED or (status == READY and attempt > 1)):
        raise ShippingError("SHIPMENT_NOT_RETURNED", shipment_status=status)
    if status == RETURNED and not back_at_factory:
        raise ShippingError("RETURN_NOT_RECEIVED")
    _reason(reason)


def actions(status, method, can, attempt=1, back_at_factory=True, returnable=False) -> list[str]:
    go = "deliver" if method == PICKUP else "dispatch"
    offered = {
        DRAFT: ["edit", "ready", "cancel"],
        READY: ["reopen", go, "cancel"] if attempt == 1 else [go, "close"],
        DISPATCHED: ["deliver", "fail"],
        RETURNED: ["reschedule", "close"] if back_at_factory else [],
        DELIVERED: ["return"] if returnable else [],
        PARTIALLY_DELIVERED: ["return"] if returnable else [],
    }.get(status, [])
    return [a for a in offered if can(a)]


# ── weights ─────────────────────────────────────────────────────────────────────────────────────

def weight_check(gross_kg, gate_kg, received_kg, tolerance_pct) -> dict | None:
    """Compare gross with gross: the gate weighbridge, otherwise entered gross; never net."""
    reference = gate_kg if gate_kg is not None else gross_kg
    if received_kg is None or not reference:
        return None
    difference = (received_kg - reference).quantize(Decimal("0.001"))
    percent = (difference / reference * 100).quantize(Decimal("0.01"))
    return dict(reference_kg=reference, received_kg=received_kg, difference_kg=difference, difference_pct=percent,
                tolerance_pct=tolerance_pct, within_tolerance=abs(percent) <= tolerance_pct)


# ── lines ───────────────────────────────────────────────────────────────────────────────────────

def assert_line(line) -> None:
    if line.quantity is None or line.quantity <= ZERO:
        raise ShippingError("QUANTITY_REQUIRED", 400, line=line.line_no)


def line_weight(data, previous=None):
    """Preserve legacy net only while its quantity and quantity unit are unchanged."""
    if data.unit in WEIGHT_UNITS and "unit_net_weight" in data.model_fields_set:
        raise ShippingError("UNIT_NET_WEIGHT_NOT_ALLOWED", 400)
    if (previous is not None and previous.unit_net_weight is None and data.unit_net_weight is None
            and data.unit == previous.unit and data.quantity == previous.quantity):
        return previous.weight, previous.weight_unit
    if data.unit in WEIGHT_UNITS:
        return to_kilograms(data.quantity, data.unit).quantize(Decimal("0.001")), "kg"
    if data.unit_net_weight is None:
        return None, "kg"
    return to_kilograms(data.quantity * data.unit_net_weight, data.weight_unit).quantize(Decimal("0.001")), "kg"


def packaging_weight(gross_kg, net_kg):
    return (gross_kg - net_kg).quantize(Decimal("0.001")) if gross_kg is not None and net_kg is not None else None


def assert_gross(gross_kg, net_kg):
    if gross_kg is not None and net_kg is not None and gross_kg < net_kg:
        raise ShippingError("GROSS_BELOW_NET", 400)


def totals(lines) -> dict:
    """The whole note: quantities per unit (rolls and kilograms are never added together), and the lines' weights,
    whatever unit each uses, in kilograms."""
    per_unit: dict[str, Decimal] = {}
    for line in lines:
        per_unit[line.unit] = per_unit.get(line.unit, ZERO) + line.quantity
    weights = [to_kilograms(line.weight, line.weight_unit) for line in lines if line.weight is not None]
    return dict(quantities=per_unit, weight_kg=sum(weights, ZERO).quantize(Decimal("0.001")) if weights else None)


def number(prefix: str, year: int, value: int) -> str:
    return f"{prefix}{year}-{value:04d}"


WIDTH_KEYS = ("width_mm", "width")
THICKNESS_KEYS = ("thickness_mm", "thickness")


def dimension_keys(spec, units=None):
    """The specification keys that hold the width and the thickness in millimetres (SHIP-PR1b): `width_mm`/`thickness_mm`,
    or `width`/`thickness` when the product's property is in mm (a thickness in microns stays in the specification)."""
    units = units or {}

    def find(keys):
        for key in keys:
            if isinstance(spec, dict) and spec.get(key) not in (None, "") and (key.endswith("_mm") or units.get(key) == "mm"):
                return key
        return None
    return find(WIDTH_KEYS), find(THICKNESS_KEYS)


def spec_dimensions(spec, units=None):
    """(width, thickness, thickness max) in mm read from a product specification; None where absent or not a number,
    so the printed note and quality's lot values keep their columns."""
    from app.core.specifications import numeric_bounds
    width_key, thickness_key = dimension_keys(spec, units)
    width = numeric_bounds(spec[width_key]) if width_key else None
    thickness = numeric_bounds(spec[thickness_key]) if thickness_key else None
    low, high = thickness or (None, None)
    return (width[0] if width else None), low, (high if high != low else None)
