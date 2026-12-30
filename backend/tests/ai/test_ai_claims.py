"""AI-001 spec §8 and §9.6: the model returns constrained claims; IORP accepts the output only when every claim matches
the payload (metric, period, reference, unit and value together) and every insight is supported by its type's rule.
One case per reject reason, made by the `fake` provider's fault modes, plus the rule details."""
import json
from copy import deepcopy
from decimal import Decimal

import pytest

from app.ai.application.payload import build_payload, payload_sha256
from app.ai.domain import claims as C
from app.ai.domain.claims import verify
from app.ai.providers.base import Price, ProviderError, ProviderTimeout
from app.ai.providers.fake import ERROR, TIMEOUT, FakeProvider, faulty_output, valid_output
from app.core.interfaces.production_insights import production_insights
from tests.insights_world import build_floor, can


@pytest.fixture
def payload(db, test_org, test_user):
    build_floor(db, test_org, test_user)
    return build_payload(production_insights().snapshot(db, test_org.id, "3m", can()).snapshot)


def _generate(provider, payload):
    return provider.generate(prompt_version="production_insights_v1", payload=payload, max_output_tokens=1024, timeout_s=20)


def test_the_fake_providers_valid_claims_pass(payload):
    result = _generate(FakeProvider(), payload)
    verdict = verify(result.output, payload)
    assert verdict.passed and verdict.reject_reason is None
    types = [i["type"] for i in verdict.insights]
    assert types == ["trend", "trend", "loss_summary", "coverage_gap", "highest_loss_order", "top_downtime_category", "period_value"]
    highest = next(i for i in verdict.insights if i["type"] == "highest_loss_order")["claims"][0]
    assert (highest["ref"], highest["value"]) == ("Order 1", "8.00")


@pytest.mark.parametrize("reason", [r for r in C.REJECT_REASONS if r != C.FORBIDDEN_SECTION])
def test_each_fault_is_rejected_with_its_reason(payload, reason):
    verdict = verify(_generate(FakeProvider(reason), payload).output, payload)
    assert (verdict.passed, verdict.reject_reason, verdict.insights) == (False, reason, ())


def test_a_claim_on_a_section_the_user_may_not_read_is_rejected(db, test_org, test_user):
    build_floor(db, test_org, test_user)
    payload = build_payload(production_insights().snapshot(db, test_org.id, "3m", can({"production:results:read"})).snapshot)
    assert payload["cards"]["downtime_hours"] is None
    verdict = verify(faulty_output(payload, C.FORBIDDEN_SECTION), payload)
    assert (verdict.passed, verdict.reject_reason) == (False, C.FORBIDDEN_SECTION)


def _one(payload, insight_type, *claims):
    return verify({"insights": [{"type": insight_type, "claims": list(claims)}]}, payload)


def _claim(metric_key, value, unit, period="current", ref=None):
    return {"metric_key": metric_key, "period": period, "ref": ref, "value": value, "unit": unit}


def test_values_match_after_rounding_to_the_claims_decimals(payload):
    assert payload["loss"]["total_loss_pct"] == "6.00"
    for value in ("6", "6.0", "6.00"):
        assert _one(payload, "loss_summary", _claim("loss.total_loss_pct", value, "pct")).passed
    assert _one(payload, "loss_summary", _claim("loss.total_loss_pct", "5.99", "pct")).reject_reason == C.VALUE_MISMATCH


def test_references_periods_and_units_must_exist_for_the_metric(payload):
    assert _one(payload, "highest_loss_order", _claim("orders_loss.total_loss_pct", "8.00", "pct", ref="Order 99")).reject_reason == C.REF_SWAP
    assert _one(payload, "highest_loss_order", _claim("orders_loss.total_loss_pct", "8.00", "pct")).reject_reason == C.REF_SWAP
    assert _one(payload, "period_value", _claim("cards.active_orders", "0", "count", period="previous")).reject_reason == C.PERIOD_SWAP
    assert _one(payload, "loss_summary", _claim("loss.total_loss_pct", "6.00", "kg")).reject_reason == C.UNIT_MISMATCH
    assert _one(payload, "loss_summary", _claim("loss.total_loss_pct", "6.00", "pct", ref="Order 1")).reject_reason == C.REF_SWAP


def test_the_highest_and_the_top_hold_only_without_a_tie(payload):
    tied = deepcopy(payload)
    tied["orders_loss"][1]["total_loss_pct"] = tied["orders_loss"][0]["total_loss_pct"]
    claim = _claim("orders_loss.total_loss_pct", "8.00", "pct", ref="Order 1")
    assert _one(payload, "highest_loss_order", claim).passed
    assert _one(tied, "highest_loss_order", claim).reject_reason == C.UNSUPPORTED_INFERENCE


def test_no_activity_holds_only_when_the_period_is_empty(db, test_org, payload):
    assert _one(payload, "no_activity").reject_reason == C.UNSUPPORTED_INFERENCE
    empty = build_payload(production_insights().snapshot(db, test_org.id, "1w", can(set())).snapshot)
    assert valid_output(empty) == {"insights": [{"type": "no_activity", "claims": []}]}
    assert verify(valid_output(empty), empty).passed


def test_a_trend_needs_both_periods_and_the_true_direction(payload):
    # Claims carry at most two decimals; the payload keeps the database's three (Numeric(15, 3)).
    value, previous = (C.claim_value(payload["cards"]["produced"][k]) for k in ("value", "previous"))
    current = _claim("cards.produced", value, "kg")
    before = _claim("cards.produced", previous, "kg", period="previous")
    assert _one(payload, "trend", current, before, _claim("cards.produced.direction", "up", "direction")).passed
    assert _one(payload, "trend", current, _claim("cards.produced.direction", "up", "direction")).reject_reason == C.UNSUPPORTED_INFERENCE
    assert _one(payload, "trend", current, before, _claim("cards.produced.direction", "flat", "direction")).reject_reason == C.DIRECTION_MISMATCH


@pytest.mark.parametrize("output", [
    "not json", 42, {"insights": "x"}, {"insights": [], "text": "free"},
    {"insights": [{"type": "story", "claims": []}]},
    {"insights": [{"type": "period_value", "claims": [{"metric_key": "cards.produced", "period": "current", "ref": None, "value": "1"}]}]},
    {"insights": [{"type": "period_value", "claims": [_claim("cards.produced", 1880.5, "kg")]}]},
    {"insights": [{"type": "period_value", "claims": [_claim("cards.produced", "1.234", "kg")]}]},
    {"insights": [{"type": "period_value", "claims": [_claim("cards.made_up", "1", "kg")]}]},
    {"insights": [{"type": "period_value", "claims": [_claim("cards.produced", "1", "furlong")]}]},
    {"insights": [{"type": "trend", "claims": [_claim("cards.produced.direction", "sideways", "direction")]}]},
    {"insights": [{"type": "no_activity", "claims": []}] * 9},
    {"insights": [{"type": "loss_summary", "claims": [_claim("loss.total_loss_pct", "6", "pct")] * 5}]},
])
def test_anything_outside_the_schema_is_rejected(payload, output):
    assert verify(output, payload).reject_reason == C.SCHEMA_INVALID


def _with(field, value):
    claim = _claim("loss.total_loss_pct", "6.00", "pct")
    claim[field] = value
    return {"insights": [{"type": "loss_summary", "claims": [claim]}]}


@pytest.mark.parametrize("output", [
    # R09: a list, an object or a non-text value where text is required rejects; it never raises (unhashable, etc.).
    *(_with("metric_key", v) for v in (["loss.total_loss_pct"], {"k": 1}, 7, None, True)),
    *(_with("period", v) for v in (["current"], {"p": 1}, 0, None)),
    *(_with("unit", v) for v in (["pct"], {"u": "pct"}, 1.5, None)),
    *(_with("value", v) for v in (["6.00"], {"v": "6.00"}, 6, 6.0, True, None)),
    *(_with("ref", v) for v in (["Order 1"], {"r": 1}, 1, False)),
    {"insights": [{"type": ["loss_summary"], "claims": []}]},
    {"insights": [{"type": {"t": 1}, "claims": []}]},
    {"insights": [{"type": None, "claims": []}]},
    {"insights": [["loss_summary", []]]},
    {"insights": [{"type": "loss_summary", "claims": {"metric_key": "loss.total_loss_pct"}}]},
    {"insights": [{"type": "loss_summary", "claims": ["loss.total_loss_pct"]}]},
    {"insights": {"type": "loss_summary"}},
    [], None, 3.5, True,
    _with("value", "\u0666.00"),  # Arabic-Indic digits are not claim digits
    _with("value", "6.00\n"), _with("value", " 6.00"), _with("value", "6e0"), _with("value", "NaN"),
    b"\xff\xfe",  # not UTF-8
])
def test_malformed_output_is_a_rejection_never_an_error(payload, output):
    verdict = verify(output, payload)
    assert (verdict.passed, verdict.reject_reason, verdict.insights) == (False, C.SCHEMA_INVALID, ())


def test_text_nested_past_the_parsers_depth_is_a_rejection(payload):
    assert verify("[" * 100000, payload).reject_reason == C.SCHEMA_INVALID


@pytest.mark.parametrize("value, places, expected", [
    ("0.005", 2, "0.01"), ("1.005", 2, "1.01"), ("2.675", 2, "2.68"), ("1410.005", 2, "1410.01"),
    ("-0.005", 2, "-0.01"), ("2.5", 0, "3"), ("6.004", 2, "6.00"),
])
def test_one_rounding_half_up(value, places, expected):
    assert format(C.round_half_up(value, places), "f") == expected
    assert C.claim_value(value, places) == expected


def test_a_value_ending_in_five_agrees_between_the_fake_provider_and_the_checker(db, test_org, test_user):
    """Integration: a produced total of x.xx5 kg is claimed by fake and accepted by the checker with the same rounding
    (banker's rounding in either would give x.xx0 and reject a correct claim)."""
    build_floor(db, test_org, test_user, weight=Decimal("1000.005"))
    payload = build_payload(production_insights().snapshot(db, test_org.id, "3m", can()).snapshot)
    assert payload["cards"]["produced"]["value"] == "1410.005"
    output = FakeProvider().generate(prompt_version="v1", payload=payload, max_output_tokens=1024, timeout_s=20).output
    trend = next(i for i in output["insights"] if i["type"] == "trend")
    assert trend["claims"][0]["value"] == "1410.01"
    assert verify(output, payload).passed
    assert _one(payload, "period_value", _claim("cards.produced", "1410.00", "kg")).reject_reason == C.VALUE_MISMATCH


def test_output_as_json_text_is_parsed(payload):
    assert verify(json.dumps(valid_output(payload)), payload).passed


def test_the_fake_provider_counts_calls_keeps_the_payload_and_raises_on_request(payload):
    provider = FakeProvider(price=Price())
    result = _generate(provider, payload)
    assert provider.calls == 1 and provider.last_payload is payload
    assert result.model == "fake-1" and result.input_tokens > 0 and 0 < result.output_tokens <= 1024
    with pytest.raises(ProviderTimeout):
        _generate(FakeProvider(TIMEOUT), payload)
    with pytest.raises(ProviderError):
        _generate(FakeProvider(ERROR, message="boom"), payload)
    with pytest.raises(ValueError):
        FakeProvider("made-up mode")


def test_the_payload_hash_is_stable(payload):
    assert payload_sha256(payload) == payload_sha256(json.loads(json.dumps(payload))) and len(payload_sha256(payload)) == 64
