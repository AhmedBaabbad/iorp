"""AI-001 spec §6.3 without concurrency (SQLite; the concurrent proof is tests/ai/test_ai_cost_cap_concurrency.py):
what a row counts for, the reservation against spent + reserved, the stale reservation, the idempotent settlement,
the single correction and the month it counts in."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.ai.application import budget
from app.ai.domain import usage as U
from app.ai.infrastructure.models import AiUsageEvent
from app.ai.providers.base import Price
from tests.ai.ai_world import events, switch_on

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _row(org, user):
    return dict(organization_id=org.id, user_id=user.id, feature=U.FEATURE, period_key="3m", language="ar",
                prompt_version="production_insights_v1", contract_version="1", sections=["results"], orders_sent=1,
                payload_sha256="a" * 64, provider="fake")


def test_max_cost_is_input_bytes_and_output_limit_at_the_price():
    price = Price(Decimal("0.000010"), Decimal("0.000030"))
    assert budget.max_cost(1000, price, 1024) == Decimal("0.040720")
    assert budget.actual_cost(price, 100, 10) == Decimal("0.001300")
    assert budget.actual_cost(price, None, 10) is None
    assert budget.month_start(NOW) == datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_a_reservation_counts_spent_and_reserved_together(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal(3))
    first = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    second = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    assert (first.status, second.status) == (U.PENDING, U.PENDING)
    assert budget.totals(db, test_org.id, budget.month_start(NOW)) == (Decimal(2), Decimal(0))
    budget.settle(db, test_org.id, first.event_id, U.SUCCEEDED, cost=Decimal("0.5"), now=NOW)
    assert budget.totals(db, test_org.id, budget.month_start(NOW)) == (Decimal(1), Decimal("0.5"))
    # 0.5 spent + 1 reserved + 1.5 asked = 3: exactly the cap is allowed, a cent more is not.
    assert budget.reserve(db, _row(test_org, test_user), Decimal("1.5"), timeout_seconds=20, now=NOW).status == U.PENDING
    refused = budget.reserve(db, _row(test_org, test_user), Decimal("0.000001"), timeout_seconds=20, now=NOW)
    assert refused.status == U.COST_CAP_REACHED
    row = db.get(AiUsageEvent, refused.event_id)
    assert (row.reserved_cost, row.cost_actual, row.cost_provisional, row.payload_sha256) == (None, None, None, "a" * 64)


def test_a_stale_reservation_counts_until_the_next_reservation_settles_it(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal(2))
    stale = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    # Within timeout + 60 s it is still in flight: it stays reserved.
    later = NOW + timedelta(seconds=80)
    assert budget.reserve(db, _row(test_org, test_user), Decimal("1.5"), timeout_seconds=20, now=later).status == U.COST_CAP_REACHED
    assert db.get(AiUsageEvent, stale.event_id).status == U.PENDING
    # Past timeout + 60 s the next reservation settles it at its reserved cost; that cost still counts.
    much_later = NOW + timedelta(seconds=81)
    assert budget.reserve(db, _row(test_org, test_user), Decimal("1.5"), timeout_seconds=20, now=much_later).status == U.COST_CAP_REACHED
    db.expire_all()
    expired = db.get(AiUsageEvent, stale.event_id)
    assert (expired.status, expired.cost_provisional, expired.cost_actual) == (U.RESERVATION_EXPIRED, Decimal(1), None)
    assert expired.settled_at is not None
    assert budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=much_later).status == U.PENDING


def test_a_late_result_after_a_stale_settlement_is_idempotent_and_corrects_once(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal(10))
    late = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW + timedelta(minutes=5))
    assert budget.settle(db, test_org.id, late.event_id, U.SUCCEEDED, cost=Decimal("0.25"), model="fake-1") is False
    db.expire_all()
    row = db.get(AiUsageEvent, late.event_id)
    assert (row.status, row.model, row.cost_provisional, row.cost_actual) == (U.RESERVATION_EXPIRED, None, Decimal(1), Decimal("0.25"))
    corrected_at, settled_at = row.cost_corrected_at, row.settled_at
    assert corrected_at is not None
    # The same result arriving again changes nothing.
    assert budget.settle(db, test_org.id, late.event_id, U.SUCCEEDED, cost=Decimal("0.75")) is False
    assert budget.correct(db, test_org.id, late.event_id, Decimal("0.75")) is False
    db.expire_all()
    row = db.get(AiUsageEvent, late.event_id)
    assert (row.status, row.cost_actual, row.cost_corrected_at, row.settled_at) == (U.RESERVATION_EXPIRED, Decimal("0.25"), corrected_at, settled_at)


def test_a_correction_counts_in_the_rows_own_month(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal(10))
    november = datetime(2026, 11, 30, 23, 59, tzinfo=timezone.utc)
    old = budget.reserve(db, _row(test_org, test_user), Decimal(2), timeout_seconds=20, now=november)
    budget.settle(db, test_org.id, old.event_id, U.PROVIDER_TIMEOUT, cost=None, now=november)
    assert budget.totals(db, test_org.id, budget.month_start(november)) == (Decimal(0), Decimal(2))
    assert budget.correct(db, test_org.id, old.event_id, Decimal("0.5"), now=NOW) is True
    assert budget.totals(db, test_org.id, budget.month_start(NOW)) == (Decimal(0), Decimal(0))
    assert budget.totals(db, test_org.id, budget.month_start(november)) == (Decimal(0), Decimal("0.5"))


def test_settled_rows_are_never_settled_twice(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal(10))
    done = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    assert budget.settle(db, test_org.id, done.event_id, U.OUTPUT_REJECTED, cost=Decimal("0.4"), reject_reason="metric_swap",
                         claims_check=U.CLAIMS_FAILED) is True
    assert budget.settle(db, test_org.id, done.event_id, U.SUCCEEDED, cost=Decimal("0.9")) is False
    [row] = events(db, test_org)
    assert (row.status, row.cost_actual, row.reject_reason, row.cost_corrected_at) == (U.OUTPUT_REJECTED, Decimal("0.4"), "metric_swap", None)


def test_a_settlement_of_another_organization_touches_nothing(db, test_org, test_user, isolated_tenants):
    d = isolated_tenants
    switch_on(db, test_org, test_user, cap=Decimal(10))
    mine = budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW)
    assert budget.settle(db, d["org_a"].id, mine.event_id, U.SUCCEEDED, cost=Decimal("0.1")) is False
    assert db.get(AiUsageEvent, mine.event_id).status == U.PENDING
