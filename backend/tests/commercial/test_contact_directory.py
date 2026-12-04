from dataclasses import replace
from uuid import uuid4,UUID
from sqlalchemy import select
from tests.commercial.test_customer_reports import env,reports_env,result_env
from app.commercial.infrastructure.models import Customer
from app.commercial.infrastructure.contact_models import CustomerContact

def setup(e):
    e.ctx.auth_user.permissions.update({'commercial:customers:update','shipping:shipments:create','shipping:shipments:update'})
    return f'/api/v1/commercial/customers/{e.customer.id}/directory'


def test_contact_and_site_directories_honor_page_size(env):
    from tests.pagination_assertions import assert_paged_contract
    base = setup(env)
    for number in range(3):
        for kind in ("contacts", "sites"):
            response = env.client.post(f"{base}/{kind}", json=dict(name=f"Paging {number}", address="Street" ) if kind == "sites" else dict(name=f"Paging {number}"))
            assert response.status_code == 201, response.text
    for kind in ("contacts", "sites"):
        assert_paged_contract(env.client, f"{base}/{kind}", search="Paging", ctx=env.ctx, scoped=True)

def test_customer_contacts_defaults_and_scoping(env):
    e=env;base=setup(e)
    first=e.client.post(base+'/contacts',json=dict(name='First',is_default=True))
    assert first.status_code==201,first.text
    second=e.client.post(base+'/contacts',json=dict(name='Second',is_default=True)).json()
    old=e.db.get(CustomerContact,UUID(first.json()['id']))
    assert old.is_default is False and old.version==2
    assert e.client.put(base+'/contacts/'+str(old.id),json=dict(name='Stale',version=1)).status_code==409
    assert e.client.post(base+'/sites',json=dict(name='Factory',address='Industrial area',contact_id=second['id'])).status_code==201
    foreign=Customer(organization_id=e.org.id,customer_code='SECOND',name='Other',sales_owner_user_id=e.user.id)
    e.db.add(foreign);e.db.commit()
    assert e.client.post(f'/api/v1/commercial/customers/{foreign.id}/directory/sites',json=dict(name='Invalid',address='A',contact_id=second['id'])).status_code==422
    assert e.client.get(f'/api/v1/commercial/customers/{uuid4()}/directory/contacts').status_code==404
    assert e.client.post(base+'/contacts',json=dict(name='Scope injection',organization_id=str(uuid4()))).status_code==422
    e.ctx.auth_user.permissions.discard('commercial:customers:update')
    assert e.client.post(base+'/contacts',json=dict(name='Unauthorized')).status_code==403

def test_shipping_copies_customer_site_and_contact_without_live_refresh(env):
    e=env;base=setup(e)
    contact=e.client.post(base+'/contacts',json=dict(name='Receiver',phone='0551234567')).json()
    site=e.client.post(base+'/sites',json=dict(name='Factory',address='Original address',contact_id=contact['id'])).json()
    body=dict(customer_id=str(e.customer.id),delivery_site_id=site['id'],shipment_date='2026-10-13',delivery_method='factory_delivery',lines=[dict(description='Product',quantity='1',unit='kg')])
    response=e.client.post('/api/v1/shipping/shipments',json=body)
    assert response.status_code==201,response.text
    shipment=response.json()
    assert shipment['delivery_address']=='Original address' and shipment['consignee_name']=='Receiver'
    assert shipment['customer_contact_id']==contact['id']
    manual=e.client.post('/api/v1/shipping/shipments',json={**body,'customer_contact_id':None,'consignee_name':'Manual receiver'})
    assert manual.status_code==201,manual.text
    assert manual.json()['customer_contact_id'] is None and manual.json()['consignee_name']=='Manual receiver'
    assert e.client.put(base+'/sites/'+site['id'],json=dict(name='Factory',address='Changed',version=1)).status_code==200
    response=e.client.patch('/api/v1/shipping/shipments/'+shipment['id'],json=dict(notes='Keep address'))
    assert response.status_code==200,response.text
    assert response.json()['delivery_address']=='Original address'  # the saved site's later change is not pulled in
    # SHIP-PR1: what is typed for this shipment is its own copy; the saved site keeps its own address.
    response=e.client.patch('/api/v1/shipping/shipments/'+shipment['id'],json=dict(delivery_address='Gate 3, for this load only'))
    assert response.json()['delivery_address']=='Gate 3, for this load only' and response.json()['delivery_site_id']==site['id']
    assert e.client.get(base+'/sites').json()[0]['address']=='Changed'
    assert e.client.patch('/api/v1/shipping/shipments/'+shipment['id'],json=dict(delivery_site_id=str(uuid4()))).status_code==422

def test_update_scope_does_not_inherit_broader_read_scope(env):
    e=env;base=setup(e)
    e.customer.sales_owner_user_id=uuid4();e.db.commit()
    e.ctx.tenant=replace(e.ctx.tenant,is_organization_root=False)
    # With no persisted organization-wide update grant, the scope resolver fails closed to own.
    assert e.client.post(base+'/contacts',json=dict(name='Not my customer')).status_code==404


def test_site_other_city_and_country_are_snapshotted_and_https_is_enforced(env):
    e=env;base=setup(e)
    response=e.client.post(base+'/sites',json=dict(name='Synthetic site',address='Road 1',country='ae',
        city='ae_other',city_other='New city',location_url='https://maps.example.test/site'))
    assert response.status_code==201,response.text
    site=response.json()
    body=dict(customer_id=str(e.customer.id),delivery_site_id=site['id'],shipment_date='2026-10-13',
        delivery_method='factory_delivery',lines=[dict(description='Product',quantity='1',unit='kg')])
    response=e.client.post('/api/v1/shipping/shipments',json=body)
    assert response.status_code==201,response.text
    assert response.json()['delivery_city']=='New city' and response.json()['delivery_country']=='ae'
    assert response.json()['location_url']=='https://maps.example.test/site'
    selected=e.client.get(base+'/sites').json()[0]
    assert selected['city_other']=='New city'
    for url in ('javascript:alert(1)','http://maps.example.test','data:text/html,unsafe'):
        bad=e.client.post(base+'/sites',json=dict(name='Unsafe',address='Road',location_url=url))
        assert bad.status_code==422 and bad.json()['detail']=='LOCATION_URL_INVALID'
        bad=e.client.patch('/api/v1/shipping/shipments/'+response.json()['id'],json=dict(location_url=url))
        assert bad.status_code==422 and bad.json()['detail'][0]['type']=='LOCATION_URL_INVALID'
    bad=e.client.post(base+'/sites',json=dict(name='Missing city',address='Road',country='ae',city='ae_other'))
    assert bad.status_code==422 and bad.json()['detail']=='CITY_OTHER_REQUIRED'
    # A pre-existing unsafe link must not bypass shipment validation via selection.
    from app.commercial.infrastructure.contact_models import CustomerSite
    stored=e.db.get(CustomerSite,UUID(site['id']))
    stored.location_url='javascript:alert(1)';e.db.commit()
    rejected=e.client.post('/api/v1/shipping/shipments',json=body)
    assert rejected.status_code==422 and rejected.json()['detail']['code']=='LOCATION_URL_INVALID'
    changed=e.client.put(base+'/sites/'+site['id'],json=dict(name='Site',address='Road',country='sa',city='riyadh',city_other='Discard',version=1))
    assert changed.status_code==200 and changed.json()['city_other'] is None


def test_default_contact_and_other_city_are_used_in_reports_and_shipping(env):
    from tests.commercial.test_customer_reports import preview
    from app.shipping.application.support import CustomerReads
    e=env;base=setup(e)
    e.customer.phone='5551111';e.customer.email='retired@example.test'
    e.customer.country='ae';e.customer.city='ae_other';e.customer.city_other='Synthetic new city'
    e.db.commit()
    contact=e.client.post(base+'/contacts',json=dict(name='Current',phone='0552222222',email='current@example.com',is_default=True))
    assert contact.status_code==201,contact.text
    read=CustomerReads(e.db,e.org.id).get(e.customer.id)
    assert read['phone']=='+966552222222' and read['email']=='current@example.com' and read['city']=='Synthetic new city'
    e.db.expire_all()
    response=preview(e,sections=['information','contacts'],lang='en')
    assert response.status_code==200,response.text
    assert '+966552222222' in response.text and 'current@example.com' in response.text and 'Synthetic new city' in response.text
    assert 'retired@example.test' not in response.text


def test_shipping_adds_a_contact_or_site_under_the_customer_without_making_it_default(env):
    # SHIP-PR1 "+ new": a shipping user saves a receiver or a site straight from the shipment form.
    e=env;base=setup(e)
    e.ctx.auth_user.permissions.discard('commercial:customers:update')
    quick=f'/api/v1/shipping/directory/customers/{e.customer.id}'
    made=e.client.post(quick+'/contacts',json=dict(name='Night receiver',phone='0551112222',secondary_phone='٠٥٥٣٣٣٤٤٤٤',
        notes='Receives 7 pm to 11 pm',is_default=True))
    assert made.status_code==201,made.text
    assert made.json()['secondary_phone']=='+966553334444' and made.json()['is_default'] is False and made.json()['notes']=='Receives 7 pm to 11 pm'
    site=e.client.post(quick+'/sites',json=dict(name='New warehouse',address='Road 9',notes='Gate 2, unloading after 4 pm'))
    assert site.status_code==201,site.text
    assert site.json()['notes']=='Gate 2, unloading after 4 pm'
    assert e.client.post(quick+'/contacts',json=dict(name='Bad',secondary_phone='x')).json()['detail']=='PHONE_INVALID'
    assert e.client.post(f'/api/v1/shipping/directory/customers/{uuid4()}/contacts',json=dict(name='Nobody')).status_code==404
    e.ctx.auth_user.permissions.difference_update({'shipping:shipments:create','shipping:shipments:update'})
    assert e.client.post(quick+'/contacts',json=dict(name='Refused')).status_code==403


def test_a_new_customer_brings_its_defaults_and_drops_the_previous_destination(env):
    e=env;base=setup(e)
    e.client.post(base+'/sites',json=dict(name='Main',address='Main road',is_default=True))
    root='/api/v1/shipping/shipments'
    body=dict(customer_id=str(e.customer.id),shipment_date='2026-12-03',delivery_method='factory_delivery',lines=[dict(description='Product',quantity='1',unit='kg')])
    first=e.client.post(root,json=body).json()
    assert first['delivery_address']=='Main road'
    other=Customer(organization_id=e.org.id,customer_code='NO-SITES',name='No sites',sales_owner_user_id=e.user.id,city='Jeddah')
    e.db.add(other);e.db.commit()
    moved=e.client.patch(root+'/'+first['id'],json=dict(customer_id=str(other.id)))
    assert moved.status_code==200,moved.text
    assert moved.json()['delivery_site_id'] is None and moved.json()['delivery_address'] is None and moved.json()['delivery_city'] is None
