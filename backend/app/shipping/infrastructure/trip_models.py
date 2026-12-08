"""Truck departures and their delivery stops."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.utils import TZDateTime, utc_now


class TripCounter(Base):
    __tablename__ = "shipping_trip_counters"

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("foundation_organizations.id"), primary_key=True)
    year: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(default=0)


class Trip(Base):
    __tablename__ = "shipping_trips"
    __table_args__ = (
        UniqueConstraint("organization_id", "trip_no", name="uq_shipping_trips_org_no"),
        Index("ix_shipping_trips_org_date", "organization_id", "trip_date"),
        CheckConstraint("status IN ('planning','departed','completed','cancelled')", name="ck_shipping_trips_status"),
        CheckConstraint("mode IN ('factory_delivery','carrier','customer_pickup')", name="ck_shipping_trips_mode"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("foundation_organizations.id"))
    trip_no: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="planning")
    mode: Mapped[str] = mapped_column(String(20))
    trip_date: Mapped[date]
    driver_id: Mapped[UUID | None]
    vehicle_id: Mapped[UUID | None]
    carrier_id: Mapped[UUID | None]
    driver_name: Mapped[str | None] = mapped_column(String(200))
    driver_phone: Mapped[str | None] = mapped_column(String(30))
    driver_id_no: Mapped[str | None] = mapped_column(String(40))
    driver_affiliation: Mapped[str | None] = mapped_column(String(16))
    vehicle_plate: Mapped[str | None] = mapped_column(String(40))
    vehicle_type: Mapped[str | None] = mapped_column(String(80))
    carrier_name: Mapped[str | None] = mapped_column(String(200))
    tracking_no: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    gate_weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    departed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    departed_by_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("foundation_users.id"))
    completed_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(TZDateTime)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("foundation_users.id"))
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime, default=utc_now, onupdate=utc_now)


class TripStop(Base):
    __tablename__ = "shipping_trip_stops"
    __table_args__ = (
        UniqueConstraint("trip_id", "sequence", name="uq_shipping_trip_stops_sequence"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("foundation_organizations.id"))
    trip_id: Mapped[UUID] = mapped_column(ForeignKey("shipping_trips.id", ondelete="CASCADE"))
    sequence: Mapped[int]
    customer_id: Mapped[UUID | None]
    customer_name: Mapped[str] = mapped_column(String(255))


class TripNote(Base):
    __tablename__ = "shipping_trip_notes"
    __table_args__ = (
        Index("uq_shipping_trip_notes_active_attempt", "shipment_id", "attempt", unique=True,
              postgresql_where=text("released_at IS NULL"), sqlite_where=text("released_at IS NULL")),
        Index("ix_shipping_trip_notes_stop", "stop_id"),
    )

    trip_id: Mapped[UUID] = mapped_column(ForeignKey("shipping_trips.id", ondelete="CASCADE"), primary_key=True)
    shipment_id: Mapped[UUID] = mapped_column(ForeignKey("shipping_shipments.id"), primary_key=True)
    stop_id: Mapped[UUID] = mapped_column(ForeignKey("shipping_trip_stops.id", ondelete="CASCADE"))
    attempt: Mapped[int]
    released_at: Mapped[datetime | None] = mapped_column(TZDateTime)


class TripEvent(Base):
    __tablename__ = "shipping_trip_events"
    __table_args__ = (Index("ix_shipping_trip_events_trip_time", "trip_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    trip_id: Mapped[UUID] = mapped_column(ForeignKey("shipping_trips.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(40))
    actor_user_id: Mapped[UUID] = mapped_column(ForeignKey("foundation_users.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, default=utc_now)
