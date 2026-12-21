"""AI-001 spec §9.4, the service part (AI-001b): the generate permission and the four board reads are checked inside
the service, so a refusal writes a `forbidden` row before anything is read or called; each section of the payload
follows its own read; no ai:* code ends in :read or sits in a generated role. The route-level 403s of the settings
and usage routes (item 6) come with the routes in AI-001c, where test_all_route_authorization.py covers them."""
from decimal import Decimal

import pytest

from app.ai.application import insights
from app.ai.domain import permissions as AP
from app.ai.domain import usage as U
from app.ai.providers.fake import FakeProvider
from app.foundation.domain import system_roles
from app.foundation.domain.permission_catalog import ALL_PERMISSION_CODES, PERMISSION_BY_CODE
from app.production.domain import permissions as PP
from tests.ai.ai_world import events, switch_on, tenant
from tests.insights_world import ALL_READS, build_floor


class Spy:
    def __init__(self):
        self.calls = 0

    def snapshot(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("the snapshot must not be read")


@pytest.mark.parametrize("permissions", [ALL_READS, {AP.GENERATE}, {AP.GENERATE, AP.SETTINGS_MANAGE, AP.USAGE_VIEW, "production:work_centers:read"}],
                         ids=["reads-without-generate", "generate-without-reads", "generate-with-unrelated-reads"])
def test_a_refusal_writes_forbidden_before_reading_or_calling(db, test_org, test_user, ai_on, monkeypatch, permissions):
    switch_on(db, test_org, test_user)
    spy, provider = Spy(), FakeProvider()
    monkeypatch.setattr(insights, "production_insights", lambda: spy)
    outcome = insights.generate(db, tenant(test_org, test_user, permissions), "3m", "ar", provider=provider)
    assert (outcome.status, outcome.http_status, outcome.code) == (U.FORBIDDEN, 403, "ai_forbidden")
    [row] = events(db, test_org)
    assert (row.status, row.organization_id, row.user_id, row.payload_sha256) == (U.FORBIDDEN, test_org.id, test_user.id, None)
    assert provider.calls == 0 and spy.calls == 0


def _generate(db, org, user, permissions):
    switch_on(db, org, user, cap=Decimal(0))
    provider = FakeProvider()
    outcome = insights.generate(db, tenant(org, user, permissions), "3m", "en", provider=provider)
    assert outcome.status == U.SUCCEEDED and provider.calls == 1
    return provider.last_payload, events(db, org)[-1]


def test_downtime_read_alone_sends_only_downtime(db, test_org, test_user, ai_on):
    build_floor(db, test_org, test_user)
    payload, row = _generate(db, test_org, test_user, {AP.GENERATE, PP.DOWNTIME_READ})
    assert payload["downtime_by_category"] and payload["cards"]["downtime_hours"] is not None
    assert payload["attention_counts"]["open_downtime"] == 12
    assert payload["loss"] is None and not payload["orders_loss"] and payload["orders_by_status"] is None
    assert payload["series"] is None
    assert all(payload["cards"][key] is None for key in ("produced", "completed_orders", "on_time_pct", "active_orders", "waiting_demands"))
    assert payload["attention_counts"]["overdue_orders"] is None and payload["attention_counts"]["waiting_demands"] is None
    assert (row.sections, row.orders_sent) == (["downtime"], 0)


def test_results_read_alone_sends_no_orders_and_no_downtime(db, test_org, test_user, ai_on):
    build_floor(db, test_org, test_user)
    payload, row = _generate(db, test_org, test_user, {AP.GENERATE, PP.RESULTS_READ})
    assert payload["loss"] is not None and payload["cards"]["produced"] is not None
    assert payload["downtime_by_category"] is None and payload["cards"]["downtime_hours"] is None
    assert payload["orders_by_status"] is None and payload["attention_counts"]["open_downtime"] is None
    assert row.sections == ["results"]


def test_the_board_reads_named_here_are_production_s_own_codes():
    assert AP.SECTION_READS == {"orders": PP.ORDERS_READ, "results": PP.RESULTS_READ, "downtime": PP.DOWNTIME_READ,
                                "demands": PP.DEMANDS_READ}


def test_no_ai_code_reads_and_none_sits_in_a_generated_role():
    assert set(AP.ALL) == {"ai:production_insights:generate", "ai:settings:manage", "ai:usage:view"}
    assert set(AP.ALL) <= ALL_PERMISSION_CODES
    assert not [code for code in AP.ALL if code.endswith(":read")]
    assert not set(AP.ALL) & set(system_roles._BUSINESS_READS)
    for role in system_roles.SYSTEM_ROLES:
        granted = {code for code in AP.ALL for pattern in role["permissions"] if system_roles.permission_matches(code, pattern)}
        assert granted == (set(AP.ALL) if role["code"] == "organization_admin" else set()), role["code"]
    assert (PERMISSION_BY_CODE[AP.GENERATE].name_en, PERMISSION_BY_CODE[AP.GENERATE].name_ar) == (
        "Generate production insights", "توليد ملخص الإنتاج")


def test_the_organization_root_holds_every_ai_code(db, test_org, test_user, ai_on):
    build_floor(db, test_org, test_user)
    switch_on(db, test_org, test_user)
    root = tenant(test_org, test_user, set())
    root = type(root)(user_id=root.user_id, organization_id=root.organization_id, is_organization_root=True)
    assert insights.generate(db, root, "3m", "ar", provider=FakeProvider()).status == U.SUCCEEDED
