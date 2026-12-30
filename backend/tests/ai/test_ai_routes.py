"""AI-001 spec §4.3 and §9.4 at the routes (AI-001c): the generate route checks its permissions inside the service and
answers a draft written from local templates; the settings and usage routes have static policies; every refusal is
its fixed code from the ledger table (§6.1), {"detail": {"code": ...}}, and nothing the provider returned."""
from decimal import Decimal

import pytest

from app.ai.application import insights, render
from app.ai.domain import permissions as AP
from app.ai.domain import usage as U
from app.ai.providers.base import Price
from app.ai.providers.fake import FakeProvider, valid_output
from app.core.interfaces.production_insights import production_insights
from app.foundation.infrastructure.models import TenantActivityLog
from tests.ai.ai_world import PRICED, events, signed_in, switch_on
from tests.insights_world import ALL_READS, build_floor, can

API = "/api/v1/ai"
BODY = {"period": "3m", "language": "en"}


@pytest.fixture
def provider(monkeypatch):
    """The fake adapter the route's service uses (the route itself takes none)."""
    made = FakeProvider()
    monkeypatch.setattr(insights, "configured_provider", lambda: made)
    return made


def _floor_and_switch(db, test_org, test_user, cap=Decimal(0)):
    floor = build_floor(db, test_org, test_user)
    switch_on(db, test_org, test_user, cap=cap)
    return floor


@pytest.mark.parametrize("language", ["ar", "en"])
def test_a_draft_is_written_from_local_templates_with_real_order_numbers(client, db, test_org, test_user, ai_on, provider, language):
    floor = _floor_and_switch(db, test_org, test_user)
    person, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    response = client.post(f"{API}/production-insights", json={"period": "3m", "language": language}, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["language"], body["prompt_version"], body["contract_version"]) == ("draft", language, "production_insights_v1", "1")
    assert body["period"]["key"] == "3m" and body["generated_at"]
    assert body["coverage"] == {"sections": ["orders", "results", "downtime", "demands"], "orders_missing_weights": 1}
    number = floor.heavy.production_order_number
    assert body["references"] == [{"ref": "Order 1", "order_number": number, "href": f"/production-orders/{floor.heavy.id}"}]
    # The text is exactly the local templates over the payload the provider received, and never names "Order n".
    refs = production_insights().snapshot(db, test_org.id, "3m", can()).refs
    expected = render.render(valid_output(provider.last_payload)["insights"], provider.last_payload, refs, language).text
    assert body["text"] == expected and number in body["text"] and "Order 1" not in body["text"]
    assert "<" not in body["text"] and "*" not in body["text"]  # plain text: no HTML, no Markdown
    [row] = events(db, test_org)
    assert (row.status, row.language, row.user_id) == (U.SUCCEEDED, language, person.id)


def test_without_generate_the_route_answers_403_writes_forbidden_and_calls_nothing(client, db, test_org, test_user, ai_on, provider):
    _floor_and_switch(db, test_org, test_user)
    person, headers = signed_in(client, db, test_org, *ALL_READS)
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()) == (403, {"detail": {"code": "ai_forbidden"}})
    [row] = events(db, test_org)
    assert (row.status, row.organization_id, row.user_id, row.payload_sha256) == (U.FORBIDDEN, test_org.id, person.id, None)
    assert provider.calls == 0


def test_with_generate_and_no_board_read_the_route_answers_403(client, db, test_org, test_user, ai_on, provider):
    _floor_and_switch(db, test_org, test_user)
    _, headers = signed_in(client, db, test_org, AP.GENERATE, "production:work_centers:read")
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()["detail"]) == (403, {"code": "ai_forbidden"})
    assert [r.status for r in events(db, test_org)] == [U.FORBIDDEN] and provider.calls == 0


def test_refusals_answer_their_fixed_codes_and_never_the_providers_output(client, db, test_org, test_user, ai_on, monkeypatch):
    _floor_and_switch(db, test_org, test_user)
    _, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    for mode, status, code in (("timeout", 504, "ai_provider_timeout"), ("error", 502, "ai_provider_error"),
                               ("metric_swap", 422, "ai_output_rejected")):
        made = FakeProvider(mode, message="CANARY-EXC internal detail")
        monkeypatch.setattr(insights, "configured_provider", lambda made=made: made)
        response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
        assert (response.status_code, response.json()) == (status, {"detail": {"code": code}}), mode
        assert "CANARY" not in response.text and "insights" not in response.text


def test_a_switched_off_organization_answers_404_and_the_cap_429(client, db, test_org, test_user, ai_on, monkeypatch):
    build_floor(db, test_org, test_user)
    _, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()) == (404, {"detail": {"code": "ai_disabled"}})
    switch_on(db, test_org, test_user, cap=Decimal(0))
    monkeypatch.setattr(insights, "configured_provider", lambda: FakeProvider(price=PRICED))
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()) == (429, {"detail": {"code": "ai_cost_cap_reached"}})
    assert [r.status for r in events(db, test_org)] == [U.DISABLED, U.COST_CAP_REACHED]


def test_an_invalid_body_is_refused_before_the_service_and_writes_no_row(client, db, test_org, test_user, ai_on, provider):
    _floor_and_switch(db, test_org, test_user)
    _, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    for body in ({"period": "2w", "language": "en"}, {"period": "3m", "language": "fr"}, {"period": "3m"},
                 {**BODY, "organization_id": str(test_org.id)}, {**BODY, "prompt": "free text"}):
        response = client.post(f"{API}/production-insights", json=body, headers=headers)
        assert response.status_code == 422, body
    assert events(db, test_org) == [] and provider.calls == 0


def test_the_feature_switched_off_answers_404_without_a_row(client, db, test_org, test_user, provider):
    _floor_and_switch(db, test_org, test_user)
    _, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()) == (404, {"detail": {"code": "ai_disabled"}})
    assert events(db, test_org) == []


# -- settings ------------------------------------------------------------------------------------------------------

def test_settings_read_and_change_with_a_reason_and_its_activity(client, db, test_org):
    person, headers = signed_in(client, db, test_org, AP.SETTINGS_MANAGE, name="Settings Keeper")
    first = client.get(f"{API}/settings", headers=headers)
    assert first.status_code == 200
    assert first.json() | {"currency": None} == {
        "enabled": False, "monthly_cost_cap": "0.000000", "currency": None, "month": {"spent": "0.000000", "reserved": "0.000000"},
        "changed_by": None, "changed_by_name": None, "changed_at": None, "change_reason": None, "feature_enabled": False, "provider": "fake"}
    changed = client.put(f"{API}/settings", json={"enabled": True, "monthly_cost_cap": "12.5", "change_reason": "pilot month"}, headers=headers)
    assert changed.status_code == 200, changed.text
    view = changed.json()
    assert (view["enabled"], view["monthly_cost_cap"], view["change_reason"]) == (True, "12.500000", "pilot month")
    assert (view["changed_by"], view["changed_by_name"]) == (str(person.id), "Settings Keeper")
    assert db.query(TenantActivityLog).filter_by(organization_id=test_org.id, action="ai_settings.updated").count() == 1


def test_a_cap_below_this_months_commitments_is_a_validation_error(client, db, test_org, test_user, ai_on, monkeypatch):
    build_floor(db, test_org, test_user)
    switch_on(db, test_org, test_user, cap=Decimal(100))
    monkeypatch.setattr(insights, "configured_provider", lambda: FakeProvider(price=Price(Decimal("0.001"), Decimal("0.001"))))
    _, generate_headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    assert client.post(f"{API}/production-insights", json=BODY, headers=generate_headers).status_code == 200
    spent = events(db, test_org)[-1].cost_actual
    assert spent > 0
    _, headers = signed_in(client, db, test_org, AP.SETTINGS_MANAGE)
    response = client.put(f"{API}/settings", json={"enabled": True, "monthly_cost_cap": "0", "change_reason": "lower"}, headers=headers)
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "ai_cap_below_commitments", "committed": format(spent.quantize(Decimal("0.000001")), "f")}
    assert client.get(f"{API}/settings", headers=headers).json()["monthly_cost_cap"] == "100.000000"


@pytest.mark.parametrize("body", [
    {"enabled": True, "monthly_cost_cap": "1", "change_reason": "   "},
    {"enabled": True, "monthly_cost_cap": "1", "change_reason": ""},
    {"enabled": True, "monthly_cost_cap": "-1", "change_reason": "why"},
    {"enabled": True, "monthly_cost_cap": "1000000", "change_reason": "why"},
    {"enabled": True, "monthly_cost_cap": "1.0000001", "change_reason": "why"},
    {"enabled": True, "monthly_cost_cap": "1", "change_reason": "why", "organization_id": "00000000-0000-0000-0000-000000000000"},
])
def test_an_invalid_change_is_refused_and_changes_nothing(client, db, test_org, body):
    _, headers = signed_in(client, db, test_org, AP.SETTINGS_MANAGE)
    response = client.put(f"{API}/settings", json=body, headers=headers)
    assert response.status_code == 422
    if body["change_reason"] == "   ":
        assert response.json()["detail"] == {"code": "ai_settings_invalid"}
    assert client.get(f"{API}/settings", headers=headers).json()["changed_at"] is None


# -- usage ---------------------------------------------------------------------------------------------------------

def test_usage_pages_newest_first_with_the_requesters_name(client, db, test_org, test_user, ai_on, provider):
    _floor_and_switch(db, test_org, test_user)
    _, generate_headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS, name="Planner One")
    for language in ("ar", "en", "ar"):
        client.post(f"{API}/production-insights", json={"period": "3m", "language": language}, headers=generate_headers)
    _, headers = signed_in(client, db, test_org, AP.USAGE_VIEW)
    page = client.get(f"{API}/usage?page=1&page_size=2", headers=headers).json()
    assert (page["total"], page["pages"], len(page["items"])) == (3, 2, 2)
    first = page["items"][0]
    assert (first["status"], first["language"], first["user_name"], first["provider"]) == ("succeeded", "ar", "Planner One", "fake")
    assert first["cost_actual"] == "0.000000" and first["reserved_cost"] == "0.000000"
    assert set(first) >= {"id", "created_at", "reject_reason", "period_key", "model", "input_tokens", "output_tokens", "latency_ms"}
    assert "payload" not in str(page) and "payload_sha256" not in first
    second = client.get(f"{API}/usage?page=2&page_size=2", headers=headers).json()["items"]
    assert [item["id"] for item in second] and not {i["id"] for i in second} & {i["id"] for i in page["items"]}


@pytest.mark.parametrize("method, path, code", [
    ("get", "/settings", AP.USAGE_VIEW), ("put", "/settings", AP.USAGE_VIEW), ("get", "/usage", AP.SETTINGS_MANAGE)])
def test_settings_and_usage_need_their_own_permission(client, db, test_org, method, path, code):
    _, headers = signed_in(client, db, test_org, code, AP.GENERATE, *ALL_READS)
    kwargs = {"json": {"enabled": True, "monthly_cost_cap": "1", "change_reason": "x"}} if method == "put" else {}
    assert getattr(client, method)(f"{API}{path}", headers=headers, **kwargs).status_code == 403


def test_an_order_reference_missing_from_the_refs_table_drops_the_whole_summary(client, db, test_org, test_user, ai_on, provider, monkeypatch):
    """Spec §5: an "Order n" that maps to no order drops the summary (output_rejected, ref_swap); nothing is shown."""
    from app.core.interfaces import production_insights as contract
    _floor_and_switch(db, test_org, test_user)
    real = contract.production_insights()

    class WithoutRefs:
        def snapshot(self, *args, **kwargs):
            found = real.snapshot(*args, **kwargs)
            return contract.InsightsResult(snapshot=found.snapshot, refs={})
    monkeypatch.setattr(insights, "production_insights", lambda: WithoutRefs())
    _, headers = signed_in(client, db, test_org, AP.GENERATE, *ALL_READS)
    response = client.post(f"{API}/production-insights", json=BODY, headers=headers)
    assert (response.status_code, response.json()) == (422, {"detail": {"code": "ai_output_rejected"}})
    [row] = events(db, test_org)
    assert (row.status, row.reject_reason, row.claims_check) == (U.OUTPUT_REJECTED, "ref_swap", U.CLAIMS_FAILED)
