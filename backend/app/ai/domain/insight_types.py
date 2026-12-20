"""The fixed insight types and the rule that supports each (AI-001 spec §8.2). Pure: no database, no I/O.

A model may only say what a type's rule proves. Every claim is verified against the payload first (claims.py); the
rule then checks that the verified claims really support the type: the highest loss is the highest, a trend's
direction is the sign of the change, "no activity" holds only when the period's figures are all zero or empty.
"""
from decimal import Decimal

PERIOD_VALUE = "period_value"
TREND = "trend"
HIGHEST_LOSS_ORDER = "highest_loss_order"
TOP_DOWNTIME_CATEGORY = "top_downtime_category"
LOSS_SUMMARY = "loss_summary"
COVERAGE_GAP = "coverage_gap"
NO_ACTIVITY = "no_activity"

INSIGHT_TYPES = frozenset({PERIOD_VALUE, TREND, HIGHEST_LOSS_ORDER, TOP_DOWNTIME_CATEGORY, LOSS_SUMMARY, COVERAGE_GAP, NO_ACTIVITY})

# Cards that have a previous period, so a trend can be claimed for them.
TREND_CARDS = ("cards.produced", "cards.downtime_hours", "cards.completed_orders", "cards.on_time_pct")
CARD_VALUES = TREND_CARDS + ("cards.active_orders", "cards.on_hold_orders", "cards.waiting_demands")


def _unique_max(values: list[Decimal], chosen: Decimal) -> bool:
    return bool(values) and chosen == max(values) and values.count(chosen) == 1


def has_activity(payload: dict) -> bool:
    """Whether anything was recorded in the period. Counts of now (open orders, waiting demands, alerts, orders by
    status) are not activity of the period and do not count."""
    cards = payload["cards"]
    for key in ("produced", "downtime_hours", "completed_orders"):
        card = cards.get(key)
        if card and card["value"] is not None and Decimal(card["value"]) != 0:
            return True
    if payload.get("series") and any(Decimal(p["value"]) != 0 for p in payload["series"]["produced"]):
        return True
    if payload.get("downtime_by_category"):
        return True
    loss = payload.get("loss")
    return bool(loss and loss["orders_count"])


def supports(insight_type: str, claims: list[dict], payload: dict) -> bool:
    """True when the claims (each already verified against the payload) prove the insight type."""
    keys = [(c["metric_key"], c["period"]) for c in claims]
    if insight_type == NO_ACTIVITY:
        return not claims and not has_activity(payload)
    if insight_type == PERIOD_VALUE:
        return len(claims) == 1 and claims[0]["metric_key"] in CARD_VALUES
    if insight_type == TREND:
        cards = {c["metric_key"].removesuffix(".direction") for c in claims}
        if len(claims) != 3 or len(cards) != 1 or (card := cards.pop()) not in TREND_CARDS:
            return False
        return sorted(keys) == sorted([(card, "current"), (card, "previous"), (f"{card}.direction", "current")])
    if insight_type == HIGHEST_LOSS_ORDER:
        if keys != [("orders_loss.total_loss_pct", "current")]:
            return False
        values = {row["ref"]: Decimal(row["total_loss_pct"]) for row in payload["orders_loss"] or []}
        return claims[0]["ref"] in values and _unique_max(list(values.values()), values[claims[0]["ref"]])
    if insight_type == TOP_DOWNTIME_CATEGORY:
        if keys != [("downtime_by_category.hours", "current")]:
            return False
        values = {row["category"]: Decimal(row["hours"]) for row in payload["downtime_by_category"] or []}
        return claims[0]["ref"] in values and _unique_max(list(values.values()), values[claims[0]["ref"]])
    if insight_type == LOSS_SUMMARY:
        metrics = [c["metric_key"] for c in claims]
        return ("loss.total_loss_pct" in metrics and len(set(metrics)) == len(metrics)
                and set(metrics) <= {"loss.total_loss_pct", "loss.waste_pct"} and all(p == "current" for _, p in keys))
    if insight_type == COVERAGE_GAP:
        return keys == [("loss.orders_missing_weights", "current")] and Decimal(payload["loss"]["orders_missing_weights"]) > 0
    return False
