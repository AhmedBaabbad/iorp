"""Production's answer to core/interfaces/production_insights (AI-001): the dashboard's aggregates, nothing identifying.

The cards, the chart, the stops by category and the orders by status come from ProductionDashboard itself, so the
summary matches the board. Each section is built only when `can` allows the permission that governs it on the board
(dashboard_service.py, build()). Work-center names, product types, reason codes, notes, people, record ids, numbers and
links never enter the snapshot; the board's own breakdowns that carry them (output_by_center, scrap_by_reason,
top_products) are left out.

Attention counts are independent COUNTs, not taken from the board's alert list, which holds at most ATTENTION_LIMIT
items per kind. Loss uses the weight-loss rule of the results overview (total_loss_pct and waste_pct, by net weight,
weighted over the orders completed in the period); scrap_rate is not part of the contract.

Read only: nothing is added, changed or committed.
"""
import random
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.core.dashboard import Dashboard, Period, window
from app.core.interfaces.production_insights import (
    CONTRACT_VERSION, ORDERS_LOSS_LIMIT, AttentionCounts, CardValue, CategoryHours, InsightsCards, InsightsPeriod, InsightsResult,
    InsightsSeries, OrderLoss, OrderRef, PeriodLoss, ProductionInsightsSnapshot, SeriesPoint, StatusCount,
)
from app.core.units import UNITS
from app.production.application.dashboard_service import OPEN_ORDER, ProductionDashboard
from app.production.application.result_service import weight_loss_missing, weight_losses
from app.production.domain import permissions as P
from app.production.domain.enums import DowntimeCategory, DowntimeStatus, ProductionOrderStatus
from app.production.domain.result_rules import _pct
from app.production.infrastructure.models import DowntimeEvent, ProductionDemand, ProductionOrder, ProductionOrderStatusHistory

ZERO = Decimal(0)
_CATEGORIES = {c.value for c in DowntimeCategory}
_STATUSES = {s.value for s in ProductionOrderStatus}


def _card(board: Dashboard, key: str):
    return next((c for c in board.cards if c.key == key), None)


def _pair(board: Dashboard, key: str) -> CardValue | None:
    found = _card(board, key)
    return CardValue(value=found.value, previous=found.previous) if found else None


def _count(board: Dashboard, key: str) -> int | None:
    found = _card(board, key)
    return int(found.value) if found and found.value is not None else None


def _breakdown(board: Dashboard, key: str):
    return next((b for b in board.breakdowns if b.key == key), None)


class ProductionInsights:
    def snapshot(self, db, organization_id, period: Period, can) -> InsightsResult:
        w = window(period)
        board = ProductionDashboard(db, organization_id, can).build(period)
        results, downtime, orders, demands = can(P.RESULTS_READ), can(P.DOWNTIME_READ), can(P.ORDERS_READ), can(P.DEMANDS_READ)

        produced = _card(board, "produced") if results else None
        # The unit is a code of the shared list or the production part is left out (an old line may hold free text).
        unit = produced.unit if produced is not None and produced.unit in UNITS else None
        series = next((s for s in board.series if s.key == "produced"), None) if unit else None

        stops = _breakdown(board, "downtime_by_category") if downtime else None
        statuses = _breakdown(board, "orders_by_status") if orders else None
        loss, orders_loss, refs = self._loss(db, organization_id, w) if results else (None, None, {})

        snapshot = ProductionInsightsSnapshot(
            contract_version=CONTRACT_VERSION,
            period=InsightsPeriod(key=period, start=w.start, end=w.end - timedelta(days=1), previous_start=w.previous_start),
            unit=unit,
            cards=InsightsCards(
                produced=_pair(board, "produced") if unit else None,
                downtime_hours=_pair(board, "downtime") if downtime else None,
                completed_orders=_pair(board, "completed_orders") if orders else None,
                on_time_pct=_pair(board, "on_time") if orders else None,
                active_orders=_count(board, "active_orders") if orders else None,
                on_hold_orders=_count(board, "on_hold") if orders else None,
                waiting_demands=_count(board, "waiting_demands") if demands else None,
            ),
            series=InsightsSeries(produced=tuple(SeriesPoint(date=p.date, value=p.value) for p in series.points)) if series else None,
            downtime_by_category=tuple(CategoryHours(category=i.key, hours=i.value) for i in stops.items if i.key in _CATEGORIES)
            if stops else None,
            orders_by_status=tuple(StatusCount(status=i.key, count=int(i.value)) for i in statuses.items if i.key in _STATUSES)
            if statuses else None,
            attention_counts=self._attention(db, organization_id, w, downtime, orders, demands),
            loss=loss,
            orders_loss=orders_loss,
        )
        return InsightsResult(snapshot=snapshot, refs=refs)

    @staticmethod
    def _attention(db, org, w, downtime: bool, orders: bool, demands: bool) -> AttentionCounts:
        def count(model, *where) -> int:
            return db.scalar(select(func.count(model.id)).where(model.organization_id == org, *where)) or 0
        return AttentionCounts(
            open_downtime=count(DowntimeEvent, DowntimeEvent.status == DowntimeStatus.OPEN) if downtime else None,
            overdue_orders=count(ProductionOrder, ProductionOrder.status.in_(OPEN_ORDER), ProductionOrder.planned_end_date < w.today)
            if orders else None,
            waiting_demands=count(ProductionDemand, ProductionDemand.status == "ready_for_planning") if demands else None,
        )

    @staticmethod
    def _loss(db, org, w):
        completed = set(db.scalars(select(ProductionOrderStatusHistory.production_order_id).where(
            ProductionOrderStatusHistory.organization_id == org, ProductionOrderStatusHistory.to_status == ProductionOrderStatus.COMPLETED.value,
            ProductionOrderStatusHistory.created_at >= w.at(w.start), ProductionOrderStatusHistory.created_at < w.at(w.end))))
        weighed = []  # (order id, number, weight summary), orders whose weights are complete
        for order_id, (number, weight) in weight_losses(db, org, completed).items():
            if not weight_loss_missing(weight):
                weighed.append((order_id, number, weight))
        planned = sum((wt["planned_weight_kg"] for _, _, wt in weighed), ZERO)
        total = sum((wt["total_loss_kg"] for _, _, wt in weighed), ZERO)
        waste = sum((wt["waste_weight_kg"] for _, _, wt in weighed), ZERO)
        loss = PeriodLoss(orders_count=len(completed), orders_with_weights=len(weighed), orders_missing_weights=len(completed) - len(weighed),
                          planned_kg=planned, total_loss_kg=total, waste_kg=waste, total_loss_pct=_pct(total, planned), waste_pct=_pct(waste, planned))
        # Highest loss first; ties in a fresh random order on every request, so the surrogate number says nothing of the order.
        ranked = sorted(random.SystemRandom().sample(weighed, len(weighed)), key=lambda row: row[2]["total_loss_pct"], reverse=True)
        refs, rows = {}, []
        for n, (order_id, number, weight) in enumerate(ranked[:ORDERS_LOSS_LIMIT], start=1):
            ref = f"Order {n}"
            refs[ref] = OrderRef(id=order_id, number=number)
            rows.append(OrderLoss(ref=ref, total_loss_pct=weight["total_loss_pct"], waste_pct=weight["waste_pct"],
                                  exceeds_planned_weight=weight["exceeds_planned_weight"]))
        return loss, tuple(rows), refs
