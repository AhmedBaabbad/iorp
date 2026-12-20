"""Constrained claims and their deterministic check against the payload (AI-001 spec §8). Pure: no database, no I/O.

A model never writes text a user sees. It returns insights of fixed types, each with claims
{metric_key, period, ref, value, unit}. IORP looks every claim up in the payload by (metric_key, period, ref) and
compares its unit and its value (the payload's value rounded to the claim's decimals). Then the insight type's rule
(insight_types.py) must hold. The first failure rejects the whole output; nothing is corrected or shown in part.
A number being somewhere in the payload is not enough: the metric, the period, the reference, the unit and the value
must all match together.
"""
import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.ai.domain.insight_types import INSIGHT_TYPES, TREND_CARDS, supports
from app.core.units import UNITS

MAX_INSIGHTS = 8
MAX_CLAIMS = 4
CLAIM_FIELDS = frozenset({"metric_key", "period", "ref", "value", "unit"})
INSIGHT_FIELDS = frozenset({"type", "claims"})
PERIODS = frozenset({"current", "previous"})
DIRECTIONS = frozenset({"up", "down", "flat"})
_NUMBER = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,2})?")  # ASCII digits only, used with fullmatch
CLAIM_PLACES = 2
_MAX_REF = 40

SCHEMA_INVALID = "schema_invalid"
FORBIDDEN_SECTION = "forbidden_section"
METRIC_SWAP = "metric_swap"
UNIT_MISMATCH = "unit_mismatch"
PERIOD_SWAP = "period_swap"
REF_SWAP = "ref_swap"
VALUE_MISMATCH = "value_mismatch"
DIRECTION_MISMATCH = "direction_mismatch"
UNSUPPORTED_INFERENCE = "unsupported_inference"
REJECT_REASONS = (SCHEMA_INVALID, FORBIDDEN_SECTION, METRIC_SWAP, UNIT_MISMATCH, PERIOD_SWAP, REF_SWAP, VALUE_MISMATCH,
                  DIRECTION_MISMATCH, UNSUPPORTED_INFERENCE)


@dataclass(frozen=True)
class Metric:
    section: tuple[str, ...]  # where the metric lives in the payload; None there = no permission
    unit: str | None  # None: the payload's own unit (the production unit)
    has_previous: bool = False
    ref: str | None = None  # the list field holding the reference ("ref", "category", "status"), for list metrics
    field: str = "value"


def _card(name: str, unit: str | None, previous: bool) -> Metric:
    return Metric(("cards", name), unit, has_previous=previous)


METRICS: dict[str, Metric] = {
    "cards.produced": _card("produced", None, True),
    "cards.downtime_hours": _card("downtime_hours", "hours", True),
    "cards.completed_orders": _card("completed_orders", "count", True),
    "cards.on_time_pct": _card("on_time_pct", "pct", True),
    "cards.active_orders": _card("active_orders", "count", False),
    "cards.on_hold_orders": _card("on_hold_orders", "count", False),
    "cards.waiting_demands": _card("waiting_demands", "count", False),
    "attention_counts.open_downtime": Metric(("attention_counts", "open_downtime"), "count"),
    "attention_counts.overdue_orders": Metric(("attention_counts", "overdue_orders"), "count"),
    "attention_counts.waiting_demands": Metric(("attention_counts", "waiting_demands"), "count"),
    "loss.orders_count": Metric(("loss", "orders_count"), "count"),
    "loss.orders_with_weights": Metric(("loss", "orders_with_weights"), "count"),
    "loss.orders_missing_weights": Metric(("loss", "orders_missing_weights"), "count"),
    "loss.planned_kg": Metric(("loss", "planned_kg"), "kg"),
    "loss.total_loss_kg": Metric(("loss", "total_loss_kg"), "kg"),
    "loss.waste_kg": Metric(("loss", "waste_kg"), "kg"),
    "loss.total_loss_pct": Metric(("loss", "total_loss_pct"), "pct"),
    "loss.waste_pct": Metric(("loss", "waste_pct"), "pct"),
    "orders_loss.total_loss_pct": Metric(("orders_loss",), "pct", ref="ref", field="total_loss_pct"),
    "orders_loss.waste_pct": Metric(("orders_loss",), "pct", ref="ref", field="waste_pct"),
    "downtime_by_category.hours": Metric(("downtime_by_category",), "hours", ref="category", field="hours"),
    "orders_by_status.count": Metric(("orders_by_status",), "count", ref="status", field="count"),
}
DIRECTION_KEYS = {f"{card}.direction": card for card in TREND_CARDS}
METRIC_KEYS = frozenset(METRICS) | frozenset(DIRECTION_KEYS)
UNITS_ALLOWED = frozenset(UNITS) | {"pct", "hours", "count", "direction"}


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reject_reason: str | None = None
    insights: tuple[dict, ...] = ()


def section_of(payload: dict, path: tuple[str, ...]):
    value = payload
    for part in path:
        if value is None:
            return None
        value = value.get(part)
    return value


def index(payload: dict) -> dict[tuple[str, str, str | None], tuple[Decimal, str]]:
    """Every value a claim may name: (metric_key, period, ref) -> (value, unit). Null values are not claimable."""
    found = {}
    for key, metric in METRICS.items():
        unit = metric.unit or payload.get("unit")
        section = section_of(payload, metric.section)
        if section is None:
            continue
        if metric.ref:
            for row in section:
                if row[metric.field] is not None:
                    found[(key, "current", row[metric.ref])] = (Decimal(str(row[metric.field])), unit)
        elif isinstance(section, dict):
            for period, field in (("current", "value"), ("previous", "previous")):
                if section.get(field) is not None:
                    found[(key, period, None)] = (Decimal(str(section[field])), unit)
        else:
            found[(key, "current", None)] = (Decimal(str(section)), unit)
    return found


def round_half_up(value, places: int) -> Decimal:
    """The one rounding of AI-001: half away from zero (ROUND_HALF_UP), to `places` decimals. The checker rounds the
    payload's value with it, and the fake provider writes its claims with it, so a value ending in 5 agrees."""
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def claim_value(value, places: int = CLAIM_PLACES) -> str:
    """A payload value written as a claim's value: rounded half up, as plain digits (never an exponent)."""
    return format(round_half_up(value, places), "f")


def _matches(claimed: Decimal, actual: Decimal) -> bool:
    return round_half_up(actual, max(0, -claimed.as_tuple().exponent)) == claimed


def _schema_ok(output) -> bool:
    if not isinstance(output, dict) or set(output) != {"insights"} or not isinstance(output["insights"], list):
        return False
    if len(output["insights"]) > MAX_INSIGHTS:
        return False
    for insight in output["insights"]:
        if not isinstance(insight, dict) or set(insight) != INSIGHT_FIELDS:
            return False
        if not isinstance(insight["type"], str) or insight["type"] not in INSIGHT_TYPES:
            return False
        if not isinstance(insight["claims"], list) or len(insight["claims"]) > MAX_CLAIMS:
            return False
        for claim in insight["claims"]:
            if not isinstance(claim, dict) or set(claim) != CLAIM_FIELDS:
                return False
            key, period, unit, value, ref = (claim[f] for f in ("metric_key", "period", "unit", "value", "ref"))
            # Type first, then membership: a list or an object is unhashable and must reject, not raise.
            if not all(isinstance(field, str) for field in (key, period, unit, value)):
                return False
            if key not in METRIC_KEYS or period not in PERIODS or unit not in UNITS_ALLOWED:
                return False
            if ref is not None and (not isinstance(ref, str) or len(ref) > _MAX_REF):
                return False
            if value not in DIRECTIONS if key in DIRECTION_KEYS else not _NUMBER.fullmatch(value):
                return False
    return True


def _check_direction(claim: dict, payload: dict) -> str | None:
    card = METRICS[DIRECTION_KEYS[claim["metric_key"]]]
    section = section_of(payload, card.section)
    if section is None:
        return FORBIDDEN_SECTION
    if claim["unit"] != "direction":
        return UNIT_MISMATCH
    if claim["period"] != "current" or section.get("value") is None or section.get("previous") is None:
        return PERIOD_SWAP
    if claim["ref"] is not None:
        return REF_SWAP
    change = Decimal(str(section["value"])) - Decimal(str(section["previous"]))
    actual = "up" if change > 0 else "down" if change < 0 else "flat"
    return None if claim["value"] == actual else DIRECTION_MISMATCH


def _check_value(claim: dict, payload: dict, values: dict) -> str | None:
    key, period, ref = claim["metric_key"], claim["period"], claim["ref"]
    metric = METRICS[key]
    if section_of(payload, metric.section) is None:
        return FORBIDDEN_SECTION
    if claim["unit"] == "direction" or claim["unit"] != (metric.unit or payload.get("unit")):
        return UNIT_MISMATCH
    if period == "previous" and not metric.has_previous:
        return PERIOD_SWAP
    claimed = Decimal(claim["value"])
    found = values.get((key, period, ref))
    if found is None:
        if metric.ref or ref is not None:
            return REF_SWAP  # an unknown reference, a reference on a single figure, or none on a list
        return PERIOD_SWAP if period == "previous" else VALUE_MISMATCH  # the payload holds no value there
    if _matches(claimed, found[0]):
        return None
    # Diagnosis only (every reason rejects alike): a value of another period, reference or metric, or none at all.
    others = [(k, v) for k, v in values.items() if k != (key, period, ref) and _matches(claimed, v[0])]
    if any(k[0] == key and k[2] == ref for k, _ in others):
        return PERIOD_SWAP
    if any(k[0] == key and k[1] == period for k, _ in others):
        return REF_SWAP
    if others:
        return METRIC_SWAP
    return VALUE_MISMATCH


def _parse(output):
    if isinstance(output, (str, bytes)):
        try:
            return json.loads(output)
        except (ValueError, RecursionError):  # not JSON, not UTF-8, or nested past the parser's depth
            return None
    return output


def verify(output, payload: dict) -> Verdict:
    """Accept the provider's output only if every claim is backed by the payload and every insight by its rule.
    Whatever the provider returned, this answers with a verdict: a malformed output is a rejection, never an error."""
    output = _parse(output)
    if not _schema_ok(output):
        return Verdict(False, SCHEMA_INVALID)
    values = index(payload)
    for insight in output["insights"]:
        for claim in insight["claims"]:
            check = _check_direction if claim["metric_key"] in DIRECTION_KEYS else None
            reason = check(claim, payload) if check else _check_value(claim, payload, values)
            if reason:
                return Verdict(False, reason)
        if not supports(insight["type"], insight["claims"], payload):
            return Verdict(False, UNSUPPORTED_INFERENCE)
    return Verdict(True, None, tuple(output["insights"]))
