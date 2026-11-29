from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.core.interfaces.record_history import can_read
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
    rows, total = paginate(db, query, params)
    ids = {r.actor_id for r in rows if r.actor_id}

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
    return page_of([dict(id=r.id, action=r.action, actor_name=names.get(r.actor_id, r.actor_name), actor_id=r.actor_id,
                        created_at=r.created_at, details=localized(deepcopy(r.details))) for r in rows], total, params)
