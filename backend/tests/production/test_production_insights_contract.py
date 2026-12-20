"""AI-001 spec §9.2: the production insights contract is the allowlist. Its fields, its value types, the canary (no
user-entered text, number or record id reaches the snapshot), the weighted loss metric, independent attention counts,
read-only, and each section only with the permission that governs it on the dashboard (§3.4)."""
import dataclasses
import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.ai.application.payload import build_payload
from app.core.interfaces.production_insights import production_insights
from app.core.units import UNITS
from app.production.domain.enums import DowntimeCategory, ProductionOrderStatus
from app.production.infrastructure.models import (
    DowntimeEvent, ProductionOrder, ProductionOrderStatusHistory, ProductionResultEntry, WasteRecord, WorkCenter,
)
from tests.insights_world import ALL_READS, build_floor, can

ALLOWED_FIELDS = {
    "contract_version", "period", "key", "start", "end", "previous_start", "unit", "cards", "produced", "downtime_hours",
    "completed_orders", "on_time_pct", "active_orders", "on_hold_orders", "waiting_demands", "value", "previous", "series",
    "date", "downtime_by_category", "category", "hours", "orders_by_status", "status", "count", "attention_counts",
    "open_downtime", "overdue_orders", "loss", "orders_count", "orders_with_weights", "orders_missing_weights", "planned_kg",
    "total_loss_kg", "waste_kg", "total_loss_pct", "waste_pct", "orders_loss", "ref", "exceeds_planned_weight",
}
PERIOD_KEYS = {"1w", "1m", "3m", "6m", "ytd", "1y"}
FIXED_TEXT = set(UNITS) | {c.value for c in DowntimeCategory} | {s.value for s in ProductionOrderStatus} | PERIOD_KEYS | {"1"}


@pytest.fixture
def floor(db, test_org, test_user):
    return build_floor(db, test_org, test_user)


def _snapshot(db, org, permissions=ALL_READS, period="3m"):
    return production_insights().snapshot(db, org.id, period, can(permissions))


def _field_names(value) -> set[str]:
    names = set()
    if dataclasses.is_dataclass(value):
        for field in dataclasses.fields(value):
            names.add(field.name)
            names |= _field_names(getattr(value, field.name))
    elif isinstance(value, (list, tuple)):
        for item in value:
            names |= _field_names(item)
    return names


def _leaves(value):
    if dataclasses.is_dataclass(value):
        for field in dataclasses.fields(value):
            yield from _leaves(getattr(value, field.name))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _leaves(item)
    else:
        yield value


def test_fields_are_exactly_the_allowlist(db, test_org, floor):
    assert _field_names(_snapshot(db, test_org).snapshot) == ALLOWED_FIELDS


def test_every_value_is_a_number_a_date_a_flag_or_a_fixed_code(db, test_org, floor):
    for leaf in _leaves(_snapshot(db, test_org).snapshot):
        if isinstance(leaf, str):
            assert leaf in FIXED_TEXT or re.fullmatch(r"Order \d+", leaf), leaf
        else:
            assert leaf is None or isinstance(leaf, (Decimal, int, bool, date)), (type(leaf), leaf)
            assert not isinstance(leaf, UUID)


def test_canary_and_record_ids_never_reach_the_snapshot(db, test_org, floor):
    result = _snapshot(db, test_org)
    sent = json.dumps(build_payload(result.snapshot), ensure_ascii=False)
    assert floor.canary not in sent
    for record in (floor.heavy, floor.light, floor.unknown, floor.late, floor.center, floor.customer):
        assert str(record.id) not in sent and record.id.hex not in sent
    # The refs table (never sent) holds exactly the order's id and number, so relinking works (spec §5, N-08).
    by_id = {ref.id: ref for ref in result.refs.values()}
    assert set(by_id) == {floor.heavy.id, floor.light.id}
    for order in (floor.heavy, floor.light):
        assert by_id[order.id].number == order.production_order_number and floor.canary in by_id[order.id].number
    assert all({f.name for f in dataclasses.fields(ref)} == {"id", "number"} for ref in result.refs.values())


def test_loss_is_weighted_by_net_weight_over_complete_orders(db, test_org, floor):
    result = _snapshot(db, test_org)
    loss = result.snapshot.loss
    assert (loss.orders_count, loss.orders_with_weights, loss.orders_missing_weights) == (3, 2, 1)
    assert (loss.planned_kg, loss.total_loss_kg, loss.waste_kg) == (Decimal(1500), Decimal(90), Decimal(30))
    assert (loss.total_loss_pct, loss.waste_pct) == (Decimal("6.00"), Decimal("2.00"))  # not the mean of 8 % and 2 %
    rows = result.snapshot.orders_loss
    assert [(r.ref, r.total_loss_pct, r.waste_pct) for r in rows] == [("Order 1", Decimal("8.00"), Decimal("3.00")),
                                                                      ("Order 2", Decimal("2.00"), Decimal("0.00"))]
    assert result.refs["Order 1"].id == floor.heavy.id and result.refs["Order 2"].id == floor.light.id


def test_order_loss_is_limited_to_twenty_and_ties_carry_no_order(db, test_org, test_user):
    for _ in range(11):
        build_floor(db, test_org, test_user, open_stops=0)  # 22 weighed orders, eleven pairs with equal losses
    result = _snapshot(db, test_org)
    assert len(result.snapshot.orders_loss) == 20 and len(result.refs) == 20
    assert result.snapshot.loss.orders_count == 33
    assert [r.ref for r in result.snapshot.orders_loss] == [f"Order {n}" for n in range(1, 21)]
    losses = [r.total_loss_pct for r in result.snapshot.orders_loss]
    assert losses == sorted(losses, reverse=True)


def test_attention_counts_are_independent_counts_not_the_capped_alert_list(db, test_org, floor):
    counts = _snapshot(db, test_org).snapshot.attention_counts
    assert counts.open_downtime == 12  # the board lists at most 10
    assert (counts.overdue_orders, counts.waiting_demands) == (1, 1)


def test_snapshot_is_read_only(db, test_org, floor, monkeypatch):
    tables = (ProductionOrder, ProductionResultEntry, WasteRecord, DowntimeEvent, ProductionOrderStatusHistory, WorkCenter)
    before = [db.scalar(select(func.count()).select_from(t)) for t in tables]

    def no_commit():
        raise AssertionError("the insights contract must not commit")
    monkeypatch.setattr(db, "commit", no_commit)
    _snapshot(db, test_org)
    assert [db.scalar(select(func.count()).select_from(t)) for t in tables] == before
    assert not db.new and not db.dirty and not db.deleted


def test_each_section_needs_the_permission_that_governs_it(db, test_org, floor):
    only_stops = _snapshot(db, test_org, {"production:downtime_events:read"}).snapshot
    assert only_stops.cards.downtime_hours is not None and only_stops.downtime_by_category
    assert only_stops.attention_counts.open_downtime == 12
    assert (only_stops.cards.produced, only_stops.cards.completed_orders, only_stops.cards.on_time_pct, only_stops.cards.active_orders,
            only_stops.cards.on_hold_orders, only_stops.cards.waiting_demands) == (None,) * 6
    assert (only_stops.unit, only_stops.series, only_stops.orders_by_status, only_stops.loss, only_stops.orders_loss) == (None,) * 5
    assert (only_stops.attention_counts.overdue_orders, only_stops.attention_counts.waiting_demands) == (None, None)
    results = _snapshot(db, test_org, {"production:results:read"})
    assert results.snapshot.loss is not None and results.snapshot.cards.produced is not None and results.refs
    assert (results.snapshot.cards.downtime_hours, results.snapshot.downtime_by_category, results.snapshot.orders_by_status,
            results.snapshot.cards.completed_orders) == (None,) * 4
    nothing = _snapshot(db, test_org, set())
    assert nothing.refs == {} and nothing.snapshot.loss is None and nothing.snapshot.cards.produced is None


def test_a_unit_outside_the_shared_list_drops_the_production_part(db, test_org, test_user):
    center = WorkCenter(organization_id=test_org.id, code="WC-X", name="X")
    db.add(center)
    db.flush()
    now = datetime.now(timezone.utc)
    order = ProductionOrder(organization_id=test_org.id, production_order_number="PO-X", work_center_id=center.id, product_type="x",
                            planned_quantity=Decimal(5), unit="bales", status="in_progress", planned_start_date=now.date(),
                            planned_end_date=now.date() + timedelta(days=3), created_by_user_id=test_user.id)
    db.add(order)
    db.flush()
    db.add(ProductionResultEntry(organization_id=test_org.id, production_order_id=order.id, disposition="stock_good", quantity=Decimal(5),
                                 unit="bales", counts_as_loss=False, entry_type="original", created_by_user_id=test_user.id, created_at=now))
    db.commit()
    snapshot = _snapshot(db, test_org).snapshot
    assert (snapshot.unit, snapshot.cards.produced, snapshot.series) == (None, None, None)


def test_weight_losses_return_only_the_organizations_orders_for_mixed_ids(db, isolated_tenants):
    """N-12: ids of two organizations in one call; only the asking organization's orders come back."""
    from app.production.application.result_service import weight_losses
    d = isolated_tenants
    floor_a = build_floor(db, d["org_a"], d["user_a"], open_stops=0)
    floor_b = build_floor(db, d["org_b"], d["user_b"], open_stops=0)
    mixed = [floor_a.heavy.id, floor_b.heavy.id, floor_a.light.id, floor_b.light.id]
    found = weight_losses(db, d["org_a"].id, mixed)
    assert set(found) == {floor_a.heavy.id, floor_a.light.id}
    assert found[floor_a.heavy.id][1]["total_loss_pct"] == Decimal("8.00")
    assert set(weight_losses(db, d["org_b"].id, mixed)) == {floor_b.heavy.id, floor_b.light.id}
    assert weight_losses(db, d["org_a"].id, [floor_b.heavy.id]) == {}
