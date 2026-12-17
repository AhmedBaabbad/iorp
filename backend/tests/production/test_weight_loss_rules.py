from decimal import Decimal
from uuid import uuid4

import pytest

from app.production.domain.result_rules import Entry
from app.production.domain.weight_loss_rules import PlannedItem, summarize_weight_loss


@pytest.mark.parametrize("quantity,unit", [("350", "kg"), ("0.35", "ton")])
def test_approved_example(quantity, unit):
    items = [PlannedItem(uuid4(), line, Decimal(planned), "roll", Decimal(weight))
             for line, (planned, weight) in enumerate([("300", "10"), ("200", "8.5"), ("150", "9.5")], 1)]
    scrap = Entry(items[0].id, "scrap", Decimal(10), "roll", True)
    result = summarize_weight_loss(items, [scrap], [(Decimal(quantity), unit, 1)])
    assert result["planned_weight_kg"] == Decimal(6125)
    assert result["scrap_weight_kg"] == Decimal(100)
    assert result["waste_weight_kg"] == Decimal(350)
    assert result["waste_pct"] == Decimal("5.71")
    assert result["total_loss_pct"] == Decimal("7.35")
    assert not result["missing_items"]


def test_missing_weight_and_excluded_waste():
    item = PlannedItem(uuid4(), 2, Decimal(100), "roll", None)
    result = summarize_weight_loss([item], [], [(Decimal(3), "roll", 2)])
    assert result["planned_weight_kg"] is result["waste_pct"] is result["total_loss_pct"] is None
    assert result["missing_items"] == [{"id": item.id, "line_no": 2}]
    assert result["waste_weight_kg"] == 0
    assert result["waste_unconverted_count"] == 2


def test_signed_results_and_weight_units():
    item = PlannedItem(uuid4(), 1, Decimal(20), "roll", Decimal(10))
    entries = [
        Entry(item.id, "scrap", Decimal(5), "roll", True),
        Entry(item.id, "scrap", Decimal(-2), "roll", True),
        Entry(item.id, "sample", Decimal("5000"), "g", True),
        Entry(item.id, "sample", Decimal(7), "roll", False),
        Entry(item.id, "customer_good", Decimal(8), "roll", False),
        Entry(item.id, "stock_good", Decimal("-0.02"), "ton", False),
    ]
    result = summarize_weight_loss([item], entries, [])
    assert result["scrap_weight_kg"] == result["items"][0]["scrap_weight_kg"] == Decimal(35)
    assert result["good_weight_kg"] == Decimal(60)
    assert result["total_loss_pct"] == Decimal("17.50")


def test_no_items_and_unattributed_count_entries():
    result = summarize_weight_loss([], [Entry(None, "scrap", Decimal(1), "roll", True)], [])
    assert result["planned_weight_kg"] is result["scrap_weight_kg"] is result["total_loss_pct"] is None


def test_net_roll_weights_and_excess():
    items = [PlannedItem(uuid4(), line, Decimal(planned), "roll", Decimal(weight))
             for line, (planned, weight) in enumerate([("300", "10"), ("200", "8.5"), ("150", "9.5")], 1)]
    entries = [Entry(items[0].id, "scrap", Decimal(10), "roll", True),
               Entry(items[0].id, "stock_good", Decimal(6000), "kg", False)]
    waste = [(Decimal("0.35"), "ton", 1)]
    result = summarize_weight_loss(items, entries, waste, Decimal("0.6"))
    assert result["planned_weight_kg"] == Decimal(5735)
    assert result["scrap_weight_kg"] == Decimal(94)
    assert result["waste_weight_kg"] == Decimal(350)
    assert result["waste_pct"] == Decimal("6.10")
    assert result["total_loss_pct"] == Decimal("7.74")
    assert result["excess_weight_kg"] == Decimal(709)
    assert result["excess_pct"] == Decimal("12.36")
    assert result["good_weight_kg"] == 6000
    assert summarize_weight_loss(items, entries, waste)["core_missing"]
    from dataclasses import replace
    items[1] = replace(items[1], core_weight_kg=Decimal("0.5"))
    overridden = summarize_weight_loss(items, entries, waste, Decimal("0.6"))
    assert overridden["items"][1]["net_unit_weight_kg"] == Decimal(8)
    assert overridden["items"][1]["core_source"] == "item"


def test_items_planned_in_a_weight_unit_need_no_roll_weight():
    item = PlannedItem(uuid4(), 1, Decimal(2), "ton", None)
    result = summarize_weight_loss([item], [Entry(item.id, "scrap", Decimal(50), "kg", True)], [(Decimal(150), "kg", 1)])
    assert result["planned_weight_kg"] == Decimal(2000)
    assert not result["missing_items"]
    assert result["waste_pct"] == Decimal("7.50")
    assert result["total_loss_pct"] == Decimal("10.00")
