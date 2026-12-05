from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.commercial.domain.enums import CommercialOrderStatus
from app.commercial.infrastructure.models import CommercialOrder, CommercialOrderItem, CommercialStatusHistory, Customer
from app.core.utils import utc_now
from app.shipping.domain import permissions as P
from app.shipping.infrastructure.models import FulfilmentOverride, Shipment
from tests.shipping.test_shipments import ROOT, code, go, ship  # noqa: F401

API = "/api/v1/shipping"


def order_for(ship, *, status=CommercialOrderStatus.CONFIRMED, customer=None):
    order = CommercialOrder(organization_id=ship.org.id, customer_id=(customer or ship.customer).id,
                            order_number=f"SO-{uuid4().hex[:8]}", order_date=utc_now(),
                            status=status, created_by_user_id=ship.user.id,
                            items=[CommercialOrderItem(line_no=1, product_type="strap", unit="kg",
                                                       requested_spec_json={"width_mm": 5}, quantity=Decimal("100.00"))])
    ship.db.add(order)
    ship.db.commit()
    return order


def line(order, quantity="10", **over):
    return {"order_item_id": str(order.items[0].id), "quantity": quantity, "unit": "kg", **over}


def sale(ship, *lines, **over):
    return ship.create(note_type="sale", lines=list(lines), driver_affiliation="external",
                       driver_name="Saleh", vehicle_plate="ABC 123", **over)


def summary(ship, order):
    response = ship.client.get(f"{API}/orders/{order.id}/fulfilment")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(("changed", "error"), [
    ({"unit": "roll"}, "LINE_UNIT_MISMATCH"),
    ({"order_item_id": str(uuid4())}, "ORDER_ITEM_NOT_FOUND"),
])
def test_order_line_validation(ship, changed, error):
    order = order_for(ship)
    response = ship.client.post(ROOT, json=ship.body(note_type="sale", lines=[line(order, **changed)]))
    assert response.status_code in (400, 404) and code(response) == error


@pytest.mark.parametrize("status", [CommercialOrderStatus.DRAFT, CommercialOrderStatus.CANCELLED])
def test_only_shippable_orders_can_be_linked(ship, status):
    order = order_for(ship, status=status)
    response = ship.client.post(ROOT, json=ship.body(note_type="sale", lines=[line(order)]))
    assert response.status_code == 400 and code(response) == "ORDER_NOT_SHIPPABLE"


def test_orders_must_match_customer_and_note_type(ship):
    other = Customer(organization_id=ship.org.id, customer_code="OTHER", name="Other customer")
    ship.db.add(other)
    ship.db.commit()
    order = order_for(ship)
    response = ship.client.post(ROOT, json=ship.body(note_type="sale", customer_id=str(other.id), lines=[line(order)]))
    assert response.status_code == 400 and code(response) == "ORDER_CUSTOMER_MISMATCH"
    response = ship.client.post(ROOT, json=ship.body(note_type="replacement", lines=[line(order)]))
    assert response.status_code == 400 and code(response) == "NOTE_TYPE_NO_ORDER"
    shipment = sale(ship, line(order))
    response = ship.client.patch(f"{ROOT}/{shipment['id']}", json={"customer_id": str(other.id)})
    assert response.status_code == 400 and code(response) == "ORDER_CUSTOMER_MISMATCH"


def test_unlinked_sale_draft_is_allowed_but_ready_needs_order_unless_legacy(ship):
    shipment = sale(ship, {"description": "Legacy product", "quantity": "10", "unit": "kg"})
    response = go(ship, shipment, "ready")
    assert response.status_code == 400 and code(response) == "SALES_ORDER_REQUIRED"
    row = ship.db.get(Shipment, UUID(shipment["id"]))
    row.predates_order_link = True
    ship.db.commit()
    ready = go(ship, shipment, "ready")
    assert ready.status_code == 200 and ready.json()["predates_order_link"]


def test_several_orders_returns_batches_and_under_tolerance(ship):
    first = order_for(ship)
    second = order_for(ship, status=CommercialOrderStatus.CONVERTED_TO_PRODUCTION)
    a = sale(ship, line(first, "90", product_type="tampered", spec_json={"ignored": True}))
    assert a["lines"][0]["product_type"] == "strap"
    assert a["lines"][0]["spec_json"] == first.items[0].requested_spec_json
    assert a["lines"][0]["order_line_no"] == 1
    assert Decimal(summary(ship, first)["items"][0]["planned"]) == 90
    for action, data in (("ready", {}), ("dispatch", {}), ("deliver", {"received_by_name": "Buyer"})):
        response = go(ship, a, action, **data)
        assert response.status_code == 200, response.text
    returned = ship.client.post(f"{API}/returns", json={"shipment_id": a["id"], "reason": "quality_defect",
        "lines": [{"shipment_line_id": a["lines"][0]["id"], "quantity": "2.125"}]})
    assert returned.status_code == 201, returned.text
    approved = ship.client.post(f"{API}/returns/{returned.json()['id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    b = sale(ship, line(first, "8.125"), line(second, "10.001"))
    assert go(ship, b, "ready").status_code == 200
    dispatched = go(ship, b, "dispatch")
    assert dispatched.status_code == 200, dispatched.text
    assert {batch["order_id"]: batch["batch"] for batch in dispatched.json()["batches"]} == {str(first.id): 2, str(second.id): 1}
    choices = ship.client.get(f"{ROOT}/lookups/sales-orders", params={"customer_id": str(ship.customer.id)})
    assert choices.status_code == 200 and {row["id"] for row in choices.json()} == {str(first.id), str(second.id)}
    from app.shipping.reporting.document import build
    for lang in ("ar", "en"):
        report = build(ship.db, ship.ctx.tenant, SimpleNamespace(shipment_id=UUID(b["id"]), lang=lang), None)
        assert [(row["order_no"], row["batch"]) for row in report.document["lines"]] == [
            (first.order_number, 2), (second.order_number, 1),
        ]
    item = summary(ship, first)["items"][0]
    assert Decimal(item["shipped"]) == 96 and Decimal(item["remaining"]) == 4
    assert item["status"] == "complete_within_tolerance"
    assert Decimal(summary(ship, second)["items"][0]["shipped"]) == Decimal("10.001")


def test_over_tolerance_uses_exact_limits_and_permission(ship):
    order = order_for(ship)
    shipment = sale(ship, line(order, "105.001"))
    line_id = shipment["lines"][0]["id"]
    response = go(ship, shipment, "ready")
    assert response.status_code == 400 and code(response) == "OVER_TOLERANCE"
    assert Decimal(response.json()["detail"]["lines"][0]["limit"]) == 105
    ship.ctx.auth_user.permissions.remove(P.FULFILMENT_OVERRIDE)
    assert go(ship, shipment, "ready", overrides={line_id: "Approval"}).status_code == 400
    ship.ctx.auth_user.permissions.add(P.FULFILMENT_OVERRIDE)
    assert go(ship, shipment, "ready", overrides={line_id: "Approval"}).status_code == 200
    approval = ship.db.scalar(select(FulfilmentOverride))
    assert approval.quantity_over == Decimal("0.001")
    assert ship.client.put(f"{API}/policies", json={"over_action": "block"}).status_code == 200
    response = go(ship, shipment, "dispatch", overrides={line_id: "Approval"})
    assert response.status_code == 400 and code(response) == "OVER_TOLERANCE"


def test_short_close_reopen_and_policy_validation(ship):
    order = order_for(ship)
    path = f"{API}/orders/{order.id}/items/{order.items[0].id}"
    response = ship.client.post(f"{path}/close-short", json={"reason": "Customer accepted partial quantity"})
    assert response.status_code == 200 and response.json()["items"][0]["status"] == "closed_short"
    response = ship.client.post(f"{path}/reopen")
    assert response.status_code == 200 and response.json()["items"][0]["status"] == "open"
    assert ship.client.put(f"{API}/policies", json={"under_tolerance_pct": "50.01"}).status_code == 422
    assert ship.client.put(f"{API}/policies", json={"over_tolerance_pct": "-0.01"}).status_code == 422


def test_quick_order_precision_rejects_whole_order_then_confirms_exact_quantity(ship):
    permissions = {"commercial:orders:create", "commercial:orders:confirm"}
    ship.ctx.auth_user.permissions.update(permissions)
    from app.core.tenancy import TenantContext
    ship.ctx.tenant = TenantContext(ship.user.id, ship.org.id, permissions=frozenset(ship.ctx.auth_user.permissions))
    shipment = sale(ship, {"product_type": "strap", "quantity": "1.125", "unit": "kg"},
                    {"product_type": "strap", "quantity": "2.50", "unit": "kg"})
    response = go(ship, shipment, "quick-order", line_ids=[row["id"] for row in shipment["lines"]])
    assert response.status_code == 400 and code(response) == "QUICK_ORDER_PRECISION"
    assert response.json()["detail"]["line_numbers"] == [1]
    assert ship.db.scalars(select(CommercialOrder)).all() == []
    response = go(ship, shipment, "quick-order", line_ids=[shipment["lines"][1]["id"]])
    assert response.status_code == 200, response.text
    assert response.json()["lines"][0]["order_item_id"] is None
    order = ship.db.scalar(select(CommercialOrder))
    assert order.status == CommercialOrderStatus.CONFIRMED
    assert order.items[0].quantity == Decimal("2.50") and order.items[0].agreed_unit_price is None
    assert response.json()["lines"][1]["order_item_id"] == str(order.items[0].id)
    statuses = ship.db.scalars(select(CommercialStatusHistory).where(CommercialStatusHistory.entity_id == order.id)).all()
    assert {row.action for row in statuses} == {"create", "confirm"}
    assert all(shipment["shipment_no"] in row.reason for row in statuses)


def test_an_authorized_excess_is_recorded_once_across_saves_and_ready(ship):
    order = order_for(ship)
    shipment = sale(ship, line(order, "106", override_reason="Customer asked for more"))
    body = [line(order, "106", id=shipment["lines"][0]["id"], override_reason="Customer asked for more")]
    assert ship.client.patch(f"{ROOT}/{shipment['id']}", json={"lines": body}).status_code == 200
    assert go(ship, shipment, "ready").status_code == 200
    assert len(ship.db.scalars(select(FulfilmentOverride)).all()) == 1
