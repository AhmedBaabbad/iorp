"""Internal trip sheet through the shared reporting pipeline."""
import json
from pathlib import Path
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from app.core.db import Base
from app.core.enum_i18n import enum_label
from app.core.interfaces.product_catalog import products
from app.core.interfaces.reference_lists import names as list_names
from app.core.reporting.contracts import CommonParams, ReportData, ReportDefinition, SectionDefinition
from app.core.reporting.registry import registry
from app.core.specifications import format_spec_value, thickness_value
from app.core.units import to_kilograms, unit_label
from app.shipping.application.trip_service import TripService
from app.shipping.domain import permissions as P, rules
from app.shipping.domain import returns as R
from app.shipping.infrastructure.models import ShipmentReturn
from .document import _num, _other_spec, _product_name


KEY = "shipping.trip_manifest"


class ManifestParams(CommonParams):
    trip_id: UUID


def manifest_labels(lang):
    return json.loads((Path(__file__).parent / "locales" / lang / "manifest.json").read_text(encoding="utf-8"))


def build(db, tenant, params, selected):
    service = TripService(db, tenant)
    try:
        trip = service.get(params.trip_id)
    except rules.ShippingError as error:
        raise HTTPException(error.status, detail={"code": error.code}) from error
    view = service.view(trip, detail=True, lang=params.lang)
    notes = {note.id: note for _, note in service.members(trip)}
    catalog = products(db, tenant.organization_id, {line.product_type for note in notes.values() for line in note.lines if line.product_type})
    city_names = list_names(db, tenant.organization_id, "city", {note.delivery_city for note in notes.values() if note.delivery_city}, params.lang)
    if trip.vehicle_type:
        vehicle_types = list_names(db, tenant.organization_id, "vehicle_type", [trip.vehicle_type], params.lang)
        view["vehicle_type"] = vehicle_types.get(trip.vehicle_type) or trip.vehicle_type
    labels = manifest_labels(params.lang)
    view["labels"] = labels
    view["status_label"] = labels["statuses"].get(trip.status)
    view["mode_label"] = labels["modes"].get(trip.mode)
    view["affiliation_label"] = labels["affiliations"].get(trip.driver_affiliation)
    departure = trip.departed_at
    orgs = Base.metadata.tables["foundation_organizations"].c
    zone = ZoneInfo(db.scalar(select(orgs.timezone).where(orgs.id == tenant.organization_id)) or "UTC")
    view["departed_at"] = departure.astimezone(zone).strftime("%d / %m / %Y  %H:%M") if departure else None
    delivery_returns = {
        (row.shipment_id, row.attempt): row
        for row in db.scalars(select(ShipmentReturn).where(
            ShipmentReturn.organization_id == tenant.organization_id,
            ShipmentReturn.shipment_id.in_(notes),
            ShipmentReturn.kind == R.DELIVERY,
            ShipmentReturn.status.not_in(R.VOID),
        ).order_by(ShipmentReturn.requested_at, ShipmentReturn.id))
    } if notes else {}
    sources = service.fulfilment.sources({line.order_item_id for note in notes.values() for line in note.lines if line.order_item_id})

    def specification(line):
        width = format_spec_value(line.width_mm, "mm", params.lang) if line.width_mm is not None else ""
        thickness = thickness_value(line.thickness_mm, line.thickness_max_mm)
        parts = [
            f"{labels['width']}: {width}" if width else "",
            f"{labels['thickness']}: {format_spec_value(thickness, 'mm', params.lang)}" if thickness is not None else "",
            _other_spec(line, catalog, params.lang),
        ]
        return " · ".join(filter(None, parts))

    for stop in view["stops"]:
        for row in stop["notes"]:
            row["city"] = city_names.get(row["city"]) or row["city"]
            note = notes[row["id"]]
            returned = delivery_returns.get((note.id, row["attempt"]))
            outcome = rules.NOT_DELIVERED if returned and row["status"] == rules.RETURNED else row["status"]
            row["outcome"] = labels["outcomes"].get(outcome)
            row["outcome_note"] = enum_label("shipping", "returnReason", returned.reason, params.lang) if returned else None
            if returned and returned.details:
                row["outcome_note"] = " · ".join(filter(None, (row["outcome_note"], returned.details)))
            if row["current_attempt"] and row["outcome"]:
                row["outcome_note"] = row["outcome_note"] or note.close_reason or note.delivery_notes
                if trip.mode == rules.CUSTOMER_PICKUP:
                    row["pickup_receiver"] = note.received_by_name
            order_numbers = {}
            for line in note.lines:
                source = sources.get(line.order_item_id)
                if source:
                    order, _ = source
                    order_numbers[order.id] = order.number
            for batch in row["batches"]:
                batch["order_no"] = order_numbers.get(batch["order_id"], batch["order_no"])
            row["lines"] = [
                dict(product=_product_name(line, catalog, params.lang), spec=specification(line),
                     quantity=_num(line.quantity), unit=unit_label(line.unit, params.lang),
                     weight=_num(to_kilograms(line.weight, line.weight_unit)) if line.weight is not None else None)
                for line in note.lines
            ]
    view["loading_order"] = list(reversed(view["stops"]))
    view["quantities"] = [(unit_label(unit, params.lang), _num(Decimal(value))) for unit, value in view["quantities"].items()]
    for key in ("net_weight", "packaging_weight", "other_weight", "gross_weight", "gate_weight_kg"):
        if view[key] is not None:
            view[key] = _num(Decimal(view[key]))
    if check := view["weight_check"]:
        for key in ("difference_kg", "difference_pct"):
            check[key] = _num(Decimal(check[key]))
    return ReportData(sections=[], orientation="portrait", subject=trip.trip_no, document=view)


def register_manifest():
    ar, en = manifest_labels("ar"), manifest_labels("en")
    registry.register(ReportDefinition(
        KEY, "shipping", ar["title"], en["title"], ManifestParams,
        (SectionDefinition("manifest", ar["section"], en["section"]),),
        P.TRIPS_READ, build, "trip_manifest.html", filename_prefix="TRP",
        layout_templates=("dn_document.html", "header.html", "footer.html"), listed=False, classification="external",
    ))
