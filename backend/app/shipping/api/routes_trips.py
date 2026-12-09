"""Tenant-scoped truck departure routes."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field

from app.core.pagination import PageParams, page_of, page_params, paginate
from app.core.interfaces.customer_delivery import localized_customer_names, matching_customer_ids
from app.core.reporting.routes import generate_response
from app.core.units import to_kilograms
from app.dependencies import get_current_tenant, get_current_user, get_db, permission_check, require_permission
from app.shipping.api.routes_shipments import attempt
from app.shipping.api.schemas import FulfilmentOverridesInput, ReasonInput, TripTransportInput, _Input
from app.shipping.application.trip_service import TripService
from app.shipping.domain import permissions as P, rules
from app.shipping.infrastructure.models import Shipment, Trip, TripStop
from sqlalchemy import select


router = APIRouter(prefix="/trips", tags=["shipping-trips"])
Mode = Literal["factory_delivery", "carrier", "customer_pickup"]
TripStatus = Literal["planning", "departed", "completed", "cancelled"]


class TripCreate(TripTransportInput):
    mode: Mode
    trip_date: date
    shipment_id: UUID | None = None


class TripUpdate(TripTransportInput):
    mode: Mode | None = None
    trip_date: date | None = None


class TripNotes(_Input):
    shipment_ids: list[UUID] = Field(min_length=1, max_length=100)


class StopOrder(_Input):
    stop_ids: list[UUID] = Field(max_length=100)


class TripDeparture(FulfilmentOverridesInput):
    received_by_name: str | None = Field(default=None, min_length=1, max_length=255)
    gate_weight_kg: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    gate_weight: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    gate_weight_unit: Literal["kg", "ton"] = "kg"


def service(db=Depends(get_db), tenant=Depends(get_current_tenant)):
    return TripService(db, tenant)


def change(s, trip_id, action):
    def run():
        trip = s.get(trip_id, lock=True)
        action(trip)
        s.db.flush()
        result = s.view(trip, detail=True)
        s.db.commit()
        return result
    return attempt(s.db, run)


@router.get("", dependencies=[Depends(require_permission(P.TRIPS_READ))])
def list_trips(status: TripStatus | None = None, date_from: date | None = None, date_to: date | None = None,
               search: str = Query(default="", max_length=60),
               page: PageParams = Depends(page_params), s=Depends(service)):
    query = select(Trip).where(Trip.organization_id == s.org)
    if status:
        query = query.where(Trip.status == status)
    if date_from:
        query = query.where(Trip.trip_date >= date_from)
    if date_to:
        query = query.where(Trip.trip_date <= date_to)
    if search.strip():
        text = search.strip()
        customer_ids = matching_customer_ids(s.db, s.org, text)
        stops = select(TripStop.trip_id).where(
            TripStop.organization_id == s.org,
            TripStop.customer_name.icontains(text, autoescape=True) | TripStop.customer_id.in_(customer_ids),
        )
        query = query.where(Trip.trip_no.icontains(text, autoescape=True) | Trip.driver_name.icontains(text, autoescape=True)
                            | Trip.vehicle_plate.icontains(text, autoescape=True) | Trip.carrier_name.icontains(text, autoescape=True)
                            | Trip.id.in_(stops))
    rows, total = paginate(s.db, query.order_by(Trip.trip_date.desc(), Trip.id.desc()), page)
    return page_of([s.view(trip) for trip in rows], total, page)


@router.get("/available-notes", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def available_notes(search: str = Query(default="", max_length=60), s=Depends(service)):
    customer_ids = matching_customer_ids(s.db, s.org, search)
    rows = list(s.db.scalars(select(Shipment).where(
        Shipment.organization_id == s.org, Shipment.status == rules.READY, Shipment.trip_id.is_(None),
        Shipment.shipment_no.icontains(search, autoescape=True) | Shipment.customer_name.icontains(search, autoescape=True)
        | Shipment.customer_id.in_(customer_ids),
    ).order_by(Shipment.shipment_date, Shipment.shipment_no).limit(50)))
    names = localized_customer_names(s.db, s.org, (note.customer_id for note in rows))
    return [dict(id=note.id, number=note.shipment_no, customer_name=names.get(note.customer_id, note.customer_name)) for note in rows]


@router.post("", status_code=201, dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def create_trip(data: TripCreate, s=Depends(service)):
    def run():
        trip = s.create(data.mode, data.trip_date, data.model_dump(exclude={"mode", "trip_date", "shipment_id"}, exclude_unset=True))
        if data.shipment_id is not None:
            s.add(trip, [data.shipment_id])
        result = s.view(trip, detail=True)
        s.db.commit()
        return result
    return attempt(s.db, run)


@router.get("/{trip_id}", dependencies=[Depends(require_permission(P.TRIPS_READ))])
def get_trip(trip_id: UUID, s=Depends(service)):
    return attempt(s.db, lambda: s.view(s.get(trip_id), detail=True))


@router.patch("/{trip_id}", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def update_trip(trip_id: UUID, data: TripUpdate, s=Depends(service)):
    return change(s, trip_id, lambda trip: s.update(trip, data.model_dump(exclude_unset=True, exclude={key for key in ("trip_date", "mode") if getattr(data, key) is None})))


@router.post("/{trip_id}/notes", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def add_notes(trip_id: UUID, data: TripNotes, s=Depends(service)):
    return change(s, trip_id, lambda trip: s.add(trip, data.shipment_ids))


@router.delete("/{trip_id}/notes/{shipment_id}", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def remove_note(trip_id: UUID, shipment_id: UUID, s=Depends(service)):
    return change(s, trip_id, lambda trip: s.remove(trip, shipment_id))


@router.put("/{trip_id}/stops", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def reorder_stops(trip_id: UUID, data: StopOrder, s=Depends(service)):
    return change(s, trip_id, lambda trip: s.reorder(trip, data.stop_ids))


@router.post("/{trip_id}/depart", dependencies=[Depends(require_permission(P.TRIPS_DISPATCH))])
def depart_trip(trip_id: UUID, data: TripDeparture | None = None, s=Depends(service), can=Depends(permission_check)):
    body = data or TripDeparture()
    gate = body.gate_weight_kg if body.gate_weight is None else to_kilograms(body.gate_weight, body.gate_weight_unit)
    return change(s, trip_id, lambda trip: s.depart(trip, gate, body.overrides, can_override=can(P.FULFILMENT_OVERRIDE), received_by=body.received_by_name))


@router.post("/{trip_id}/complete", dependencies=[Depends(require_permission(P.TRIPS_COMPLETE))])
def complete_trip(trip_id: UUID, s=Depends(service)):
    return change(s, trip_id, s.complete)


@router.post("/{trip_id}/cancel", dependencies=[Depends(require_permission(P.TRIPS_MANAGE))])
def cancel_trip(trip_id: UUID, data: ReasonInput, s=Depends(service)):
    return change(s, trip_id, lambda trip: s.cancel(trip, data.reason))


@router.get("/{trip_id}/manifest.pdf", dependencies=[Depends(require_permission(P.TRIPS_READ))])
def manifest(trip_id: UUID, lang: str = Query("ar", pattern="^(ar|en)$"), current=Depends(get_current_user), db=Depends(get_db)):
    return generate_response("shipping.trip_manifest", {"trip_id": str(trip_id), "lang": lang}, "pdf", current, db)
