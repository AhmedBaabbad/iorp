"""Weight metrics in kg: planned = Σ planned quantity × unit weight.

Net unit weight = gross unit weight minus item core (or the organization default).
Use net for counted units and convert weighed items, entries and waste directly.
Scrap includes signed scrap and
samples counted as loss. Good includes signed customer and stock output.
Total loss = scrap + operational waste. Both percentages divide by planned
weight and round to two decimals. Unknown weights never become zero.
"""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.core.units import WEIGHT_UNITS, to_kilograms
from app.production.domain.result_rules import Entry, _pct

ZERO = Decimal(0)


@dataclass(frozen=True)
class PlannedItem:
    id: UUID
    line_no: int
    quantity: Decimal
    unit: str
    unit_weight_kg: Decimal | None
    core_weight_kg: Decimal | None = None


def kilograms(quantity: Decimal, unit: str | None) -> Decimal | None:
    unit = "ton" if unit == "t" else unit
    return to_kilograms(quantity, unit) if unit in WEIGHT_UNITS else None


def core_is_valid(core: Decimal, gross: Decimal | None) -> bool:
    return core >= ZERO and gross is not None and core < gross


def summarize_weight_loss(items: list[PlannedItem], entries: list[Entry], waste: list[tuple[Decimal, str, int]],
                          default_core: Decimal | None = None) -> dict:
    lines = []
    missing = []
    core_missing = False
    weights = {}
    for item in items:
        measured = kilograms(item.quantity, item.unit)
        gross = item.unit_weight_kg if measured is None else None
        core, source = None, None
        net = gross
        if measured is None:
            core = item.core_weight_kg if item.core_weight_kg is not None else default_core
            if core is None:
                core_missing |= item.quantity > 0
            else:
                source = "item" if item.core_weight_kg is not None else "default"
                net = gross - core if core_is_valid(core, gross) else None
        planned_weight = measured if measured is not None else item.quantity * net if net is not None else None
        if planned_weight is None and item.quantity > 0:
            missing.append(dict(id=item.id, line_no=item.line_no))
        weights[item.id] = net
        lines.append(dict(id=item.id, line_no=item.line_no, planned_quantity=item.quantity, unit=item.unit,
                          unit_weight_kg=gross if measured is None else kilograms(Decimal(1), item.unit),
                          gross_unit_weight_kg=gross, core_weight_kg=core, core_source=source,
                          net_unit_weight_kg=net, planned_weight_kg=planned_weight))
    scrap_by_item = defaultdict(lambda: ZERO)
    unknown_scrap = set()
    good = ZERO
    good_unknown = False
    for entry in entries:
        scrap = entry.disposition == "scrap" or (entry.disposition == "sample" and entry.counts_as_loss)
        if not scrap and entry.disposition not in ("customer_good", "stock_good"):
            continue
        weight = kilograms(entry.quantity, entry.unit)
        if weight is None:
            unit_weight = weights.get(entry.item_id)
            if unit_weight is not None:
                weight = entry.quantity * unit_weight
        if scrap:
            if weight is None:
                unknown_scrap.add(entry.item_id)
            else:
                scrap_by_item[entry.item_id] += weight
        elif weight is None:
            good_unknown = True
        else:
            good += weight

    waste_weight = ZERO
    unconverted = 0
    for quantity, unit, count in waste:
        converted = kilograms(quantity, unit)
        if converted is None:
            unconverted += count
        else:
            waste_weight += converted

    for line in lines:
        item_id = line["id"]
        line["scrap_weight_kg"] = None if item_id in unknown_scrap else scrap_by_item[item_id]
    planned = sum((line["planned_weight_kg"] or ZERO for line in lines), ZERO) if items and not missing else None
    scrap_weight = None if unknown_scrap else sum(scrap_by_item.values(), ZERO)
    total_loss = scrap_weight + waste_weight if scrap_weight is not None else None
    remaining = planned - good - total_loss if planned is not None and total_loss is not None and not good_unknown else None
    excess = -remaining if remaining is not None and remaining < ZERO else None
    return dict(planned_weight_kg=planned, scrap_weight_kg=scrap_weight, waste_weight_kg=waste_weight,
                good_weight_kg=None if good_unknown else good, total_loss_kg=total_loss,
                remaining_weight_kg=max(ZERO, remaining) if remaining is not None else None,
                exceeds_planned_weight=excess is not None, excess_weight_kg=excess,
                excess_pct=_pct(excess, planned) if excess is not None else None,
                waste_pct=_pct(waste_weight, planned), total_loss_pct=_pct(total_loss, planned) if total_loss is not None else None,
                missing_items=missing, waste_unconverted_count=unconverted, items=lines, core_missing=core_missing)
