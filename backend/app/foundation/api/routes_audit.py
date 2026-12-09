"""The organization's audit trail (ORG-AUDIT-002): read only — no endpoint creates, changes or deletes an entry."""
from datetime import datetime, timezone
import csv
from io import StringIO
from uuid import UUID
from app.foundation.application.user_directory import FoundationUserDirectory

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.pagination import PageParams, page_of, page_params, paginate
from app.dependencies import CurrentUserContext, get_db, require_permission
from app.foundation.domain.audit_labels import ENTITIES, action_label, entity_label
from app.foundation.domain.permission_catalog import PERMISSION_BY_CODE
from app.foundation.infrastructure.models import TenantAuditEntry as A

router = APIRouter(prefix="/audit-log", tags=["Tenant Audit"])
READ = require_permission("foundation:audit:read")
ENTITY_PATTERN = "^(" + "|".join(ENTITIES) + ")$"


def _filtered(organization_id, *, entity_type=None, action=None, actor_id=None, date_from=None, date_to=None, search=None):
    query = select(A).where(A.organization_id == organization_id)
    if entity_type:
        query = query.where(A.entity_type == entity_type)
    if action:
        query = query.where(A.action == action)
    if actor_id:
        query = query.where(A.actor_id == actor_id)
    if date_from:
        query = query.where(A.created_at >= date_from)
    if date_to:
        query = query.where(A.created_at <= date_to)
    if search and search.strip():
        like = f"%{search.strip()}%"
        query = query.where(or_(A.entity_name.ilike(like), A.actor_name.ilike(like)))
    return query


def _permission_names(details) -> dict:
    """The permission codes an entry mentions, with their names in both languages (the screens show names, not codes)."""
    codes = set()
    if isinstance(details, dict):
        for key in ("permission", "permission_code"):
            if isinstance(details.get(key), str):
                codes.add(details[key])
    return {c: dict(ar=PERMISSION_BY_CODE[c].name_ar, en=PERMISSION_BY_CODE[c].name_en) for c in codes if c in PERMISSION_BY_CODE}


def _target_user_id(entry: A) -> UUID | None:
    if entry.entity_type == "user" and entry.entity_id:
        try:
            return UUID(str(entry.entity_id))
        except ValueError:
            return None
    return None


def _user_names(db, organization_id, entries, *, lang=None):
    """Live names in the viewer's language for the people, customers and products the entries are about."""
    from app.foundation.application.entity_names import live_entity_names
    ids = {row.actor_id for row in entries}
    ids.update(_target_user_id(row) for row in entries)
    names = dict(FoundationUserDirectory().names(db, organization_id, ids, lang=lang))
    names.update(live_entity_names(db, organization_id, entries, lang))
    return names


def _entity_name(entry: A, names: dict):
    from app.foundation.application.entity_names import entity_name
    return names.get(_target_user_id(entry)) or entity_name(entry, names)


def _view(entry: A, names: dict) -> dict:
    return dict(id=entry.id, created_at=entry.created_at, action=entry.action, entity_type=entry.entity_type, entity_id=entry.entity_id,
                entity_name=_entity_name(entry, names), actor_id=entry.actor_id,
                actor_name=names.get(entry.actor_id, entry.actor_name), details=entry.details,
                permission_names=_permission_names(entry.details))


@router.get("")
def list_tenant_audit(entity_type: str | None = Query(None, pattern=ENTITY_PATTERN), action: str | None = Query(None, max_length=80),
                      actor_id: UUID | None = None, date_from: datetime | None = None, date_to: datetime | None = None,
                      search: str | None = Query(None, max_length=120), params: PageParams = Depends(page_params),
                      current: CurrentUserContext = Depends(READ), db: Session = Depends(get_db)):
    """One page of the trail, newest first (ARCH-PAGE-001)."""
    query = _filtered(current.tenant.organization_id, entity_type=entity_type, action=action, actor_id=actor_id,
                      date_from=date_from, date_to=date_to, search=search)
    rows, total = paginate(db, query.order_by(A.created_at.desc(), A.id.desc()), params)
    names = _user_names(db, current.tenant.organization_id, rows)
    return page_of([_view(r, names) for r in rows], total, params)


@router.get("/export")
def export_tenant_audit(locale: str = Query("ar", pattern="^(ar|en)$"), entity_type: str | None = Query(None, pattern=ENTITY_PATTERN),
                        action: str | None = Query(None, max_length=80), actor_id: UUID | None = None, date_from: datetime | None = None,
                        date_to: datetime | None = None, search: str | None = Query(None, max_length=120),
                        current: CurrentUserContext = Depends(READ), db: Session = Depends(get_db)):
    rows = list(db.scalars(_filtered(current.tenant.organization_id, entity_type=entity_type, action=action, actor_id=actor_id,
                                date_from=date_from, date_to=date_to, search=search).order_by(A.created_at.desc()).limit(10_000)))
    ar = locale == "ar"
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["الوقت", "العملية", "نوع السجل", "على", "بواسطة"] if ar else ["Time", "Action", "Record", "On", "By"])
    names = _user_names(db, current.tenant.organization_id, rows, lang=locale)
    for entry in rows:
        values = [entry.created_at.isoformat(), action_label(entry.action, locale), entity_label(entry.entity_type, locale), _entity_name(entry, names),
                  names.get(entry.actor_id, entry.actor_name) or ("النظام" if ar else "The system")]
        writer.writerow([("'" + str(v)) if v is not None and str(v).startswith(("=", "+", "-", "@")) else v for v in values])
    filename = f"organization-audit-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return Response(content=("﻿" + stream.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/{entry_id}")
def get_tenant_audit(entry_id: UUID, current: CurrentUserContext = Depends(READ), db: Session = Depends(get_db)):
    entry = db.scalar(select(A).where(A.id == entry_id, A.organization_id == current.tenant.organization_id))
    if entry is None:
        raise HTTPException(status_code=404, detail="Audit entry not found.")
    return _view(entry, _user_names(db, current.tenant.organization_id, [entry]))
