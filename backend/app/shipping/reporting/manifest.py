"""Internal trip sheet through the shared reporting pipeline."""
from uuid import UUID

from fastapi import HTTPException

from app.core.interfaces.product_catalog import products
from app.core.interfaces.reference_lists import names as list_names
from app.core.reporting.contracts import CommonParams, ReportData, ReportDefinition, SectionDefinition
from app.core.reporting.registry import registry
from app.core.specifications import format_spec_value, thickness_value
from app.core.units import to_kilograms, unit_label
from app.shipping.application.trip_service import TripService
from app.shipping.domain import permissions as P, rules
from .document import _num, _other_spec, _product_name


KEY = "shipping.trip_manifest"


class ManifestParams(CommonParams):
    trip_id: UUID


def build(db, tenant, params, selected):
    service = TripService(db, tenant)
    try:
        trip = service.get(params.trip_id)
    except rules.ShippingError as error:
        raise HTTPException(error.status, detail={"code": error.code}) from error
    view = service.view(trip, detail=True)
    notes = {note.id: note for _, note in service.members(trip)}
    catalog = products(db, tenant.organization_id, {line.product_type for note in notes.values() for line in note.lines if line.product_type})
    city_names = list_names(db, tenant.organization_id, "city", {note.delivery_city for note in notes.values() if note.delivery_city}, params.lang)
    if trip.vehicle_type:
        vehicle_types = list_names(db, tenant.organization_id, "vehicle_type", [trip.vehicle_type], params.lang)
        view["vehicle_type"] = vehicle_types.get(trip.vehicle_type) or trip.vehicle_type
    ar = params.lang == "ar"
    status_labels = {
        "planning": ("جاهزة للنقل", "Ready for transport"),
        "departed": ("خرجت من المصنع", "Left the factory"),
        "completed": ("تم التسليم", "Delivered"),
        "cancelled": ("ملغاة", "Cancelled"),
    }
    view["status_label"] = status_labels[trip.status][0 if ar else 1]

    def specification(line):
        width = format_spec_value(line.width_mm, "mm", params.lang) if line.width_mm is not None else ""
        thickness = thickness_value(line.thickness_mm, line.thickness_max_mm)
        parts = [
            f"{'العرض' if ar else 'Width'}: {width}" if width else "",
            f"{'السماكة' if ar else 'Thickness'}: {format_spec_value(thickness, 'mm', params.lang)}" if thickness is not None else "",
            _other_spec(line, catalog, params.lang),
        ]
        return " · ".join(filter(None, parts))

    for stop in view["stops"]:
        for row in stop["notes"]:
            row["city"] = city_names.get(row["city"]) or row["city"]
            row["lines"] = [
                dict(product=_product_name(line, catalog, params.lang), spec=specification(line),
                     quantity=_num(line.quantity), unit=unit_label(line.unit, params.lang),
                     weight=_num(to_kilograms(line.weight, line.weight_unit)) if line.weight is not None else None)
                for line in notes[row["id"]].lines
            ]
    view["loading_order"] = list(reversed(view["stops"]))
    view["quantities"] = {unit_label(unit, params.lang): value for unit, value in view["quantities"].items()}
    return ReportData(sections=[], orientation="portrait", subject=trip.trip_no, document=view)


def register_manifest():
    registry.register(ReportDefinition(
        KEY, "shipping", "بيان تحميل الرحلة", "Trip manifest", ManifestParams,
        (SectionDefinition("manifest", "بيان التحميل", "Manifest"),),
        P.TRIPS_READ, build, "trip_manifest.html", filename_prefix="TRP", listed=False, classification="internal",
    ))
