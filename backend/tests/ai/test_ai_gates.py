"""AI-001 spec §9.5: every refusal before the call leaves the provider uncalled and writes its ledger row with the status
and code of §6.1, and the fields not known yet stay null (§6.2). Also the policy gate at startup, and timeout and error
each calling the provider exactly once. The route arrives with AI-001c; these tests drive the service it will call."""
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ai.application import budget, insights
from app.ai.application.payload import build_payload, payload_sha256
from app.ai.domain import usage as U
from app.ai.domain.claims import REJECT_REASONS
from app.ai.providers.base import Price
from app.ai.providers.fake import ERROR, TIMEOUT, FakeProvider
from app.core.config import Settings
from app.core.interfaces.production_insights import production_insights
from app.core.rate_limit import _attempts
from app.foundation.infrastructure.models import User
from app.core.security import hash_password
from tests.ai.ai_world import FULL, PRICED, events, switch_on, tenant
from tests.insights_world import build_floor, can

PAYLOAD_FIELDS = ("sections", "orders_sent", "payload_sha256", "provider")
CALL_FIELDS = ("model", "reserved_cost", "input_tokens", "output_tokens", "cost_actual", "cost_provisional", "latency_ms",
               "claims_check", "reject_reason", "settled_at", "cost_corrected_at")


def _null(row, fields):
    return {f: getattr(row, f) for f in fields if getattr(row, f) is not None}


@pytest.fixture
def floor(db, test_org, test_user):
    return build_floor(db, test_org, test_user)


def test_feature_off_answers_404_and_writes_no_row(db, test_org, test_user, floor):
    switch_on(db, test_org, test_user)
    provider = FakeProvider()
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code, outcome.event_id) == (U.DISABLED, 404, "ai_disabled", None)
    assert provider.calls == 0 and events(db, test_org) == []


@pytest.mark.parametrize("switched", [None, False])
def test_an_organization_not_switched_on_is_disabled(db, test_org, test_user, floor, ai_on, switched):
    if switched is not None:
        switch_on(db, test_org, test_user, enabled=switched)
    provider = FakeProvider()
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.DISABLED, 404, "ai_disabled")
    [row] = events(db, test_org)
    assert (row.status, row.user_id, row.period_key, row.language, row.feature) == (U.DISABLED, test_user.id, "3m", "ar", U.FEATURE)
    assert provider.calls == 0 and _null(row, PAYLOAD_FIELDS + CALL_FIELDS) == {}


def test_without_permission_is_forbidden(db, test_org, test_user, floor, ai_on):
    switch_on(db, test_org, test_user)
    provider = FakeProvider()
    outcome = insights.generate(db, tenant(test_org, test_user, FULL - {"ai:production_insights:generate"}), "1m", "en", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.FORBIDDEN, 403, "ai_forbidden")
    [row] = events(db, test_org)
    assert row.status == U.FORBIDDEN and provider.calls == 0 and _null(row, PAYLOAD_FIELDS + CALL_FIELDS) == {}


def _user(db, org, email):
    user = User(organization_id=org.id, full_name=email, email=email, password_hash=hash_password("Test1234!"), status="active")
    db.add(user)
    db.commit()
    return user


def test_the_eleventh_request_in_an_hour_is_rate_limited_per_user_not_per_address(db, test_org, test_user, floor, ai_on):
    switch_on(db, test_org, test_user)
    provider = FakeProvider()
    for _ in range(U.RATE_LIMIT_PER_HOUR):
        assert insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider).status == U.SUCCEEDED
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.RATE_LIMITED, 429, "ai_rate_limited")
    row = events(db, test_org)[-1]
    assert row.status == U.RATE_LIMITED and _null(row, PAYLOAD_FIELDS + CALL_FIELDS) == {}
    assert provider.calls == U.RATE_LIMIT_PER_HOUR
    # Another user of the same organization (behind the same address, as everyone here is) has a limit of their own.
    colleague = _user(db, test_org, "colleague@example.com")
    assert insights.generate(db, tenant(test_org, colleague), "3m", "ar", provider=provider).status == U.SUCCEEDED
    # The key is (scope, user id) alone: no client address enters it, so one user from two addresses shares one limit.
    ai_keys = {key for key in _attempts if key[0] == U.RATE_LIMIT_SCOPE}
    assert ai_keys == {(U.RATE_LIMIT_SCOPE, str(test_user.id)), (U.RATE_LIMIT_SCOPE, str(colleague.id))}


def test_the_cap_refuses_before_the_call_with_the_payload_built_but_not_sent(db, test_org, test_user, floor, ai_on):
    switch_on(db, test_org, test_user, cap=Decimal(0))
    provider = FakeProvider(price=PRICED)
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.COST_CAP_REACHED, 429, "ai_cost_cap_reached")
    [row] = events(db, test_org)
    expected = payload_sha256(build_payload(production_insights().snapshot(db, test_org.id, "3m", can()).snapshot))
    assert (row.status, row.payload_sha256, row.provider, row.orders_sent) == (U.COST_CAP_REACHED, expected, "fake", 2)
    assert row.sections == ["orders", "results", "downtime", "demands"]
    assert provider.calls == 0 and _null(row, CALL_FIELDS) == {}


def test_a_cap_of_zero_lets_a_free_adapter_through(db, test_org, test_user, floor, ai_on):
    switch_on(db, test_org, test_user, cap=Decimal(0))
    provider = FakeProvider(price=Price())
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "en", provider=provider)
    assert outcome.status == U.SUCCEEDED and provider.calls == 1
    [row] = events(db, test_org)
    assert (row.status, row.claims_check, row.reserved_cost, row.cost_actual, row.cost_provisional) == (
        U.SUCCEEDED, U.CLAIMS_PASSED, Decimal(0), Decimal(0), None)
    assert row.model == "fake-1" and row.input_tokens and row.output_tokens and row.settled_at and row.latency_ms is not None


def test_success_settles_the_actual_cost_within_the_reservation(db, test_org, test_user, floor, ai_on):
    switch_on(db, test_org, test_user, cap=Decimal(100))
    provider = FakeProvider(price=PRICED)
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.SUCCEEDED, 200, None)
    assert outcome.output["insights"] and set(outcome.refs) == {"Order 1", "Order 2"} and outcome.payload["contract_version"] == "1"
    [row] = events(db, test_org)
    assert row.cost_actual == budget.actual_cost(PRICED, row.input_tokens, row.output_tokens)
    assert Decimal(0) < row.cost_actual <= row.reserved_cost and row.cost_provisional is None


@pytest.mark.parametrize("mode, status, http, code", [
    (TIMEOUT, U.PROVIDER_TIMEOUT, 504, "ai_provider_timeout"),
    (ERROR, U.PROVIDER_ERROR, 502, "ai_provider_error"),
])
def test_timeout_and_error_call_once_and_charge_the_reservation(db, test_org, test_user, floor, ai_on, mode, status, http, code):
    switch_on(db, test_org, test_user, cap=Decimal(100))
    provider = FakeProvider(mode, price=PRICED)
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (status, http, code) and provider.calls == 1
    [row] = events(db, test_org)
    assert row.status == status and row.reserved_cost > 0
    assert (row.cost_provisional, row.cost_actual, row.model, row.input_tokens) == (row.reserved_cost, None, None, None)
    assert row.settled_at is not None and row.latency_ms is not None


def test_any_adapter_exception_is_a_provider_error(db, test_org, test_user, floor, ai_on):
    class Broken(FakeProvider):
        def generate(self, **kwargs):
            raise KeyError("adapter bug")
    switch_on(db, test_org, test_user, cap=Decimal(100))
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=Broken())
    assert (outcome.status, outcome.http_status) == (U.PROVIDER_ERROR, 502)


def test_reserve_rechecks_enabled_under_the_lock(db, test_org, test_user):
    """Switched off between the gate and the reservation: a disabled row, without the payload's fields."""
    switch_on(db, test_org, test_user, cap=Decimal(100), enabled=False)
    row = dict(organization_id=test_org.id, user_id=test_user.id, feature=U.FEATURE, period_key="3m", language="ar",
               prompt_version="production_insights_v1", contract_version="1", sections=["results"], orders_sent=1,
               payload_sha256="0" * 64, provider="fake")
    reservation = budget.reserve(db, row, Decimal(1), timeout_seconds=20)
    assert reservation.status == U.DISABLED
    [event] = events(db, test_org)
    assert _null(event, PAYLOAD_FIELDS + CALL_FIELDS) == {}


# -- the policy gate (spec §10): another provider cannot start before the data and provider policy is approved ----

def test_settings_refuse_another_provider_without_approval():
    with pytest.raises(ValidationError, match="IORP_AI_EXTERNAL_DATA_APPROVED"):
        Settings(IORP_AI_PROVIDER="external")
    assert Settings(IORP_AI_PROVIDER="external", IORP_AI_EXTERNAL_DATA_APPROVED=True).ai_provider == "external"
    defaults = Settings()
    assert (defaults.ai_enabled, defaults.ai_provider, defaults.ai_external_data_approved, defaults.ai_timeout_seconds,
            defaults.ai_default_monthly_cap, defaults.ai_max_output_tokens) == (False, "fake", False, 20, Decimal(0), 1024)


def _start(**env):
    backend = Path(__file__).parents[2]
    return subprocess.run([sys.executable, "-c", "import app.main"], cwd=backend, capture_output=True, text=True,
                          env={**os.environ, **env}, timeout=300)


def test_the_application_does_not_start_with_another_provider_unapproved():
    refused = _start(IORP_AI_PROVIDER="external", IORP_AI_EXTERNAL_DATA_APPROVED="false")
    assert refused.returncode != 0 and "IORP_AI_EXTERNAL_DATA_APPROVED" in refused.stderr
    assert _start(IORP_AI_PROVIDER="fake", IORP_AI_EXTERNAL_DATA_APPROVED="false").returncode == 0


@pytest.mark.parametrize("reason", sorted(REJECT_REASONS))
def test_each_rejected_output_is_settled_as_output_rejected_with_its_reason(db, test_org, test_user, floor, ai_on, reason):
    """Spec §9.6 item 1, the ledger's share (AI-001b): 422 ai_output_rejected, claims_check failed, the right reason,
    the actual cost charged, and nothing to show. Without the demands read, one section is hidden (forbidden_section)."""
    switch_on(db, test_org, test_user, cap=Decimal(100))
    provider = FakeProvider(reason, price=PRICED)
    no_demands = FULL - {"production:demands:read"}
    outcome = insights.generate(db, tenant(test_org, test_user, no_demands), "3m", "en", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.OUTPUT_REJECTED, 422, "ai_output_rejected")
    assert (outcome.output, outcome.payload, outcome.refs) == (None, None, None) and provider.calls == 1
    [row] = events(db, test_org)
    assert (row.status, row.claims_check, row.reject_reason) == (U.OUTPUT_REJECTED, U.CLAIMS_FAILED, reason)
    assert row.cost_actual is not None and row.cost_provisional is None and row.model == "fake-1"


def test_a_provider_error_after_its_reservation_expired_answers_timeout_and_changes_nothing(db, test_org, test_user, floor, ai_on):
    """B-02 (Codex, PR #59): the provider fails after a later reservation settled this one as stale. The settlement
    touches nothing (the row is no longer pending), so the request answers ai_provider_timeout, and the row keeps
    reservation_expired with its provisional cost and its stale settlement time."""
    from datetime import timedelta
    from app.core.utils import utc_now
    switch_on(db, test_org, test_user, cap=Decimal(100))
    other = dict(organization_id=test_org.id, user_id=test_user.id, feature=U.FEATURE, period_key="1w", language="en",
                 prompt_version="production_insights_v1", contract_version="1")

    def a_later_reservation_expires_this_one():
        budget.reserve(db, other, Decimal(0), timeout_seconds=20, now=utc_now() + timedelta(minutes=5))
    provider = FakeProvider(ERROR, price=PRICED, on_call=a_later_reservation_expires_this_one)
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)

    assert (outcome.status, outcome.http_status, outcome.code) == (U.PROVIDER_TIMEOUT, 504, "ai_provider_timeout")
    assert provider.calls == 1 and (outcome.output, outcome.payload, outcome.refs) == (None, None, None)
    mine = next(r for r in events(db, test_org) if r.id == outcome.event_id)
    assert (mine.status, mine.cost_provisional, mine.cost_actual) == (U.RESERVATION_EXPIRED, mine.reserved_cost, None)
    assert mine.reserved_cost > 0 and mine.latency_ms is None and mine.cost_corrected_at is None  # the stale settlement stands
