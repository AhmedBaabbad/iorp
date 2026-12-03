from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import select
from app.dependencies import get_db,get_current_tenant,require_permission
from app.core.authorization.scope_resolver import resolve_effective_scope
from app.core.interfaces.authorization_policy import AccessScope
from app.core.contact_records import view
from app.commercial.application.customer_directory import save_record
from app.core.pagination import PageParams,paginate,page_of
from app.commercial.infrastructure.models import Customer
from app.commercial.infrastructure.contact_models import CustomerContact,CustomerSite

router=APIRouter(prefix='/commercial/customers/{customer_id}',tags=['customer-directory'],dependencies=[Depends(require_permission('commercial:customers:read'))])


def parent(db,tenant,cid,lock=False):
    q=select(Customer).where(Customer.organization_id==tenant.organization_id,Customer.id==cid)
    scope=resolve_effective_scope(db,tenant.user_id,tenant.organization_id,'commercial:customers:read',tenant.is_organization_root)
    if scope!=AccessScope.ORGANIZATION:q=q.where(Customer.sales_owner_user_id==tenant.user_id)
    if lock:
        write_scope=resolve_effective_scope(db,tenant.user_id,tenant.organization_id,'commercial:customers:update',tenant.is_organization_root)
        if write_scope!=AccessScope.ORGANIZATION:q=q.where(Customer.sales_owner_user_id==tenant.user_id)
    row=db.scalar(q.with_for_update() if lock else q)
    if not row:raise HTTPException(404,'CUSTOMER_NOT_FOUND')
    return row


def model(kind):
    if kind not in ('contacts','sites'):raise HTTPException(404,'DIRECTORY_UNKNOWN')
    return CustomerContact if kind=='contacts' else CustomerSite


@router.get('/directory/{kind}')
def listing(customer_id:UUID,kind:str,search:str=Query('',max_length=120),page:int|None=Query(None,ge=1),page_size:int=Query(50,ge=1,le=100),db=Depends(get_db),tenant=Depends(get_current_tenant)):
    parent(db,tenant,customer_id)
    m=model(kind)
    query=select(m).where(m.organization_id==tenant.organization_id,m.customer_id==customer_id,
        m.name.icontains(search,autoescape=True)).order_by(m.is_default.desc(),m.name,m.id)
    def views(rows):
        result=[view(r) for r in rows]
        if kind=='sites':
            ids=[r['contact_id'] for r in result if r['contact_id']]
            names=dict(db.execute(select(CustomerContact.id,CustomerContact.name).where(
                CustomerContact.organization_id==tenant.organization_id,CustomerContact.customer_id==customer_id,
                CustomerContact.id.in_(ids))).all()) if ids else {}
            for row in result:row['contact_name']=names.get(row['contact_id'])
        return result
    if page is None:return views(db.scalars(query.limit(100)))
    params=PageParams(page=page,page_size=page_size)
    rows,total=paginate(db,query,params)
    return page_of(views(rows),total,params)


def write(db,tenant,customer_id,kind,payload,record_id=None):
    customer=parent(db,tenant,customer_id,lock=True)
    model(kind)
    return save_record(db,tenant,customer,kind,payload,record_id)


@router.post('/directory/{kind}',status_code=201,dependencies=[Depends(require_permission('commercial:customers:update'))])
def create(customer_id:UUID,kind:str,payload:dict,db=Depends(get_db),tenant=Depends(get_current_tenant)):
    return write(db,tenant,customer_id,kind,payload)


@router.put('/directory/{kind}/{record_id}',dependencies=[Depends(require_permission('commercial:customers:update'))])
def update(customer_id:UUID,kind:str,record_id:UUID,payload:dict,db=Depends(get_db),tenant=Depends(get_current_tenant)):
    return write(db,tenant,customer_id,kind,payload,record_id)
