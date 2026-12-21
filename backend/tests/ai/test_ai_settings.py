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
    assert logs[1].details["before"] == {"enabled": True, "monthly_cost_cap": "12.500000"}
    assert logs[1].details["after"] == {"enabled": False, "monthly_cost_cap": "3.000000"} and logs[1].details["reason"] == "switched for the test"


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
