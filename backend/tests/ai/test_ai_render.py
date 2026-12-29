"""AI-001 spec §8.4 and §9.6 item 2: the text a user reads is IORP's own, from the local templates of each insight type
in the request's language, with the verified values formatted locally; every "Order n" becomes the real order number
and its link. Plain text: one line per insight, no HTML, no Markdown."""
from uuid import UUID

import pytest

from app.ai.application import render as R
from app.ai.domain.claims import verify
from app.ai.domain.insight_types import INSIGHT_TYPES
from app.ai.providers.fake import valid_output
from app.core.interfaces.production_insights import OrderRef

HEAVY = UUID("11111111-1111-1111-1111-111111111111")
REFS = {"Order 1": OrderRef(HEAVY, "PO-2026-0042"), "Order 2": OrderRef(UUID("22222222-2222-2222-2222-222222222222"), "PO-2026-0043")}


def payload(**changes) -> dict:
    """A fixed synthetic payload (contract 1): production in kilograms up on the previous period, two orders, one
    without weights, one downtime category."""
    base = {
        "contract_version": "1",
        "period": {"key": "3m", "start": "2026-09-23", "end": "2026-12-22", "previous_start": "2026-06-24"},
        "unit": "kg",
        "cards": {"produced": {"value": "1234567.891", "previous": "1000000"}, "downtime_hours": {"value": "12.5", "previous": "20"},
                  "completed_orders": {"value": "3", "previous": "2"}, "on_time_pct": {"value": "66.7", "previous": "50.0"},
                  "active_orders": 4, "on_hold_orders": 1, "waiting_demands": 2},
        "series": {"produced": [{"date": "2026-12-01", "value": "1234567.891"}]},
        "downtime_by_category": [{"category": "breakdown", "hours": "9.5"}, {"category": "material_shortage", "hours": "3.0"}],
        "orders_by_status": [{"status": "completed", "count": 3}],
        "attention_counts": {"open_downtime": 1, "overdue_orders": 0, "waiting_demands": 2},
        "loss": {"orders_count": 3, "orders_with_weights": 2, "orders_missing_weights": 1, "planned_kg": "1500.000",
                 "total_loss_kg": "90.000", "waste_kg": "30.000", "total_loss_pct": "6.00", "waste_pct": "2.00"},
        "orders_loss": [{"ref": "Order 1", "total_loss_pct": "8.00", "waste_pct": "3.00", "exceeds_planned_weight": False},
                        {"ref": "Order 2", "total_loss_pct": "2.00", "waste_pct": "0.00", "exceeds_planned_weight": False}],
    }
    base.update(changes)
    return base


EN = (
    "Production: 1,234,567.89 kg in this period against 1,000,000.00 kg in the previous period, higher than the previous period.\n"
    "Downtime: 12.50 hours in this period against 20.00 hours in the previous period, lower than the previous period.\n"
    "The weighted total loss is 6.00% of the planned weight, of which operational waste is 2.00%. These loss figures cover 2 of 3 "
    "completed orders; orders with incomplete weights (1) are left out.\n"
    "Completed orders with incomplete weights, left out of the loss figures: 1.\n"
    "The highest loss is order PO-2026-0042, with a total loss of 8.00% of its planned weight.\n"
    "The largest downtime category is Breakdown, with 9.50 hours.\n"
    "Completed orders in the period: 3."
)
AR = (
    "الإنتاج: 1,234,567.89 كجم في هذه الفترة مقابل 1,000,000.00 كجم في الفترة السابقة، أعلى من الفترة السابقة.\n"
    "التوقفات: 12.50 ساعة في هذه الفترة مقابل 20.00 ساعة في الفترة السابقة، أقل من الفترة السابقة.\n"
    "الفقد الكلي المرجّح 6.00% من الوزن المخطط، منه هدر تشغيلي 2.00%. تغطي أرقام الفقد 2 من 3 من الأوامر المكتملة؛ "
    "ولم تدخلها الأوامر ناقصة الأوزان (1).\n"
    "أوامر مكتملة أوزانها ناقصة فلم تدخل أرقام الفقد: 1.\n"
    "أعلى فقد في الأمر PO-2026-0042، بفقد كلي 8.00% من وزنه المخطط.\n"
    "أكبر فئات التوقف عطل، بمجموع 9.50 ساعة.\n"
    "الأوامر المكتملة في الفترة: 3."
)


def _verified(p: dict):
    verdict = verify(valid_output(p), p)
    assert verdict.passed, verdict.reject_reason
    return verdict.insights


@pytest.mark.parametrize("language, expected", [("en", EN), ("ar", AR)])
def test_the_text_is_the_local_template_of_each_verified_insight(language, expected):
    p = payload()
    written = R.render(_verified(p), p, REFS, language)
    assert written.text == expected
    assert written.references == (R.Reference("Order 1", "PO-2026-0042", f"/production-orders/{HEAVY}"),)
    assert "Order 1" not in written.text and "Order 2" not in written.text


def test_both_languages_have_a_template_for_every_insight_type_and_the_same_keys():
    en, ar = R.catalog("en"), R.catalog("ar")
    assert set(en) == set(ar) and all(set(en[k]) == set(ar[k]) for k in en)
    assert INSIGHT_TYPES <= set(en["templates"])


def test_every_type_renders_in_both_languages_as_plain_text():
    cases = [
        ({"type": "no_activity", "claims": []}, "No production activity was recorded in this period.", "لم يُسجَّل نشاط إنتاج في هذه الفترة."),
        ({"type": "period_value", "claims": [_c("cards.on_time_pct", "66.70", "pct")]}, "On-time completion in the period: 66.70%.",
         "الإكمال في الموعد في الفترة: 66.70%."),
        ({"type": "period_value", "claims": [_c("cards.downtime_hours", "12.50", "hours")]}, "Downtime in the period: 12.50 hours.",
         "التوقفات في الفترة: 12.50 ساعة."),
        ({"type": "trend", "claims": [_c("cards.downtime_hours.direction", "down", "direction"), _c("cards.downtime_hours", "12.50", "hours"),
                                      _c("cards.downtime_hours", "20.00", "hours", "previous")]},
         "Downtime: 12.50 hours in this period against 20.00 hours in the previous period, lower than the previous period.",
         "التوقفات: 12.50 ساعة في هذه الفترة مقابل 20.00 ساعة في الفترة السابقة، أقل من الفترة السابقة."),
        ({"type": "top_downtime_category", "claims": [_c("downtime_by_category.hours", "9.5", "hours", ref="breakdown")]},
         "The largest downtime category is Breakdown, with 9.50 hours.", "أكبر فئات التوقف عطل، بمجموع 9.50 ساعة."),
    ]
    for insight, en, ar in cases:
        assert R.render([insight], payload(), REFS, "en").text == en
        assert R.render([insight], payload(), REFS, "ar").text == ar


def test_the_coverage_sentence_is_mandatory_with_a_loss_summary_only_when_weights_are_missing():
    insight = {"type": "loss_summary", "claims": [_c("loss.total_loss_pct", "6.00", "pct")]}
    assert R.render([insight], payload(), REFS, "en").text == (
        "The weighted total loss is 6.00% of the planned weight. These loss figures cover 2 of 3 completed orders; "
        "orders with incomplete weights (1) are left out.")
    complete = payload(loss={**payload()["loss"], "orders_with_weights": 3, "orders_missing_weights": 0})
    assert R.render([insight], complete, REFS, "en").text == "The weighted total loss is 6.00% of the planned weight."


def test_another_unit_prints_its_own_symbol_and_never_kilograms():
    p = payload(unit="roll", cards={**payload()["cards"], "produced": {"value": "4200", "previous": "4200"}})
    insight = {"type": "trend", "claims": [_c("cards.produced", "4200.00", "roll"), _c("cards.produced", "4200.00", "roll", "previous"),
                                           _c("cards.produced.direction", "flat", "direction")]}
    assert verify({"insights": [insight]}, p).passed
    assert R.render([insight], p, REFS, "en").text == (
        "Production: 4,200.00 roll in this period against 4,200.00 roll in the previous period, unchanged from the previous period.")
    assert R.render([insight], p, REFS, "ar").text == (
        "الإنتاج: 4,200.00 لفة في هذه الفترة مقابل 4,200.00 لفة في الفترة السابقة، دون تغيير عن الفترة السابقة.")


def test_numbers_group_with_commas_at_two_decimals_rounded_half_up():
    assert (R.number("1234567.891"), R.number("1234567.885"), R.number("0.5"), R.number("3.00", whole=True)) == (
        "1,234,567.89", "1,234,567.89", "0.50", "3")


def test_the_values_shown_are_the_payloads_never_the_claims_text():
    """A claim of "6" matches a payload value of 6.004 (rounded to the claim's decimals); the text shows 6.00 from the
    payload. A direction shown is the sign of the payload's change, whatever the claim wrote after its check."""
    p = payload(loss={**payload()["loss"], "total_loss_pct": "6.004", "orders_missing_weights": 0, "orders_with_weights": 3})
    insight = {"type": "loss_summary", "claims": [_c("loss.total_loss_pct", "6", "pct")]}
    assert verify({"insights": [insight]}, p).passed
    assert R.render([insight], p, REFS, "en").text == "The weighted total loss is 6.00% of the planned weight."
    trend = {"type": "trend", "claims": [_c("cards.completed_orders", "3", "count"), _c("cards.completed_orders", "2", "count", "previous"),
                                         _c("cards.completed_orders.direction", "up", "direction")]}
    assert verify({"insights": [trend]}, p).passed
    assert R.render([trend], p, REFS, "en").text == (
        "Completed orders: 3 in this period against 2 in the previous period, higher than the previous period.")


def test_edge_cases_a_tie_an_empty_section_and_missing_weights():
    tied = payload(orders_loss=[{"ref": "Order 1", "total_loss_pct": "5.00", "waste_pct": "1.00", "exceeds_planned_weight": False},
                                {"ref": "Order 2", "total_loss_pct": "5.00", "waste_pct": "1.00", "exceeds_planned_weight": False}])
    assert not any(i["type"] == "highest_loss_order" for i in valid_output(tied)["insights"])  # nothing to render on a tie
    claim = _c("orders_loss.total_loss_pct", "5.00", "pct", ref="Order 1")
    assert verify({"insights": [{"type": "highest_loss_order", "claims": [claim]}]}, tied).reject_reason == "unsupported_inference"
    hidden = payload(downtime_by_category=None, cards={**payload()["cards"], "downtime_hours": None})
    text = R.render(_verified(hidden), hidden, REFS, "en").text
    assert "Downtime" not in text and "downtime" not in text  # a section the user may not read is never mentioned
    assert "orders with incomplete weights (1)" in text


def test_a_reference_without_an_order_never_renders():
    insight = {"type": "highest_loss_order", "claims": [_c("orders_loss.total_loss_pct", "8.00", "pct", ref="Order 1")]}
    with pytest.raises(ValueError):
        R.render([insight], payload(), {}, "en")
    with pytest.raises(ValueError):
        R.render([insight], payload(), REFS, "fr")


def _c(metric_key, value, unit, period="current", ref=None):
    return {"metric_key": metric_key, "period": period, "ref": ref, "value": value, "unit": unit}
