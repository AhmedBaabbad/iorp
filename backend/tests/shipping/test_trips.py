from decimal import Decimal
import os
from pathlib import Path
from uuid import UUID

from app.shipping.reporting.document import DeliveryNoteParams, build as build_note
from app.shipping.reporting.manifest import ManifestParams, build as build_manifest
from app.core.reporting.service import ReportingService
from app.commercial.infrastructure.models import Customer
from app.masterdata.infrastructure.models import ListItem, Product
from app.shipping.domain import permissions as P
from tests.shipping.test_fulfilment import line, order_for, sale, summary
from tests.shipping.test_shipments import ROOT, code, go, ship  # noqa: F401


TRIPS = "/api/v1/shipping/trips"


def make_trip(ship, **extra):
    response = ship.client.post(TRIPS, json={
        "trip_date": "2026-10-04", "mode": "factory_delivery", "driver_name": "Trip driver",
        "driver_affiliation": "external", "vehicle_plate": "TRIP 100", **extra,
    })
    assert response.status_code == 201, response.text
    return response.json()


def ready_note(ship, **extra):
    note = ship.create(driver_name="Note driver", driver_affiliation="external", vehicle_plate="NOTE 50", **extra)
    response = go(ship, note, "ready")
    assert response.status_code == 200, response.text
    return response.json()


def attach(ship, trip, *notes):
    return ship.client.post(f"{TRIPS}/{trip['id']}/notes", json={"shipment_ids": [note["id"] for note in notes]})


def get_note(ship, note):
    return ship.client.get(f"{ROOT}/{note['id']}").json()


def test_grouping_reordering_cancellation_and_single_dispatch(ship):
    first = ready_note(ship)
    second = ready_note(ship)
    a = make_trip(ship)
    b = make_trip(ship)
    added = attach(ship, a, first, second)
    assert added.status_code == 200, added.text
    assert len(added.json()["stops"]) == 1 and not added.json()["shared"]
    assert code(attach(ship, b, first)) == "NOTE_IN_TRIP"
    assert code(go(ship, first, "dispatch")) == "NOTE_IN_TRIP"
    draft = ship.create()
    assert code(attach(ship, a, draft)) == "NOTE_NOT_READY"
    other = ready_note(ship, customer_id=None, customer_name="Other customer")
    shared = attach(ship, a, other).json()
    assert shared["shared"] and shared["customer_count"] == 2
    stop_ids = [stop["id"] for stop in reversed(shared["stops"])]
    reordered = ship.client.put(f"{TRIPS}/{a['id']}/stops", json={"stop_ids": stop_ids})
    assert [stop["id"] for stop in reordered.json()["stops"]] == stop_ids
    cancelled = ship.client.post(f"{TRIPS}/{a['id']}/cancel", json={"reason": "Schedule changed"})
    assert cancelled.json()["status"] == "cancelled"
    assert get_note(ship, first)["trip"] is None and get_note(ship, first)["status"] == "ready"
    dispatched = go(ship, first, "dispatch", gate_weight="1200").json()
    assert dispatched["trip"]["stop_count"] == 1 and dispatched["trip"]["note_count"] == 1
    assert dispatched["gate_weight_kg"] is None


def test_shared_departure_outcomes_and_print_privacy(ship):
    first = ready_note(ship)
    second = ready_note(ship, customer_id=None, customer_name="Other customer")
    trip = make_trip(ship)
    assert attach(ship, trip, first, second).status_code == 200
    departed = ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"gate_weight_kg": "2400"})
    assert departed.status_code == 200, departed.text
    assert Decimal(departed.json()["weight_check"]["difference_kg"]) == 0
    first, second = get_note(ship, first), get_note(ship, second)
    assert first["dispatched_at"] == second["dispatched_at"]
    assert first["driver_name"] == second["driver_name"] == "Trip driver"
    assert first["gate_weight_kg"] is None and "Other customer" not in str(first["trip"])
    for lang in ("ar", "en"):
        report = build_manifest(ship.db, ship.ctx.tenant, ManifestParams(trip_id=UUID(trip["id"]), lang=lang), None)
        assert [stop["id"] for stop in report.document["loading_order"]] == [stop["id"] for stop in reversed(report.document["stops"])]
        note = build_note(ship.db, ship.ctx.tenant, DeliveryNoteParams(shipment_id=UUID(first["id"]), lang=lang), None)
        assert note.document["trip"]["shared"] and "Other customer" not in str(note.document)
        preview = ship.client.post("/api/v1/reports/shipping.trip_manifest/preview", json={"trip_id": trip["id"], "lang": lang})
        assert preview.status_code == 200, preview.text
        assert trip["trip_no"] in preview.text and "Other customer" in preview.text
    assert code(ship.client.post(f"{TRIPS}/{trip['id']}/complete")) == "TRIP_NOTES_PENDING"
    assert go(ship, first, "deliver", received_by_name="Receiver").status_code == 200
    assert go(ship, second, "fail", reason="site_closed").status_code == 200
    completed = ship.client.get(f"{TRIPS}/{trip['id']}").json()
    assert completed["status"] == "completed" and completed["has_exceptions"]
    returned = get_note(ship, second)["returns"][0]["id"]
    assert ship.client.post(f"/api/v1/shipping/returns/{returned}/receive", json={}).status_code == 200
    rescheduled = go(ship, second, "reschedule")
    assert rescheduled.status_code == 200 and rescheduled.json()["trip"] is None
    redeparted = go(ship, rescheduled.json(), "dispatch")
    assert redeparted.status_code == 200 and redeparted.json()["trip"]["id"] != trip["id"]


def test_shipping_screens_and_manifest_use_requested_customer_language(ship):
    ship.customer.name_ar = "عميل الرحلة"
    ship.customer.name_en = "Manifest customer"
    ship.db.add_all([
        Product(organization_id=ship.org.id, code="PRD-MANIFEST", key="manifest_strap",
                name_ar="شريط تغليف", name_en="Packing strap", created_by_user_id=ship.user.id),
        ListItem(organization_id=ship.org.id, list="city", key="riyadh", name_ar="الرياض", name_en="Riyadh"),
        ListItem(organization_id=ship.org.id, list="vehicle_type", key="box_truck", name_ar="شاحنة صندوق", name_en="Box truck"),
    ])
    ship.db.commit()
    second_customer = Customer(organization_id=ship.org.id, customer_code="C-MANIFEST",
                               name="Second customer", name_ar="العميل الثاني", name_en="Second customer")
    ship.db.add(second_customer)
    ship.db.commit()
    first_order, second_order = order_for(ship), order_for(ship, customer=second_customer)
    for order in (first_order, second_order):
        order.items[0].product_type = "manifest_strap"
    ship.db.commit()
    notes = []
    for customer, order, address in (
        (ship.customer, first_order, "Warehouse A, Gate 1"),
        (ship.customer, first_order, "Warehouse A, Gate 1"),
        (second_customer, second_order, "Warehouse B, Gate 2"),
    ):
        notes.append(ready_note(
            ship, note_type="sale", customer_id=str(customer.id), lines=[line(order, "1.25") for _ in range(6)],
            delivery_city="riyadh", delivery_address=address, consignee_name="Receiving desk", consignee_phone="0551234567",
        ))
    note = notes[0]
    trip = make_trip(ship, vehicle_type="box_truck", driver_phone="0557654321", driver_id_no="1234567890")
    attached = attach(ship, trip, *notes)
    assert attached.status_code == 200
    stops = sorted(attached.json()["stops"], key=lambda stop: not any(row["id"] == note["id"] for row in stop["notes"]))
    reordered = ship.client.put(f"{TRIPS}/{trip['id']}/stops", json={"stop_ids": [stop["id"] for stop in stops]})
    assert reordered.status_code == 200
    departed = ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"gate_weight_kg": "23"})
    assert departed.status_code == 200, departed.text
    assert go(ship, note, "deliver", received_by_name="Receiving desk").status_code == 200
    assert go(ship, notes[2], "fail", reason="site_closed").status_code == 200

    for lang, selected, other in (
        ("ar", "عميل الرحلة", "Manifest customer"),
        ("en", "Manifest customer", "عميل الرحلة"),
    ):
        headers = {"X-IORP-Language": lang}
        listed = ship.client.get(ROOT, headers=headers, params={"search": selected})
        assert listed.status_code == 200
        assert next(row for row in listed.json() if row["id"] == note["id"])["customer_name"] == selected
        detail = ship.client.get(f"{TRIPS}/{trip['id']}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["stops"][0]["customer_name"] == selected
        assert len(detail.json()["stops"]) == 2 and detail.json()["note_count"] == 3
        trips = ship.client.get(TRIPS, headers=headers, params={"search": selected})
        assert trips.status_code == 200 and trips.json()["items"][0]["id"] == trip["id"]
        preview = ship.client.post("/api/v1/reports/shipping.trip_manifest/preview",
                                   json={"trip_id": trip["id"], "lang": lang})
        assert preview.status_code == 200
        assert selected in preview.text and other not in preview.text
        assert preview.text.count('class="manifest-receiver"') == 3
        assert first_order.order_number in preview.text and second_order.order_number in preview.text
        for value in ("1234567890", "+966557654321", "+966551234567", "22.5", "2.22"):
            assert value in preview.text
        assert ("Site closed" if lang == "en" else "الموقع مغلق") in preview.text
        assert ("Gate weighing" if lang == "en" else "وزن البوابة") in preview.text
        assert ("Storekeeper" if lang == "en" else "أمين المستودع") in preview.text
        for english, arabic in (("Packing strap", "شريط تغليف"), ("Riyadh", "الرياض"), ("Box truck", "شاحنة صندوق")):
            assert (english if lang == "en" else arabic) in preview.text
            assert (arabic if lang == "en" else english) not in preview.text
        if sample_path := os.environ.get("MANIFEST_REVIEW_HTML_DIR"):
            output = Path(sample_path)
            output.mkdir(parents=True, exist_ok=True)

            class ReviewRenderer:
                def render(self, html, header, footer, landscape=False, margins=None):
                    for part, content in (("body", html), ("header", header), ("footer", footer)):
                        (output / f"manifest-{lang}-{part}.html").write_text(content, encoding="utf-8")
                    return b"%PDF-1.4", 1

            ReportingService(ship.db, ship.ctx.tenant, lambda _: True, "Reviewer", renderer=ReviewRenderer()).generate(
                "shipping.trip_manifest", {"trip_id": trip["id"], "lang": lang}, "pdf",
            )


def test_trip_enforces_cumulative_over_tolerance(ship):
    order = order_for(ship)
    notes = [sale(ship, line(order, "60")) for _ in range(2)]
    for note in notes:
        assert go(ship, note, "ready").status_code == 200
    trip = make_trip(ship)
    assert attach(ship, trip, *notes).status_code == 200
    failed = ship.client.post(f"{TRIPS}/{trip['id']}/depart")
    assert code(failed) == "OVER_TOLERANCE"
    offending = failed.json()["detail"]["lines"][0]
    assert offending["shipment_id"] in {note["id"] for note in notes}
    assert all(get_note(ship, note)["status"] == "ready" for note in notes)
    assert ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"overrides": {offending["line_id"]: "Approved excess"}}).status_code == 200
    overview = summary(ship, order)
    assert (overview["batch_count"], overview["trip_count"], overview["shared_trip_count"]) == (2, 1, 0)
    assert sorted(note["batch"] for note in overview["shipments"]) == [1, 2]


def test_split_creates_linked_drafts_preserving_three_decimal_quantities(ship):
    order = order_for(ship)
    response = ship.client.post(f"/api/v1/shipping/orders/{order.id}/split-batches", json={"batches": [
        {"date": "2026-10-04", "lines": [line(order, amount)]} for amount in ["33.333", "33.333", "33.334"]
    ]})
    assert response.status_code == 422  # the preview submits only order item IDs and quantities
    response = ship.client.post(f"/api/v1/shipping/orders/{order.id}/split-batches", json={"batches": [
        {"date": "2026-10-04", "lines": [{"order_item_id": str(order.items[0].id), "quantity": amount}]}
        for amount in ["33.333", "33.333", "33.334"]
    ]})
    assert response.status_code == 201, response.text
    notes = [get_note(ship, note) for note in response.json()]
    assert all(note["status"] == "draft" and note["batches"][0]["total"] == 3 for note in notes)
    assert [note["lines"][0]["quantity"] for note in notes] == ["33.333", "33.333", "33.334"]
    for note in notes:
        updated = ship.client.patch(f"{ROOT}/{note['id']}", json={
            "delivery_city": "Riyadh", "delivery_address": "Industrial area",
            "driver_name": "Batch driver", "driver_affiliation": "external", "vehicle_plate": "BATCH 100",
        })
        assert updated.status_code == 200, updated.text
        ready = go(ship, note, "ready")
        assert ready.status_code == 200, ready.text
        departed = go(ship, note, "dispatch")
        assert departed.status_code == 200, departed.text
        assert not departed.json()["trip"]["shared"]
    overview = summary(ship, order)
    assert (overview["batch_count"], overview["trip_count"], overview["shared_trip_count"]) == (3, 3, 0)


def test_shared_customer_pickup_completes_on_departure(ship):
    first = ready_note(ship, delivery_address=None, delivery_city=None)
    second = ready_note(ship, delivery_address=None, delivery_city=None, customer_id=None, customer_name="Second customer")
    trip = make_trip(ship, mode="customer_pickup", shipment_id=first["id"])
    assert attach(ship, trip, second).json()["shared"]
    assert get_note(ship, first)["delivery_method"] == "customer_pickup"
    response = ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"received_by_name": "Collector"})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "completed" and not response.json()["has_exceptions"]
    for note in (first, second):
        delivered = get_note(ship, note)
        assert delivered["status"] == "delivered"
        assert delivered["received_by_name"] == "Collector"
        assert delivered["delivered_at"] == delivered["dispatched_at"]
        assert delivered["driver_name"] == "Trip driver"


def test_note_ignores_legacy_transport_and_computes_gross(ship):
    note = ship.create(driver_name="Ignored", delivery_method="carrier", gross_weight="10",
                       packaging_weight="0.005", packaging_weight_unit="ton", other_weight="2")
    assert note["delivery_method"] is None and note["driver_name"] is None
    assert Decimal(note["gross_weight_kg"]) == 1207
    updated = ship.client.patch(f"{ROOT}/{note['id']}", json={"carrier_name": "Ignored", "other_weight": None})
    assert updated.status_code == 200 and updated.json()["carrier_name"] is None
    assert Decimal(updated.json()["gross_weight_kg"]) == 1205
    assert go(ship, note, "ready").status_code == 200
    trip = make_trip(ship, shipment_id=note["id"])
    result = ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"gate_weight_kg": "1206"}).json()
    assert Decimal(result["weight_check"]["difference_kg"]) == 1


def test_trip_actions_require_their_own_permissions(ship):
    trip = make_trip(ship)
    ship.ctx.auth_user.permissions.remove(P.TRIPS_DISPATCH)
    assert ship.client.post(f"{TRIPS}/{trip['id']}/depart").status_code == 403
    ship.ctx.auth_user.permissions.remove(P.TRIPS_MANAGE)
    assert ship.client.patch(f"{TRIPS}/{trip['id']}", json={"notes": "Forbidden"}).status_code == 403


def test_a_note_on_a_planned_trip_cannot_be_closed_and_its_history_names_the_trip(ship):
    from app.shipping.application.record_history_rest import _steps
    from app.shipping.infrastructure.models import Shipment

    note = ready_note(ship)
    trip = make_trip(ship)
    assert attach(ship, trip, note).status_code == 200
    row = ship.db.get(Shipment, UUID(note["id"]))
    row.attempt = 2  # a re-sent note: READY may be closed as not delivered, but not while loaded on a planned trip
    ship.db.commit()
    assert "close" not in get_note(ship, note)["actions"]
    assert code(go(ship, note, "close", reason="Customer refused")) == "NOTE_IN_TRIP"
    labels = {step["label"] for step in _steps(ship.db, ship.ctx.tenant, shipment_id=row.id)}
    assert "shipping.events.trip_added" in labels and not any("return_added" in label for label in labels)


def test_linked_order_property_supplies_unit_weight(ship):
    from app.masterdata.infrastructure.models import Product, ProductProperty

    product = Product(organization_id=ship.org.id, key="strap", code="TEST", name_ar="Strap", name_en="Strap",
                      created_by_user_id=ship.user.id)
    property = ProductProperty(key="per_roll", name_ar="Per roll", name_en="Per roll", kind="number",
                               unit="g", is_unit_weight=True, line_no=1)
    product.properties = [property]
    ship.db.add(product)
    order = order_for(ship)
    order.items[0].unit = "roll"
    order.items[0].requested_spec_json = {"per_roll": 2500}
    ship.db.commit()
    first = sale(ship, line(order, "4", unit="roll", unit_net_weight="999"))
    assert first["lines"][0]["unit_weight_from_order"]
    assert Decimal(first["lines"][0]["unit_net_weight"]) == Decimal("2.5")
    assert Decimal(first["weight_total_kg"]) == 10

    order.items[0].requested_spec_json = {"per_roll": "0.5"}
    ship.db.commit()
    fractional = sale(ship, line(order, "4", unit="roll"))
    assert Decimal(fractional["lines"][0]["unit_net_weight"]) == Decimal("0.0005")
    assert Decimal(fractional["weight_total_kg"]) == Decimal("0.002")

    property.unit = "ton"
    order.items[0].requested_spec_json = {"per_roll": "0.003"}
    ship.db.commit()
    second = sale(ship, line(order, "4", unit="roll"))
    assert Decimal(second["weight_total_kg"]) == 12

    order.items[0].requested_spec_json = {}
    ship.db.commit()
    third = sale(ship, line(order, "4", unit="roll", unit_net_weight="7"))
    assert not third["lines"][0]["unit_weight_from_order"]
    assert Decimal(third["weight_total_kg"]) == 28


def test_product_unit_weight_flag_constraints():
    import pytest
    from app.masterdata.api.schemas import PropertyInput
    from app.masterdata.domain.rules import MasterDataError, assert_template

    def property(key, unit, kind="number"):
        return PropertyInput(key=key, name_ar=key, name_en=key, unit=unit, kind=kind, is_unit_weight=True)

    for unit in ("g", "kg", "ton"):
        assert_template([property("mass", unit)])
    for invalid in (property("mass", "mm"), property("mass", "kg", "text")):
        with pytest.raises(MasterDataError, match="PRODUCT_UNIT_WEIGHT_INVALID"):
            assert_template([invalid])
    with pytest.raises(MasterDataError, match="PRODUCT_UNIT_WEIGHT_DUPLICATE"):
        assert_template([property("first", "kg"), property("second", "g")])


def test_a_planned_trip_can_change_date_driver_and_type_but_not_after_departure(ship):
    note = ready_note(ship, delivery_address="Riyadh warehouse")
    trip = make_trip(ship)
    assert attach(ship, trip, note).status_code == 200
    changed = ship.client.patch(f"{TRIPS}/{trip['id']}", json={"trip_date": "2026-10-06", "driver_name": "Relief driver",
                                                               "driver_affiliation": "external", "vehicle_plate": "NEW 200"})
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["trip_date"] == "2026-10-06" and body["driver_name"] == "Relief driver" and body["vehicle_plate"] == "NEW 200"
    assert "Relief driver" in (body["history"][-1]["reason"] or "")
    pickup = ship.client.patch(f"{TRIPS}/{trip['id']}", json={"mode": "customer_pickup", "driver_name": "Customer driver",
                                                              "vehicle_plate": "CUS 1"})
    assert pickup.status_code == 200, pickup.text
    assert pickup.json()["mode"] == "customer_pickup" and pickup.json()["driver_name"] == "Customer driver"
    departed = ship.client.post(f"{TRIPS}/{trip['id']}/depart", json={"received_by_name": "Customer driver"})
    assert departed.status_code == 200, departed.text
    late = ship.client.patch(f"{TRIPS}/{trip['id']}", json={"driver_name": "Too late"})
    assert late.status_code == 400 and code(late) == "TRIP_NOT_PLANNING"


def test_trip_list_searches_number_driver_plate_and_carrier_and_view_has_departure_time(ship):
    by_driver = make_trip(ship, driver_name="Search driver 50%", vehicle_plate="FIND 77")
    other = make_trip(ship, driver_name="Someone else", vehicle_plate="ZZZ 1")
    carrier = make_trip(ship, mode="carrier", driver_name=None, driver_affiliation=None, vehicle_plate=None, carrier_name="Fast cargo")

    def found(term):
        response = ship.client.get(TRIPS, params={"search": term})
        assert response.status_code == 200, response.text
        return {row["id"] for row in response.json()["items"]}

    assert found("search driver") == {by_driver["id"]}
    assert found("find 77") == {by_driver["id"]}
    assert found("FAST") == {carrier["id"]}
    assert found(other["trip_no"]) == {other["id"]}
    assert found("50%") == {by_driver["id"]}  # a "%" is matched literally, not as a wildcard
    assert by_driver["departed_at"] is None and by_driver["completed_at"] is None
