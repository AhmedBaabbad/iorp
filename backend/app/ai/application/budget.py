"""The monthly cost cap as a hard limit: reserve, then settle (AI-001 spec §6.3).

One rule for every transition that touches the budget: reserving, settling, settling a stale reservation and
correcting a cost each run in a short transaction that starts by locking the organization's settings row
(SELECT ... FOR UPDATE) and ends with a commit. Two transitions of one organization never interleave, and the lock is
never held while the provider is called. Spent and reserved are read in one query, inside the same transaction.

The amount a row counts for: cost_actual if known, else cost_provisional, else reserved_cost while pending, else 0.
The month is the UTC calendar month of created_at; a later correction counts in the row's own month.
SQLite has no FOR UPDATE: the concurrency guarantees are proven on PostgreSQL (tests/ai/test_ai_cost_cap_concurrency.py).
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.ai.domain import usage as U
from app.ai.infrastructure.models import AiOrganizationSettings, AiUsageEvent
from app.ai.providers.base import Price
from app.core.utils import utc_now

_PLACES = Decimal("0.000001")  # Numeric(12, 6)


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_PLACES)


def month_start(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def max_cost(input_upper: int, price: Price, max_output_tokens: int) -> Decimal:
    """The most a request can cost: input bytes (a token is at least one byte) and the output limit, at the price."""
    return _money(Decimal(input_upper) * price.input + Decimal(max_output_tokens) * price.output)


def actual_cost(price: Price, input_tokens: int | None, output_tokens: int | None) -> Decimal | None:
    """IORP's own cost from the tokens the provider reported; None when it reported none."""
    if input_tokens is None or output_tokens is None:
        return None
    return _money(Decimal(input_tokens) * price.input + Decimal(output_tokens) * price.output)


def lock(db: Session, organization_id: UUID) -> AiOrganizationSettings | None:
    """Begin a budget transition: lock the organization's settings row (none = AI never switched on)."""
    return db.scalars(
        select(AiOrganizationSettings).where(AiOrganizationSettings.organization_id == organization_id)
        .with_for_update().execution_options(populate_existing=True)
    ).first()


def totals(db: Session, organization_id: UUID, since: datetime) -> tuple[Decimal, Decimal]:
    """(reserved, spent) of the organization since `since`, in one query."""
    E = AiUsageEvent
    reserved, spent = db.execute(
        select(func.coalesce(func.sum(E.reserved_cost).filter(E.status == U.PENDING), 0),
               func.coalesce(func.sum(func.coalesce(E.cost_actual, E.cost_provisional)).filter(E.status != U.PENDING), 0))
        .where(E.organization_id == organization_id, E.created_at >= since)
    ).one()
    return _money(reserved), _money(spent)


def settle_stale(db: Session, organization_id: UUID, now: datetime, timeout_seconds: float) -> int:
    """Under the caller's lock: a pending row older than the timeout + the grace becomes reservation_expired at its
    reserved cost. Until then it counts as reserved, so the cap is never exceeded; nothing is released silently."""
    E = AiUsageEvent
    cutoff = now - timedelta(seconds=timeout_seconds + U.STALE_GRACE_SECONDS)
    return db.execute(
        update(E).where(E.organization_id == organization_id, E.status == U.PENDING, E.created_at < cutoff)
        .values(status=U.RESERVATION_EXPIRED, cost_provisional=E.reserved_cost, settled_at=now)
        .execution_options(synchronize_session=False)
    ).rowcount


@dataclass(frozen=True)
class Reservation:
    status: str  # pending (go ahead), cost_cap_reached or disabled
    event_id: UUID


def reserve(db: Session, row: dict, cost: Decimal, *, timeout_seconds: float, now: datetime | None = None) -> Reservation:
    """Reserve `cost` for one request, or record why not. `row` holds the ledger fields known so far."""
    now = now or utc_now()
    organization_id = row["organization_id"]
    try:
        settings = lock(db, organization_id)
        if settings is None or not settings.enabled:
            event = AiUsageEvent(**_without_payload(row), status=U.DISABLED, created_at=now)
        else:
            settle_stale(db, organization_id, now, timeout_seconds)
            reserved, spent = totals(db, organization_id, month_start(now))
            if spent + reserved + cost > _money(settings.monthly_cost_cap):
                event = AiUsageEvent(**row, status=U.COST_CAP_REACHED, created_at=now)
            else:
                event = AiUsageEvent(**row, status=U.PENDING, reserved_cost=cost, created_at=now)
        db.add(event)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return Reservation(event.status, event.id)


def _without_payload(row: dict) -> dict:
    """A disabled row is written before any payload exists (spec §6.1): drop what the payload gave."""
    return {k: v for k, v in row.items() if k not in ("sections", "orders_sent", "payload_sha256", "provider")}


def settle(db: Session, organization_id: UUID, event_id: UUID, status: str, *, cost: Decimal | None,
           now: datetime | None = None, **fields) -> bool:
    """Settle a pending row once (idempotent): `cost` is the actual cost, or None to charge the reservation
    provisionally. False when the row was already settled (a stale reservation): nothing changes then except, if the
    actual cost is known, a single correction of the provisional cost."""
    now = now or utc_now()
    E = AiUsageEvent
    try:
        lock(db, organization_id)
        values = dict(fields, status=status, settled_at=now)
        if cost is None:
            values["cost_provisional"] = E.reserved_cost
        else:
            values["cost_actual"] = cost
        applied = db.execute(
            update(E).where(E.id == event_id, E.organization_id == organization_id, E.status == U.PENDING)
            .values(**values).execution_options(synchronize_session=False)
        ).rowcount == 1
        if not applied and cost is not None:
            _correct(db, organization_id, event_id, cost, now)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return applied


def correct(db: Session, organization_id: UUID, event_id: UUID, cost: Decimal, now: datetime | None = None) -> bool:
    """Write the actual cost of a provisionally charged row once (a late result, or a later match with the provider's
    invoice). The status and the month do not change; cost_provisional stays as the trace."""
    try:
        lock(db, organization_id)
        corrected = _correct(db, organization_id, event_id, cost, now or utc_now())
        db.commit()
    except Exception:
        db.rollback()
        raise
    return corrected


def _correct(db: Session, organization_id: UUID, event_id: UUID, cost: Decimal, now: datetime) -> bool:
    E = AiUsageEvent
    return db.execute(
        update(E).where(E.id == event_id, E.organization_id == organization_id, E.status != U.PENDING,
                        E.cost_provisional.is_not(None), E.cost_actual.is_(None))
        .values(cost_actual=cost, cost_corrected_at=now).execution_options(synchronize_session=False)
    ).rowcount == 1
