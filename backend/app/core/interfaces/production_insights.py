"""What production lets AI read about a period (AI-001, ADR-011): aggregates only, the allowlist of the spec §3.1.

Production owns the data and registers the source in main.py; the AI module reads it here and nowhere else.
`snapshot()` returns two separate things: the snapshot, the only thing that may leave IORP, and `refs`, the table
that maps the surrogate "Order n" back to a real order. `refs` is never sent and never stored.

Every object is frozen and holds numbers, dates, booleans or values of a fixed set (a unit code, a downtime category,
an order status, a period key, "Order n"): no free text. A section the user may not read is None, not zero.
Adding a field needs the spec, the field test (tests/production/test_production_insights_contract.py) and Ahmed.
"""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.core.dashboard import Period

CONTRACT_VERSION = "1"
ORDERS_LOSS_LIMIT = 20


@dataclass(frozen=True)
class InsightsPeriod:
    key: Period
    start: date
    end: date  # the last day of the period, inclusive
    previous_start: date


@dataclass(frozen=True)
class CardValue:
    value: Decimal | None
    previous: Decimal | None


@dataclass(frozen=True)
class InsightsCards:
    produced: CardValue | None
    downtime_hours: CardValue | None
    completed_orders: CardValue | None
    on_time_pct: CardValue | None
    active_orders: int | None
    on_hold_orders: int | None
    waiting_demands: int | None


@dataclass(frozen=True)
class SeriesPoint:
    date: date
    value: Decimal


@dataclass(frozen=True)
class InsightsSeries:
    produced: tuple[SeriesPoint, ...]


@dataclass(frozen=True)
class CategoryHours:
    category: str  # a DowntimeCategory value
    hours: Decimal


@dataclass(frozen=True)
class StatusCount:
    status: str  # a ProductionOrderStatus value
    count: int


@dataclass(frozen=True)
class AttentionCounts:
    open_downtime: int | None
    overdue_orders: int | None
    waiting_demands: int | None


@dataclass(frozen=True)
class PeriodLoss:
    """Orders completed in the period; weights added only over the orders whose weights are complete."""
    orders_count: int
    orders_with_weights: int
    orders_missing_weights: int
    planned_kg: Decimal
    total_loss_kg: Decimal
    waste_kg: Decimal
    total_loss_pct: Decimal | None  # weighted: total_loss_kg / planned_kg, not an average of percentages
    waste_pct: Decimal | None


@dataclass(frozen=True)
class OrderLoss:
    ref: str  # "Order n"
    total_loss_pct: Decimal
    waste_pct: Decimal
    exceeds_planned_weight: bool


@dataclass(frozen=True)
class ProductionInsightsSnapshot:
    contract_version: str
    period: InsightsPeriod
    unit: str | None
    cards: InsightsCards
    series: InsightsSeries | None
    downtime_by_category: tuple[CategoryHours, ...] | None
    orders_by_status: tuple[StatusCount, ...] | None
    attention_counts: AttentionCounts
    loss: PeriodLoss | None
    orders_loss: tuple[OrderLoss, ...] | None


@dataclass(frozen=True)
class OrderRef:
    id: UUID
    number: str


@dataclass(frozen=True)
class InsightsResult:
    snapshot: ProductionInsightsSnapshot
    refs: dict[str, OrderRef]


class ProductionInsightsSource(Protocol):
    def snapshot(self, db, organization_id: UUID, period: Period, can: Callable[[str], bool]) -> InsightsResult: ...


_provider: ProductionInsightsSource | None = None


def register_production_insights(provider: ProductionInsightsSource) -> None:
    global _provider
    _provider = provider


def production_insights() -> ProductionInsightsSource:
    if _provider is None:
        raise RuntimeError("Production insights source unavailable")
    return _provider
