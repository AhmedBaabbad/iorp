"""AI-001 spec §9.7: the monthly cap is a hard limit under concurrency (RUN_POSTGRES_TESTS: SQLite has no FOR UPDATE).

Requests run on threads, each with its own session, against a disposable PostgreSQL schema. The invariant, checked from
an independent session at every provider call and at the end: counted + reserved <= cap. Overlaps are ordered for
real: one session holds the organization lock while the two competing transitions queue behind it in a chosen order
(each seen waiting on the lock in pg_stat_activity), then it lets go.
"""
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.ai.application import budget, insights
from app.ai.application.payload import build_payload
from app.ai.domain import usage as U
from app.ai.infrastructure.models import AiOrganizationSettings, AiUsageEvent
from app.ai.providers.fake import FakeProvider
from app.core.config import settings
from app.core.db import Base, engine
from app.core.interfaces.production_insights import production_insights
from app.core.security import hash_password
from app.foundation.infrastructure.models import Organization, User
from app.main import app  # noqa: F401  registers every table
from tests.ai.ai_world import PRICED, tenant
from tests.insights_world import build_floor, can

pytestmark = pytest.mark.skipif(os.environ.get("RUN_POSTGRES_TESTS") != "1", reason="Isolated PostgreSQL opt-in")

M = Decimal("1.000000")  # one request's reservation, in the tests that drive the budget directly
NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def pg():
    schema = "test_ai_budget_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    isolated = sa.create_engine(engine.url, pool_size=12, connect_args={"options": f"-csearch_path={schema}"})
    try:
        Base.metadata.create_all(isolated)
        yield sessionmaker(bind=isolated, expire_on_commit=False)
    finally:
        isolated.dispose()
        with engine.begin() as connection:
            connection.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))


def _organization(Session, cap):
    with Session() as db:
        org = Organization(name="AI budget", code=f"AI-{uuid4().hex[:6]}", status="active", timezone="UTC")
        db.add(org)
        db.flush()
        user = User(organization_id=org.id, full_name="Planner", email=f"{uuid4().hex[:8]}@example.test",
                    password_hash=hash_password("Test1234!"), status="active")
        db.add(user)
        db.flush()
        db.add(AiOrganizationSettings(organization_id=org.id, enabled=True, monthly_cost_cap=cap, changed_by=user.id,
                                      change_reason="concurrency test"))
        db.commit()
        return org, user


def _invariant(Session, org_id, cap, now=None):
    with Session() as db:
        reserved, spent = budget.totals(db, org_id, budget.month_start(now or datetime.now(timezone.utc)))
    assert spent + reserved <= cap, (spent, reserved, cap)
    return reserved, spent


def _row(org, user):
    return dict(organization_id=org.id, user_id=user.id, feature=U.FEATURE, period_key="3m", language="ar",
                prompt_version="production_insights_v1", contract_version="1", sections=["results"], orders_sent=1,
                payload_sha256="b" * 64, provider="fake")


def _rows(Session, org_id):
    with Session() as db:
        return db.query(AiUsageEvent).filter(AiUsageEvent.organization_id == org_id).order_by(AiUsageEvent.created_at).all()


def _run(*targets):
    errors, threads = [], []
    for target in targets:
        def body(target=target):
            try:
                target()
            except BaseException as error:  # noqa: BLE001 - surfaced by the test below
                errors.append(error)
        threads.append(threading.Thread(target=body, daemon=True))  # a stuck transition fails the test, never hangs it
    for thread in threads:
        thread.start()
    return threads, errors


def _join(threads, errors):
    for thread in threads:
        thread.join(60)
    assert not [t for t in threads if t.is_alive()], "a transition never finished"
    assert not errors, errors


def _waiting_on_lock(count):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with engine.connect() as admin:
            waiting = admin.scalar(sa.text("SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' AND datname = current_database()"))
        if waiting >= count:
            return
        time.sleep(0.02)
    raise AssertionError(f"expected {count} transitions waiting on the organization lock")


# 1. Six concurrent requests against a cap of three requests: exactly three calls -------------------------------------

def test_six_concurrent_requests_against_three_reservations_make_exactly_three_calls(pg, monkeypatch):
    monkeypatch.setattr(settings, "ai_enabled", True)
    org, user = _organization(pg, Decimal(0))
    with pg() as db:
        build_floor(db, db.get(Organization, org.id), db.get(User, user.id))
        payload = build_payload(production_insights().snapshot(db, org.id, "3m", can()).snapshot)
    max_cost = insights.reservation_cost(payload, FakeProvider(price=PRICED))
    cap = 3 * max_cost
    with pg() as db:
        db.query(AiOrganizationSettings).filter_by(organization_id=org.id).update({"monthly_cost_cap": cap})
        db.commit()

    reserved = threading.Semaphore(0)
    real_reserve = budget.reserve

    def counted_reserve(*args, **kwargs):
        try:
            return real_reserve(*args, **kwargs)
        finally:
            reserved.release()
    monkeypatch.setattr(insights.budget, "reserve", counted_reserve)

    together = threading.Barrier(3, timeout=30)
    all_reserved = threading.Event()

    def hold():  # every admitted request reaches the provider while the other two are still pending
        _invariant(pg, org.id, cap)
        together.wait()
        assert all_reserved.wait(30), "the refused requests never reserved"

    provider = FakeProvider(price=PRICED, on_call=hold)
    start = threading.Barrier(6, timeout=30)
    outcomes = []

    def request():
        start.wait()
        with pg() as db:
            outcomes.append(insights.generate(db, tenant(org, user), "3m", "ar", provider=provider).status)

    threads, errors = _run(*[request] * 6)
    for _ in range(6):
        assert reserved.acquire(timeout=60)
    all_reserved.set()
    _join(threads, errors)

    assert provider.calls == 3
    assert sorted(outcomes) == sorted([U.SUCCEEDED] * 3 + [U.COST_CAP_REACHED] * 3)
    rows = _rows(pg, org.id)
    assert sorted(r.status for r in rows) == sorted([U.SUCCEEDED] * 3 + [U.COST_CAP_REACHED] * 3)
    assert not [r for r in rows if r.status == U.PENDING]
    for r in rows:  # 7. an actual cost above its reservation fails the test
        if r.status == U.SUCCEEDED:
            assert r.reserved_cost == max_cost and Decimal(0) < r.cost_actual <= r.reserved_cost
    reserved_now, spent = _invariant(pg, org.id, cap)
    assert reserved_now == 0 and spent == sum(r.cost_actual for r in rows if r.cost_actual)


# 2 and 3. A settlement and a new reservation overlapping, in both lock orders ----------------------------------------

def _overlap(pg, cap, settle_first):
    org, user = _organization(pg, cap)
    with pg() as db:
        a = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW)
    assert a.status == U.PENDING
    results = {}

    def settle_a():
        with pg() as db:
            results["settled"] = budget.settle(db, org.id, a.event_id, U.SUCCEEDED, cost=M / 2, now=NOW)

    def reserve_b():
        with pg() as db:
            results["b"] = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW).status

    holder = pg()
    threads, errors, more, more_errors = [], [], [], []
    try:
        budget.lock(holder, org.id)  # holds the organization lock: both transitions queue behind it, in this order
        first, second = (settle_a, reserve_b) if settle_first else (reserve_b, settle_a)
        threads, errors = _run(first)
        _waiting_on_lock(1)
        more, more_errors = _run(second)
        _waiting_on_lock(2)
        _invariant(pg, org.id, cap, NOW)
    finally:
        holder.rollback()
        holder.close()
    _join(threads + more, errors + more_errors)
    assert results["settled"] is True
    return results["b"], _invariant(pg, org.id, cap, NOW)


@pytest.mark.parametrize("settle_first", [True, False], ids=["settle-first", "reserve-first"])
def test_a_settlement_overlapping_a_reservation_never_mixes_spent_and_reserved(pg, settle_first):
    b, (reserved, spent) = _overlap(pg, 2 * M, settle_first)
    assert b == U.PENDING  # admitted either way: on A's actual cost, or on A's full reservation
    assert (reserved, spent) == (M, M / 2)  # after both: A's actual ½ spent, B's 1 reserved


@pytest.mark.parametrize("settle_first, admitted", [(True, U.PENDING), (False, U.COST_CAP_REACHED)], ids=["settle-first", "reserve-first"])
def test_a_reservation_beyond_the_cap_during_a_settlement(pg, settle_first, admitted):
    b, (reserved, spent) = _overlap(pg, Decimal("1.5") * M, settle_first)
    assert b == admitted  # refused while A still holds its full reservation, admitted once A settled at ½
    assert spent == M / 2 and reserved == (M if admitted == U.PENDING else 0)


# 4. A stale reservation counts until the next reservation settles it --------------------------------------------------

def test_a_stale_reservation_counts_until_settled_by_the_next_reservation(pg):
    org, user = _organization(pg, Decimal(2) * M)
    with pg() as db:
        stale = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW)
    assert _invariant(pg, org.id, 2 * M, NOW) == (M, 0)
    with pg() as db:
        refused = budget.reserve(db, _row(org, user), Decimal("1.5") * M, timeout_seconds=20, now=NOW + timedelta(seconds=81))
    assert refused.status == U.COST_CAP_REACHED  # the expired reservation still counts, now as spent
    [expired] = [r for r in _rows(pg, org.id) if r.id == stale.event_id]
    assert (expired.status, expired.cost_provisional, expired.cost_actual) == (U.RESERVATION_EXPIRED, M, None)
    assert _invariant(pg, org.id, 2 * M, NOW) == (0, M)


# 5. A late result after the stale settlement is idempotent, and its cost is corrected once ----------------------------

def test_a_late_result_is_idempotent_and_corrects_the_cost_once_even_when_it_races_itself(pg):
    org, user = _organization(pg, Decimal(10) * M)
    with pg() as db:
        late = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW)
        budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW + timedelta(minutes=5))
    answers = []

    def deliver(cost):
        with pg() as db:
            answers.append(budget.settle(db, org.id, late.event_id, U.SUCCEEDED, cost=cost, model="fake-1"))
    threads, errors = _run(lambda: deliver(M / 4), lambda: deliver(M / 4))
    _join(threads, errors)
    assert answers == [False, False]  # UPDATE ... WHERE status = 'pending' touched nothing: the request answers timeout
    [row] = [r for r in _rows(pg, org.id) if r.id == late.event_id]
    assert (row.status, row.model, row.cost_provisional, row.cost_actual) == (U.RESERVATION_EXPIRED, None, M, M / 4)
    corrected_at = row.cost_corrected_at
    assert corrected_at is not None
    with pg() as db:
        assert budget.correct(db, org.id, late.event_id, M) is False
    [row] = [r for r in _rows(pg, org.id) if r.id == late.event_id]
    assert (row.cost_actual, row.cost_corrected_at) == (M / 4, corrected_at)


def test_concurrent_settlements_of_one_pending_row_apply_once(pg):
    org, user = _organization(pg, Decimal(10) * M)
    with pg() as db:
        pending = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW)
    answers = []

    def deliver(cost):
        with pg() as db:
            answers.append(budget.settle(db, org.id, pending.event_id, U.SUCCEEDED, cost=cost, now=NOW))
    threads, errors = _run(*[lambda: deliver(M / 2)] * 4)
    _join(threads, errors)
    assert sorted(answers) == [False, False, False, True]
    assert _invariant(pg, org.id, Decimal(10) * M, NOW) == (0, M / 2)


# 6. A correction counts in its original month --------------------------------------------------------------------------

def test_a_correction_counts_in_its_original_month(pg):
    org, user = _organization(pg, Decimal(10) * M)
    november = datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc)
    with pg() as db:
        old = budget.reserve(db, _row(org, user), 2 * M, timeout_seconds=20, now=november)
        budget.settle(db, org.id, old.event_id, U.PROVIDER_TIMEOUT, cost=None, now=november)
        assert budget.correct(db, org.id, old.event_id, M / 2, now=NOW) is True
    assert _invariant(pg, org.id, Decimal(10) * M, NOW) == (0, 0)
    assert _invariant(pg, org.id, Decimal(10) * M, november) == (0, M / 2)


# B-01 (Codex, PR #59): lowering the cap takes the same lock, so it never slips under a reservation ---------------------

@pytest.mark.parametrize("lower_first", [True, False], ids=["lower-first", "reserve-first"])
def test_lowering_the_cap_and_a_reservation_overlapping_keep_the_invariant(pg, lower_first):
    from app.ai.application import settings as ai_settings
    org, user = _organization(pg, 2 * M)
    with pg() as db:
        assert budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW).status == U.PENDING
    results = {}

    def lower():
        with pg() as db:
            try:
                results["cap"] = ai_settings.update(db, tenant(org, user), enabled=True, monthly_cost_cap=M,
                                                    change_reason="lower", now=NOW).monthly_cost_cap
            except ai_settings.CapBelowCommitments as refused:
                results["cap"] = refused

    def reserve_b():
        with pg() as db:
            results["b"] = budget.reserve(db, _row(org, user), M, timeout_seconds=20, now=NOW).status

    holder = pg()
    threads, errors, more, more_errors = [], [], [], []
    try:
        budget.lock(holder, org.id)
        first, second = (lower, reserve_b) if lower_first else (reserve_b, lower)
        threads, errors = _run(first)
        _waiting_on_lock(1)
        more, more_errors = _run(second)
        _waiting_on_lock(2)
    finally:
        holder.rollback()
        holder.close()
    _join(threads + more, errors + more_errors)

    with pg() as db:
        cap = db.query(AiOrganizationSettings).filter_by(organization_id=org.id).one().monthly_cost_cap
    reserved, spent = _invariant(pg, org.id, cap, NOW)
    if lower_first:  # the cap fell to A's reservation, so B no longer fits
        assert (results["cap"], results["b"], cap, reserved) == (M, U.COST_CAP_REACHED, M, M)
    else:  # B was admitted under the old cap, so lowering it below A + B is refused
        assert isinstance(results["cap"], ai_settings.CapBelowCommitments) and results["cap"].committed == 2 * M
        assert (results["b"], cap, reserved) == (U.PENDING, 2 * M, 2 * M)
