from datetime import timedelta, timezone
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from app.core.interfaces.record_history import can_read, earlier_steps, is_addition
from app.core.pagination import page_params, page_of, paginate, PageParams
from app.dependencies import get_db, get_current_tenant, permission_check, permission_checked_in_handler
from app.foundation.infrastructure.models import TenantActivityLog
from app.core.interfaces.user_directory import directory
from copy import deepcopy

router = APIRouter(tags=['record-history'])


@router.get('/record-history/{entity_type}/{entity_id}', dependencies=[Depends(permission_checked_in_handler('record_history:<entity.read>'))])
def history(entity_type: str, entity_id: UUID, params: PageParams = Depends(page_params),
            db=Depends(get_db), tenant=Depends(get_current_tenant), can=Depends(permission_check)):
    if not can_read(db, tenant, entity_type, entity_id, can):
        # Same response for absent/foreign/unauthorized entities; no existence leak.
        raise HTTPException(404, detail={'code': 'RECORD_HISTORY_UNAVAILABLE'})
    query = select(TenantActivityLog).where(TenantActivityLog.organization_id == tenant.organization_id,
        TenantActivityLog.entity_type == entity_type, TenantActivityLog.entity_id == entity_id
    ).order_by(TenantActivityLog.created_at.desc(), TenantActivityLog.id.desc())
    rows, logged = paginate(db, query, params)
    # One list per record: the steps the module kept before this history began for the record come after (older than)
    # every entry here, so each step is shown once — from its own table before, from this history since.
    steps = []
    if (earlier := earlier_steps(entity_type)) is not None:
        first = db.scalar(select(func.min(TenantActivityLog.created_at)).where(TenantActivityLog.organization_id == tenant.organization_id,
            TenantActivityLog.entity_type == entity_type, TenantActivityLog.entity_id == entity_id))
        cutoff = _utc(first) - timedelta(seconds=5) if first else None
        steps = sorted((s for s in earlier(db, tenant, entity_id) if cutoff is None or _utc(s['at']) < cutoff),
                       key=lambda s: _utc(s['at']), reverse=True)
    total = logged + len(steps)
    start = max(0, params.offset - logged)
    page_steps = steps[start:start + params.page_size - len(rows)] if len(rows) < params.page_size else []
    ids = {r.actor_id for r in rows if r.actor_id} | {s['actor_id'] for s in page_steps if s.get('actor_id')}

    def collect(value):
        if isinstance(value, dict):
            if value.get('user_id'):
                try:
                    ids.add(UUID(str(value['user_id'])))
                except ValueError:
                    pass
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
    for row in rows:
        collect(row.details)
    names = directory().names(db, tenant.organization_id, ids)

    def localized(value):
        if isinstance(value, dict):
            result = {k: localized(v) for k, v in value.items()}
            if value.get('user_id'):
                try:
                    result['name'] = names.get(UUID(str(value['user_id'])), value.get('name'))
                except ValueError:
                    pass
            return result
        return [localized(v) for v in value] if isinstance(value, list) else value
    def details(row):
        found = localized(deepcopy(row.details)) or {}
        # Entries written before additions were kept brief: who and when only.
        if is_addition(row.action) and isinstance(found, dict):
            found['changes'] = []
        return found
    items = [dict(id=r.id, action=r.action, actor_name=names.get(r.actor_id, r.actor_name), actor_id=r.actor_id,
                  created_at=r.created_at, details=details(r)) for r in rows]
    for index, step in enumerate(page_steps, start=start):
        extra = {k: v for k, v in step.items() if k not in ('at', 'actor_id', 'actor_name')}
        items.append(dict(id=f'earlier-{index}', action='earlier', actor_id=step.get('actor_id'),
                          actor_name=names.get(step.get('actor_id'), step.get('actor_name')), created_at=step['at'], details=extra))
    return page_of(items, total, params)


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
