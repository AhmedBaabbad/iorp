"""PR3: real module writers, strict rollback, language isolation and directory contracts."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4
from pathlib import Path
import re

import pytest
from sqlalchemy import select, func
from pydantic import ValidationError

from app.core.interfaces.activity_log import get_registered_activity_logger
from app.core.interfaces.user_directory import directory
from app.core.request_language import language, current_lang
from app.foundation.application.user_names import display_name
from app.foundation.infrastructure.models import TenantActivityLog, User
from app.foundation.api.schemas import AdminUserCreate, AdminUserUpdate, UserProfileUpdate
from tests.procurement.test_procurement import proc
from tests.shipping.test_shipments import ship
from tests.quality.test_quality_specifications import sq
from tests.quality.test_quality_inspections import q, result_env


def entries(env, kind, identity):
    return list(env.db.scalars(select(TenantActivityLog).where(TenantActivityLog.organization_id == env.org.id,
        TenantActivityLog.entity_type == kind, TenantActivityLog.entity_id == UUID(str(identity))).order_by(TenantActivityLog.created_at)))


def test_procurement_changes_noop_and_atomic_failure(proc, monkeypatch):
    row = proc.supplier()
    path = f"/api/v1/procurement/suppliers/{row['id']}"
    first = entries(proc, 'supplier', row['id'])
    assert first and first[-1].action == 'supplier.created'
    assert proc.client.patch(path, json={'name': row['name']}).status_code == 200
    assert len(entries(proc, 'supplier', row['id'])) == len(first)
    assert proc.client.patch(path, json={'name': 'New supplier'}).status_code == 200
    assert {'field': 'name', 'old': row['name'], 'new': 'New supplier'} in entries(proc, 'supplier', row['id'])[-1].details['changes']
    def broken(*args, **kwargs):
        raise RuntimeError('Required history unavailable')
    monkeypatch.setattr(get_registered_activity_logger(), 'log_activity_strict', broken)
    with pytest.raises(RuntimeError, match='Required history unavailable'):
        proc.client.patch(path, json={'name': 'Must roll back'})
    proc.db.expire_all()
    assert proc.client.get(path).json()['name'] == 'New supplier'


def test_shipping_create_edit_status_and_scope(ship):
    row = ship.create(driver_name='Driver', driver_affiliation='external', vehicle_plate='ABC 123')
    path = f"/api/v1/shipping/shipments/{row['id']}"
    assert ship.client.patch(path, json={'notes': 'Reviewed'}).status_code == 200
    response = ship.client.post(path+'/ready')
    assert response.status_code == 200, response.text
    found = entries(ship, 'shipment', row['id'])
    assert {'shipment.created', 'shipment.updated', 'shipment.ready'} <= {r.action for r in found}
    endpoint = f"/api/v1/record-history/shipment/{row['id']}"
    assert ship.client.get(endpoint).json()['total'] == len(found)
    assert ship.client.get(endpoint.replace(row['id'], str(uuid4()))).status_code == 404
    ship.ctx.auth_user.permissions.clear()
    assert ship.client.get(endpoint).status_code == 404


def test_quality_line_noop_activation_and_history_failure(sq, monkeypatch):
    spec = sq.spec(activate=False)
    path = f"/api/v1/quality/quality-specifications/{spec['id']}"
    initial = len(entries(sq, 'quality_specification', spec['id']))
    # Replacing equal lines must not create fictitious removed/added history.
    fields = ('parameter_id','target_source','order_spec_key','target_value','tolerance_minus','tolerance_plus','min_value','max_value','requirement_ar','requirement_en','acceptance_ar','acceptance_en','method_ar','method_en','readings_required')
    assert sq.client.patch(path, json={'lines': [{k: line[k] for k in fields} for line in spec['lines']]}).status_code == 200
    assert len(entries(sq, 'quality_specification', spec['id'])) == initial
    assert sq.client.post(path+'/activate').status_code == 200
    event = entries(sq, 'quality_specification', spec['id'])[-1]
    assert event.action == 'quality_specification.activated'
    assert any(c['field'] == 'status' and c['new'] == 'active' for c in event.details['changes'])


def test_masterdata_and_workforce_and_production_writers(proc):
    from app.masterdata.domain.permissions import ALL as MD
    from app.production.domain.permissions import ALL as P
    proc.grant(*MD, *P, 'workforce:members:create', 'workforce:members:update', 'workforce:members:read')
    product = proc.client.post('/api/v1/masterdata/products', json={'name_ar': 'منتج', 'name_en': 'Product'}).json()
    assert 'id' in product, product
    response = proc.client.patch('/api/v1/masterdata/products/'+product['id'], json={'notes': 'Changed'})
    assert response.status_code == 200, response.text
    assert entries(proc, 'masterdata_product', product['id'])[-1].details['changes'] == [{'field': 'notes', 'old': None, 'new': 'Changed'}]
    worker = proc.client.post('/api/v1/workforce-members', json={'full_name':'عامل', 'worker_type':'operator','employment_type':'employee'})
    assert worker.status_code == 201, worker.text
    identity = worker.json()['id']
    response = proc.client.patch('/api/v1/workforce-members/'+identity, json={'notes':'Reviewed'})
    assert response.status_code == 200, response.text
    assert entries(proc, 'workforce_member', identity)[-1].details['changes']
    center = proc.client.post('/api/v1/production/work-centers', json={'name':'Line'})
    assert center.status_code == 201, center.text
    identity = center.json()['id']
    assert proc.client.patch('/api/v1/production/work-centers/'+identity, json={'notes':'Reviewed'}).status_code == 200
    assert entries(proc, 'work_center', identity)[-1].details['changes']


def test_user_names_and_context_are_isolated(db, test_user, test_org):
    test_user.full_name, test_user.full_name_en = 'أحمد', 'Ahmed'
    db.commit()
    assert current_lang() == 'ar'
    assert display_name(test_user) == 'أحمد'
    with language('en'):
        assert directory().names(db, test_org.id, [test_user.id])[test_user.id] == 'Ahmed'
        assert directory().search_users(db, test_org.id, 'أحمد')[0]['name'] == 'Ahmed'
        assert directory().search_users(db, test_org.id, 'Ahmed')[0]['name'] == 'Ahmed'
    assert directory().names(db, test_org.id, [test_user.id])[test_user.id] == 'أحمد'
    assert not directory().names(db, uuid4(), [test_user.id])
    test_user.preferred_locale = 'en'
    db.commit()
    assert directory().contacts(db, test_org.id, [test_user.id])[test_user.id][0] == 'Ahmed'
    test_user.full_name_en = None
    assert display_name(test_user, 'en') == 'أحمد'


@pytest.mark.parametrize('schema', [AdminUserUpdate, UserProfileUpdate])
def test_both_names_required_when_either_is_saved(schema):
    with pytest.raises(ValidationError):
        schema(full_name=' Arabic ')
    with pytest.raises(ValidationError):
        schema(full_name=' Arabic ', full_name_en='   ')
    item = schema(full_name=' Arabic ', full_name_en=' English ')
    assert item.full_name == 'Arabic' and item.full_name_en == 'English'
    assert schema().model_fields_set == set()


def test_history_header_live_actor_people_and_archival(proc):
    proc.user.full_name, proc.user.full_name_en = 'عربي', 'English person'
    proc.db.commit()
    row = proc.supplier()
    event = entries(proc, 'supplier', row['id'])[0]
    event.details = {**event.details, 'changes':[{'field':'owner_user_id','old':None,'new':{'user_id':str(proc.user.id),'name':'اسم قديم'}}]}
    event.actor_name = 'Old name'
    event.action = 'supplier.updated'  # an edit: creation entries carry no field values
    event.created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
    proc.db.commit()
    from app.foundation.application.activity_archive import _purge
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    _purge(proc.db, proc.org.id, start, start+timedelta(days=32))
    proc.db.commit()
    path=f"/api/v1/record-history/supplier/{row['id']}"
    for lang, name in [('ar','عربي'),('en','English person'),('unknown','عربي')]:
        response=proc.client.get(path, headers={'X-IORP-Language':lang})
        assert response.status_code == 200, response.text
        item=response.json()['items'][0]
        assert item['actor_name'] == name
        assert item['details']['changes'][0]['new']['name'] == name


def test_no_direct_user_name_reads_outside_foundation_platform():
    root=Path(__file__).parents[1]/'app'
    violations=[]
    for path in root.rglob('*.py'):
        if path.relative_to(root).parts[0] in ('foundation','platform'):
            continue
        text=path.read_text(encoding='utf-8-sig')
        if re.search(r'\b(?:User|users|u)\.(?:c\.)?full_name\b', text):
            violations.append(str(path.relative_to(root)))
    assert not violations


def test_history_child_parent_keys_exist_in_the_registered_models():
    import ast
    import importlib
    from sqlalchemy import inspect
    for family in ('shipping','quality','procurement','masterdata','production','workforce'):
        module=importlib.import_module(f'app.{family}.application.record_history_rest')
        tree=ast.parse(Path(module.__file__).read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Name) or node.func.id!='register_model':
                continue
            for kw in node.keywords:
                if kw.arg=='parent' and isinstance(kw.value,ast.Lambda):
                    body=kw.value.body
                    if isinstance(body,ast.Call) and isinstance(body.func,ast.Name) and body.func.id=='parent_record':
                        model=getattr(module,node.args[0].id)
                        assert body.args[3].value in inspect(model).columns, model.__name__


@pytest.mark.parametrize('family', ['shipping', 'quality', 'masterdata', 'production', 'workforce'])
def test_each_family_noop_scope_and_strict_rollback(family, request, monkeypatch):
    from app.masterdata.domain.permissions import ALL as MD
    from app.production.domain.permissions import ALL as P
    if family == 'shipping':
        env = request.getfixturevalue('ship')
        row = env.create()
        path, kind, field = '/api/v1/shipping/shipments/', 'shipment', 'notes'
    elif family == 'quality':
        env = request.getfixturevalue('sq')
        row = env.spec(activate=False)
        path, kind, field = '/api/v1/quality/quality-specifications/', 'quality_specification', 'title'
    else:
        env = request.getfixturevalue('proc')
        env.grant(*MD, *P, 'workforce:members:create', 'workforce:members:update', 'workforce:members:read')
        path, kind, field, body = {
            'masterdata': ('/api/v1/masterdata/products/', 'masterdata_product', 'notes', {'name_ar': 'Product', 'name_en': 'Product'}),
            'production': ('/api/v1/production/work-centers/', 'work_center', 'notes', {'name': 'Line'}),
            'workforce': ('/api/v1/workforce-members/', 'workforce_member', 'notes', {'full_name': 'Worker', 'worker_type': 'operator', 'employment_type': 'employee'}),
        }[family]
        response = env.client.post(path.rstrip('/'), json=body)
        assert response.status_code == 201, response.text
        row = response.json()
    identity = row['id']
    baseline = len(entries(env, kind, identity))
    response = env.client.patch(path+identity, json={field: row.get(field)})
    assert response.status_code == 200, response.text
    assert len(entries(env, kind, identity)) == baseline
    history = f'/api/v1/record-history/{kind}/{identity}'
    assert env.client.get(history).status_code == 200
    tenant = env.ctx.tenant
    from app.core.tenancy import TenantContext
    env.ctx.tenant = TenantContext(tenant.user_id, uuid4(), permissions=tenant.permissions)
    assert env.client.get(history).status_code == 404
    env.ctx.tenant = tenant
    permissions = env.ctx.auth_user.permissions
    env.ctx.auth_user.permissions = set()
    assert env.client.get(history).status_code == 404
    env.ctx.auth_user.permissions = permissions
    def broken(*args, **kwargs):
        raise RuntimeError('Strict history failure')
    monkeypatch.setattr(get_registered_activity_logger(), 'log_activity_strict', broken)
    with pytest.raises(RuntimeError, match='Strict history failure'):
        env.client.patch(path+identity, json={field: 'Must roll back'})
    env.db.expire_all()
    assert env.client.get(path+identity).json()[field] == row.get(field)
    assert len(entries(env, kind, identity)) == baseline
