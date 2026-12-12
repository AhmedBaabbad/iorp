"""A sales order shows its amount before VAT, the VAT and the total including VAT, as its quotation did."""
from decimal import Decimal

from tests.commercial.test_sales_order_lifecycle import API, accepted_quote, auth_headers, quote, s  # noqa: F401  (fixtures)


def test_an_order_from_a_quotation_keeps_its_vat_to_the_halala(s):
    q = quote(s, tax_rate="15")
    s.post(f"{API}/quotes/{q['id']}/issue")
    q = s.post(f"{API}/quotes/{q['id']}/accept").json()
    order = s.post(f"{API}/quotes/{q['id']}/sales-order").json()
    assert Decimal(order["tax_rate"]) == 15
    assert Decimal(order["subtotal_amount"]) == Decimal(q["subtotal_amount"]) - Decimal(q["discount_amount"]) == Decimal("3700")
    assert Decimal(order["tax_amount"]) == Decimal(q["tax_amount"]) == Decimal("555")
    assert Decimal(order["total_amount"]) == Decimal(q["total_amount"]) == Decimal("4255")


def test_a_quotation_without_vat_gives_an_order_without_vat(s):
    q = quote(s, tax_rate="0")
    s.post(f"{API}/quotes/{q['id']}/issue")
    q = s.post(f"{API}/quotes/{q['id']}/accept").json()
    order = s.post(f"{API}/quotes/{q['id']}/sales-order").json()
    assert Decimal(order["tax_rate"]) == 0 and Decimal(order["tax_amount"]) == 0
    assert Decimal(order["total_amount"]) == Decimal(order["subtotal_amount"])


def test_a_manual_order_takes_the_organization_rate_and_may_be_without_vat_while_draft(s):
    body = {"order_date": "2026-06-09T10:00:00Z", "currency": "SAR",
            "items": [{"line_no": 1, "product_type": "pp_strap", "quantity": "10", "unit": "kg", "agreed_unit_price": "3.33"}]}
    order = s.post(f"{API}/customers/{s.customer}/orders", body).json()
    assert Decimal(order["tax_rate"]) == 15  # the organization's default
    assert Decimal(order["subtotal_amount"]) == Decimal("33.30") and Decimal(order["tax_amount"]) == Decimal("5.00")
    assert Decimal(order["total_amount"]) == Decimal("38.30")
    r = s.patch(f"{API}/orders/{order['id']}", {"tax_rate": "0"})
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["tax_amount"]) == 0 and Decimal(r.json()["total_amount"]) == Decimal("33.30")
    assert s.patch(f"{API}/orders/{order['id']}", {"tax_rate": "7"}).status_code in (400, 422)  # the organization's rate or none
    unchanged = s.patch(f"{API}/orders/{order['id']}", {"tax_rate": None}).json()
    assert Decimal(unchanged["tax_rate"]) == 0  # a rate is changed, never erased
    history = s.get(f"/api/v1/record-history/sales_order/{order['id']}")
    assert history.status_code == 200, history.text
    assert "tax_rate" in history.text  # the change of rate is in the order's history


def test_an_order_without_a_rate_shows_only_the_amount_before_vat(s, db):
    from uuid import UUID
    from app.commercial.infrastructure.models import CommercialOrder
    body = {"order_date": "2026-06-09T10:00:00Z", "currency": "SAR",
            "items": [{"line_no": 1, "product_type": "pp_strap", "quantity": "2", "unit": "kg", "agreed_unit_price": "10"}]}
    order = s.post(f"{API}/customers/{s.customer}/orders", body).json()
    db.get(CommercialOrder, UUID(order["id"])).tax_rate = None  # as an order saved before VAT was recorded
    db.commit()
    order = s.get(f"{API}/orders/{order['id']}").json()
    assert order["tax_rate"] is None and Decimal(order["subtotal_amount"]) == 20
    assert order["tax_amount"] is None and order["total_amount"] is None


def test_an_unpriced_order_has_no_amounts(s):
    body = {"order_date": "2026-06-09T10:00:00Z", "items": [{"line_no": 1, "product_type": "pp_strap", "quantity": "2", "unit": "kg"}]}
    order = s.post(f"{API}/customers/{s.customer}/orders", body).json()
    assert order["subtotal_amount"] is None and order["tax_amount"] is None and order["total_amount"] is None
