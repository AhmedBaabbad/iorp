"""AI-001 spec §7.2: AI per organization, off by default (no row = off); a change needs a reason and is written to the
activity log in the same transaction, so a change is never left without its record."""
from decimal import Decimal

import pytest

from app.ai.application import settings as ai_settings
from app.ai.infrastructure.models import AiOrganizationSettings
from app.core.interfaces import activity_log
from app.foundation.infrastructure.models import TenantActivityLog
from tests.ai.ai_world import switch_on, tenant


def test_no_row_means_off_with_the_default_cap(db, test_org):
    view = ai_settings.read(db, test_org.id)
    assert (view.enabled, view.monthly_cost_cap, view.changed_by, view.change_reason) == (False, Decimal(0), None, None)


def test_a_change_is_recorded_with_who_when_why_and_its_activity(db, test_org, test_user):
    switch_on(db, test_org, test_user, cap=Decimal("12.5"))
    view = switch_on(db, test_org, test_user, cap=Decimal(3), enabled=False)
    assert (view.enabled, view.monthly_cost_cap, view.changed_by, view.change_reason) == (False, Decimal(3), test_user.id, "switched for the test")
    assert view.changed_at is not None
    logs = db.query(TenantActivityLog).filter_by(organization_id=test_org.id, action=ai_settings.ACTION).order_by(TenantActivityLog.created_at).all()
    assert len(logs) == 2 and {log.actor_id for log in logs} == {test_user.id} and logs[0].entity_type == "ai_settings"
    assert logs[0].details["enabled"] == {"before": None, "after": True}
    assert logs[1].details == {"enabled": {"before": True, "after": False},
                               "monthly_cost_cap": {"before": "12.500000", "after": "3.000000"}, "reason": "switched for the test"}


def test_the_change_reads_in_both_languages_on_the_activity_screens(db, test_org, test_user):
    """N-02 (Codex, PR #59): ai_settings.updated has its own words, and its details read field by field."""
    from app.foundation.domain import log_words as W
    switch_on(db, test_org, test_user, cap=Decimal("12.5"))
    switch_on(db, test_org, test_user, cap=Decimal(3), enabled=False)
    log = db.query(TenantActivityLog).filter_by(organization_id=test_org.id, action=ai_settings.ACTION).order_by(TenantActivityLog.created_at).all()[-1]
    assert W.describe(log.action, log.details, "en") == "AI settings changed"
    assert W.describe(log.action, log.details, "ar") == "تعديل إعدادات الذكاء الاصطناعي"
    assert W.detail_text(log.details, "en") == "Enabled: yes → no · Monthly cost cap: 12.500000 → 3.000000 · Reason: switched for the test"
    assert W.detail_text(log.details, "ar") == "مفعّل: نعم → لا · السقف الشهري للتكلفة: 12.500000 → 3.000000 · السبب: switched for the test"


@pytest.mark.parametrize("reason, cap, message", [("", Decimal(1), "reason"), ("   ", Decimal(1), "reason"), ("why", Decimal(-1), "negative"), ("why", Decimal("1000000"), "too large")])
def test_a_change_needs_a_reason_and_a_cap_of_zero_or_more(db, test_org, test_user, reason, cap, message):
    with pytest.raises(ValueError, match=message):
        ai_settings.update(db, tenant(test_org, test_user), enabled=True, monthly_cost_cap=cap, change_reason=reason)
    assert db.query(AiOrganizationSettings).count() == 0


def test_no_change_without_its_activity_record(db, test_org, test_user, monkeypatch):
    class Failing:
        def log_activity_strict(self, *args, **kwargs):
            raise RuntimeError("activity log unavailable")
    monkeypatch.setattr(activity_log, "_logger", Failing())
    with pytest.raises(RuntimeError, match="activity log unavailable"):
        switch_on(db, test_org, test_user, cap=Decimal(5))
    assert db.query(AiOrganizationSettings).count() == 0


# -- B-01 (Codex, PR #59): the cap never drops below this month's commitments; spent + reserved <= cap after every commit

from datetime import datetime, timezone  # noqa: E402

from app.ai.application import budget  # noqa: E402
from app.ai.domain import usage as U  # noqa: E402

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)


def _row(org, user):
    return dict(organization_id=org.id, user_id=user.id, feature=U.FEATURE, period_key="3m", language="ar",
                prompt_version="production_insights_v1", contract_version="1", payload_sha256="c" * 64, provider="fake")


def _change(db, org, user, cap, enabled=True):
    return ai_settings.update(db, tenant(org, user), enabled=enabled, monthly_cost_cap=cap, change_reason="cap change", now=NOW)


def _holds(db, org):
    reserved, spent = budget.totals(db, org.id, budget.month_start(NOW))
    cap = db.query(AiOrganizationSettings).filter_by(organization_id=org.id).one().monthly_cost_cap
    assert spent + reserved <= cap, (spent, reserved, cap)
    return reserved, spent, cap


def test_the_cap_cannot_drop_below_a_reservation_in_flight(db, test_org, test_user):
    _change(db, test_org, test_user, Decimal(5))
    budget.reserve(db, _row(test_org, test_user), Decimal(2), timeout_seconds=20, now=NOW)
    with pytest.raises(ai_settings.CapBelowCommitments, match=r"\(2\.000000\)") as refused:
        _change(db, test_org, test_user, Decimal("1.999999"))
    assert refused.value.committed == Decimal(2)
    db.expire_all()
    assert _holds(db, test_org) == (Decimal(2), Decimal(0), Decimal(5))  # unchanged, and no activity written for it
    assert db.query(TenantActivityLog).filter_by(organization_id=test_org.id, action=ai_settings.ACTION).count() == 1
    assert _change(db, test_org, test_user, Decimal(2)).monthly_cost_cap == Decimal(2)  # down to the commitment exactly
    _holds(db, test_org)


def test_the_cap_cannot_drop_below_the_actual_spend(db, test_org, test_user):
    _change(db, test_org, test_user, Decimal(5))
    done = budget.reserve(db, _row(test_org, test_user), Decimal(2), timeout_seconds=20, now=NOW)
    budget.settle(db, test_org.id, done.event_id, U.SUCCEEDED, cost=Decimal("1.25"), now=NOW)
    with pytest.raises(ai_settings.CapBelowCommitments):
        _change(db, test_org, test_user, Decimal("1.24"))
    assert _change(db, test_org, test_user, Decimal("1.25")).monthly_cost_cap == Decimal("1.25")
    assert _holds(db, test_org) == (Decimal(0), Decimal("1.25"), Decimal("1.25"))
    # A row of an earlier month is not this month's commitment.
    assert ai_settings.update(db, tenant(test_org, test_user), enabled=True, monthly_cost_cap=Decimal(0), change_reason="new month",
                              now=datetime(2027, 1, 1, tzinfo=timezone.utc)).monthly_cost_cap == Decimal(0)


def test_switching_off_is_allowed_and_keeps_the_commitments(db, test_org, test_user):
    _change(db, test_org, test_user, Decimal(5))
    pending = budget.reserve(db, _row(test_org, test_user), Decimal(2), timeout_seconds=20, now=NOW)
    view = _change(db, test_org, test_user, Decimal(5), enabled=False)
    assert (view.enabled, view.monthly_cost_cap) == (False, Decimal(5))
    with pytest.raises(ai_settings.CapBelowCommitments):  # switching off does not lower the cap under the reservation
        _change(db, test_org, test_user, Decimal(1), enabled=False)
    # The request in flight still settles, and nothing new is reserved while off.
    assert budget.settle(db, test_org.id, pending.event_id, U.SUCCEEDED, cost=Decimal("0.5"), now=NOW) is True
    assert budget.reserve(db, _row(test_org, test_user), Decimal(1), timeout_seconds=20, now=NOW).status == U.DISABLED
    assert _holds(db, test_org) == (Decimal(0), Decimal("0.5"), Decimal(5))
