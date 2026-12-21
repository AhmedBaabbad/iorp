"""AI-001 spec §9.3 with two organizations (the shared isolated_tenants fixture): organization A's insights carry
nothing of organization B, neither in the payload a provider receives nor in the refs table.

AI-001a covers the contract and the provider (items 1, 2 and the route guard, item 6). The usage ledger and the settings
(items 3 and 4) arrive with AI-001b, and the request route (item 5) with AI-001c; each adds its cases here.
"""
import json
from decimal import Decimal

from fastapi import APIRouter, FastAPI

from app.ai.application.payload import build_payload
from app.ai.providers.fake import FakeProvider
from app.core.interfaces.production_insights import production_insights
from app.main import app
from tests.insights_world import build_floor, can
from tests.route_inventory import discover_routes

# Every /api/v1/ai/ route with a path parameter must be listed here with its two-organization case (like SWEPT in
# test_cross_tenant_sweep.py). None exists yet.
COVERED_AI_ROUTES_WITH_IDS: set[str] = set()


def test_a_payload_and_refs_carry_nothing_of_another_organization(db, isolated_tenants):
    d = isolated_tenants
    floor_a = build_floor(db, d["org_a"], d["user_a"])
    floor_b = build_floor(db, d["org_b"], d["user_b"], open_stops=5, weight=Decimal("777.77"))
    b_payload = build_payload(production_insights().snapshot(db, d["org_b"].id, "3m", can()).snapshot)
    assert b_payload["loss"]["planned_kg"] == "1277.770"  # B's own figures exist, so their absence below means something

    result = production_insights().snapshot(db, d["org_a"].id, "3m", can())
    provider = FakeProvider()
    provider.generate(prompt_version="production_insights_v1", payload=build_payload(result.snapshot), max_output_tokens=1024, timeout_s=20)
    sent = json.dumps(provider.last_payload, ensure_ascii=False)

    assert floor_b.canary not in sent and floor_a.canary not in sent
    for record in (floor_b.heavy, floor_b.light, floor_b.unknown, floor_b.late, floor_b.center, floor_b.customer, d["org_b"]):
        assert str(record.id) not in sent and record.id.hex not in sent
    assert "1277.77" not in sent and "697.77" not in sent
    loss = provider.last_payload["loss"]
    assert (loss["planned_kg"], loss["total_loss_pct"], loss["orders_count"]) == ("1500.000", "6.00", 3)
    assert provider.last_payload["attention_counts"]["open_downtime"] == 12  # A's twelve, not B's five

    assert {ref.id for ref in result.refs.values()} == {floor_a.heavy.id, floor_a.light.id}
    b_orders = {floor_b.heavy.production_order_number, floor_b.light.production_order_number}
    assert not b_orders & {ref.number for ref in result.refs.values()}


def uncovered_ai_routes(routes, covered=COVERED_AI_ROUTES_WITH_IDS) -> list[str]:
    """/api/v1/ai/ routes with a path parameter that have no two-organization case listed."""
    return sorted({r.path for r in routes if r.path.startswith("/api/v1/ai/") and "{" in r.path and r.path not in covered})


def test_every_ai_route_with_an_id_has_a_two_organization_case():
    # The fail-closed inventory of the security tests (it expands FastAPI's lazily included routers), not app.routes.
    assert uncovered_ai_routes(discover_routes(app)) == []


def test_the_guard_fails_when_an_ai_route_with_an_id_has_no_case():
    router = APIRouter(prefix="/api/v1/ai")

    @router.get("/insights/{insight_id}")
    def read_insight(insight_id: str):
        return {}

    @router.get("/settings")
    def read_settings():
        return {}
    probe = FastAPI()
    probe.include_router(router)
    routes = discover_routes(probe, minimum=2)
    assert uncovered_ai_routes(routes) == ["/api/v1/ai/insights/{insight_id}"]
    assert uncovered_ai_routes(routes, covered={"/api/v1/ai/insights/{insight_id}"}) == []


# -- AI-001b: the usage ledger and the settings (spec §9.3 items 3 and 4); the routes' share comes with AI-001c ------

def _tenant(org, user, *codes):
    from app.core.tenancy import TenantContext
    from tests.insights_world import ALL_READS
    return TenantContext(user_id=user.id, organization_id=org.id, permissions=frozenset({*ALL_READS, *codes}))


def test_the_usage_row_belongs_to_the_requesting_organization_only(db, isolated_tenants, monkeypatch):
    from app.ai.application import insights, settings as ai_settings
    from app.ai.domain import permissions as AP
    from app.core.config import settings
    monkeypatch.setattr(settings, "ai_enabled", True)
    d = isolated_tenants
    build_floor(db, d["org_a"], d["user_a"])
    build_floor(db, d["org_b"], d["user_b"], weight=Decimal("777.77"))
    for org, user in ((d["org_a"], d["user_a"]), (d["org_b"], d["user_b"])):
        ai_settings.update(db, _tenant(org, user), enabled=True, monthly_cost_cap=Decimal(0), change_reason="isolation test")
    b_event = insights.generate(db, _tenant(d["org_b"], d["user_b"], AP.GENERATE), "3m", "en", provider=FakeProvider()).event_id
    a_event = insights.generate(db, _tenant(d["org_a"], d["user_a"], AP.GENERATE), "3m", "ar", provider=FakeProvider()).event_id

    a_rows = insights.usage(db, d["org_a"].id)
    assert [row.id for row in a_rows] == [a_event]
    assert {(row.organization_id, row.user_id) for row in a_rows} == {(d["org_a"].id, d["user_a"].id)}
    assert [row.id for row in insights.usage(db, d["org_b"].id)] == [b_event]


def test_switching_one_organization_never_switches_the_other(db, isolated_tenants):
    from app.ai.application import settings as ai_settings
    from app.ai.infrastructure.models import AiOrganizationSettings
    d = isolated_tenants
    ai_settings.update(db, _tenant(d["org_b"], d["user_b"]), enabled=True, monthly_cost_cap=Decimal(5), change_reason="B on")
    assert ai_settings.read(db, d["org_a"].id).enabled is False
    b_row = db.query(AiOrganizationSettings).filter_by(organization_id=d["org_b"].id).one()
    b_before = (b_row.enabled, b_row.monthly_cost_cap, b_row.changed_by, b_row.change_reason)

    ai_settings.update(db, _tenant(d["org_a"], d["user_a"]), enabled=True, monthly_cost_cap=Decimal(9), change_reason="A on")
    ai_settings.update(db, _tenant(d["org_a"], d["user_a"]), enabled=False, monthly_cost_cap=Decimal(1), change_reason="A off")
    db.expire_all()
    b_row = db.query(AiOrganizationSettings).filter_by(organization_id=d["org_b"].id).one()
    assert (b_row.enabled, b_row.monthly_cost_cap, b_row.changed_by, b_row.change_reason) == b_before
    assert ai_settings.read(db, d["org_b"].id).enabled is True and ai_settings.read(db, d["org_a"].id).enabled is False
    assert db.query(AiOrganizationSettings).count() == 2
