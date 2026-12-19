"""A synthetic production floor for the AI-001 insights tests: known weights and losses, and a unique canary in every
user-entered text and every identifying number, so a test can prove none of it reaches the snapshot.

Orders completed yesterday (all in kilograms, so weights are complete):
  heavy:   planned 1000 kg, scrap 50 kg, waste 30 kg  -> total loss 8.00 %, waste 3.00 %
  light:   planned  500 kg, scrap 10 kg, no waste     -> total loss 2.00 %, waste 0.00 %
  unknown: planned 20 rolls without a unit weight     -> weights missing, left out of the sums
Period loss (weighted): (80 + 10) / 1500 = 6.00 %; waste 30 / 1500 = 2.00 %.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from app.commercial.infrastructure.models import Customer
from app.production.infrastructure.models import (
    DowntimeEvent, ProductionDemand, ProductionOrder, ProductionOrderItem, ProductionOrderStatusHistory, ProductionResultEntry,
    WasteRecord, WorkCenter,
)

ALL_READS = frozenset({"production:production_orders:read", "production:results:read", "production:downtime_events:read",
                       "production:demands:read"})


def can(permissions=ALL_READS):
    return lambda code: code in permissions


def build_floor(db, org, user, *, open_stops: int = 12, weight: Decimal = Decimal(1000)) -> SimpleNamespace:
    canary = f"CANARY-{uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    center = WorkCenter(organization_id=org.id, code=f"WC-{uuid4().hex[:6]}", name=f"{canary} extruder")
    db.add(center)
    db.flush()

    def order(tag, quantity, unit, status="completed"):
        o = ProductionOrder(organization_id=org.id, production_order_number=f"{canary}-{tag}", work_center_id=center.id,
                            product_type=f"{canary} product", planned_quantity=quantity, unit=unit, status=status,
                            planned_start_date=now.date() - timedelta(days=5), planned_end_date=now.date() - timedelta(days=2),
                            created_by_user_id=user.id)
        db.add(o)
        db.flush()
        item = ProductionOrderItem(production_order_id=o.id, line_no=1, planned_quantity=quantity, unit=unit, notes=f"{canary} item notes")
        db.add(item)
        db.flush()
        if status == "completed":
            db.add(ProductionOrderStatusHistory(organization_id=org.id, production_order_id=o.id, from_status="in_progress",
                                                to_status="completed", action="complete", trigger="manual", actor_user_id=user.id,
                                                created_at=yesterday))
        return o, item

    def entry(o, item, disposition, quantity, unit="kg", **extra):
        row = ProductionResultEntry(organization_id=org.id, production_order_id=o.id, production_order_item_id=item.id,
                                    disposition=disposition, quantity=Decimal(quantity), unit=unit, counts_as_loss=disposition == "scrap",
                                    entry_type=extra.pop("entry_type", "original"), reason_code=f"{canary}-r",
                                    notes=f"{canary} entry notes", created_by_user_id=user.id, created_at=yesterday, **extra)
        db.add(row)
        db.flush()
        return row

    heavy, heavy_item = order("H", weight, "kg")
    entry(heavy, heavy_item, "stock_good", weight - 80)
    entry(heavy, heavy_item, "scrap", 50)
    db.add(WasteRecord(organization_id=org.id, production_order_id=heavy.id, work_center_id=center.id, waste_date=yesterday.date(),
                       quantity_wasted=Decimal(30), unit="kg", reason_code=f"{canary} waste", notes=f"{canary} waste notes",
                       created_by_user_id=user.id))
    light, light_item = order("L", Decimal(500), "kg")
    good = entry(light, light_item, "stock_good", 500)
    entry(light, light_item, "scrap", 10)
    # A correction of the good output (loss unchanged), carrying a canary in its reason.
    entry(light, light_item, "stock_good", -10, entry_type="correction", corrects_entry_id=good.id, correction_reason=f"{canary} correction")
    unknown, unknown_item = order("U", Decimal(20), "roll")
    entry(unknown, unknown_item, "stock_good", 20, unit="roll")
    late, _ = order("LATE", Decimal(100), "kg", status="in_progress")

    for n in range(open_stops):
        db.add(DowntimeEvent(organization_id=org.id, work_center_id=center.id, start_time=now - timedelta(hours=n + 1), category="breakdown",
                             planned=False, status="open", reason_code=f"{canary} stop", notes=f"{canary} stop notes",
                             created_by_user_id=user.id))
    customer = Customer(organization_id=org.id, customer_code=f"C-{uuid4().hex[:6]}", name=f"{canary} customer")
    db.add(customer)
    db.flush()
    db.add(ProductionDemand(organization_id=org.id, demand_number=f"{canary}-D", customer_id=customer.id, status="ready_for_planning",
                            request_date=now.date(), created_by_user_id=user.id))
    db.commit()
    return SimpleNamespace(canary=canary, center=center, heavy=heavy, light=light, unknown=unknown, late=late, customer=customer)
