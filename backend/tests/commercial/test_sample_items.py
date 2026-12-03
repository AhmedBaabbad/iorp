"""SAMPLES-002: a sample holds several items (5 mm, 12 mm…); each item has its own outcome and the sample's final
outcome is worked out from them, never chosen by hand."""
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select

from app.commercial.domain import sample_outcome as rules
from app.commercial.infrastructure.models import Customer
from app.foundation.infrastructure.models import TenantActivityLog
from app.masterdata.infrastructure.models import Product, ProductProperty

BASE = '/api/v1/commercial'


@pytest.mark.parametrize('cancelled,outcomes,expected', [
    (True, ['accepted'], 'cancelled'),
    (False, ['cancelled', 'revised'], 'cancelled'),
    (False, [], 'cancelled'),
    (False, ['accepted', 'pending'], 'pending'),
    (False, ['accepted', 'needs_modification'], 'pending'),
    (False, ['accepted', 'accepted', 'cancelled'], 'accepted'),
    (False, ['rejected', 'revised', 'rejected'], 'rejected'),
    (False, ['accepted', 'rejected'], 'partially_accepted'),
])
def test_final_outcome_rules(cancelled, outcomes, expected):
    assert rules.final_outcome(cancelled, outcomes) == expected


def test_item_outcome_rules():
    assert rules.item_outcome(sample_cancelled=True, item_cancelled=False, revised=False, latest_result='accepted') == 'cancelled'
    assert rules.item_outcome(sample_cancelled=False, item_cancelled=True, revised=True, latest_result=None) == 'cancelled'
    assert rules.item_outcome(sample_cancelled=False, item_cancelled=False, revised=True, latest_result='needs_modification') == 'revised'
    assert rules.item_outcome(sample_cancelled=False, item_cancelled=False, revised=False, latest_result=None) == 'pending'
    assert rules.item_outcome(sample_cancelled=False, item_cancelled=False, revised=False, latest_result='rejected') == 'rejected'


@pytest.fixture
def env(db, test_org, test_user, auth_headers, client):
    customer = Customer(organization_id=test_org.id, customer_code='ITEMS-C', name='Items customer', sales_owner_user_id=test_user.id)
    product = Product(organization_id=test_org.id, code='PRD-SHEET', key='sheet', name_ar='لوح', name_en='Sheet', created_by_user_id=test_user.id)
    product.properties = [ProductProperty(line_no=1, key='thickness', name_ar='السماكة', name_en='Thickness', kind='number', unit='mm', required=True)]
    db.add_all([customer, product])
    db.commit()
    return SimpleNamespace(db=db, client=client, headers=auth_headers, customer=customer)


def item(thickness, **extra):
    return dict(product_type='sheet', property_values={'thickness': thickness}, quantity=2, unit='kg', **extra)


def create(e, *items, **extra):
    response = e.client.post(f'{BASE}/customers/{e.customer.id}/samples', headers=e.headers,
                             json=dict(request_date='2026-12-01T10:00:00Z', is_sample_requested=True, items=list(items), **extra))
    assert response.status_code == 201, response.text
    return response.json()


def evaluate(e, sample, *results, date='2026-12-02T10:00:00Z'):
    return e.client.post(f"{BASE}/samples/{sample['id']}/evaluations/batch", headers=e.headers, json=dict(
        evaluation_date=date, items=[dict(sample_item_id=i, result_status=r, next_action='further_review') for i, r in results]))


def read(e, sample):
    return e.client.get(f"{BASE}/samples/{sample['id']}", headers=e.headers).json()


def outcomes(sample):
    return [(i['line_no'], i['outcome']) for i in sample['items']]


def keep(sample, **changes):
    """The sample's items as an edit sends them back, with the changes given by line number ({2: {...}})."""
    rows = []
    for i in sample['items']:
        row = dict(id=i['id'], product_type=i['product_type'], property_values=i['property_values'], quantity=i['quantity'],
                   unit=i['unit'], revises_item_id=i['revises_item_id'], cancelled=i['cancelled_at'] is not None)
        rows.append({**row, **changes.get(f"line{i['line_no']}", {})})
    return rows


def test_two_sizes_one_accepted_one_rejected_is_partially_accepted(env):
    e = env
    sample = create(e, item(5), item(12))
    assert outcomes(sample) == [(1, 'pending'), (2, 'pending')] and sample['final_outcome'] == 'pending'
    first, second = (i['id'] for i in sample['items'])

    response = evaluate(e, sample, (first, 'accepted'))
    assert response.status_code == 201, response.text
    assert response.json()[0]['sample_line_no'] == 1
    now = read(e, sample)
    assert outcomes(now) == [(1, 'accepted'), (2, 'pending')]
    assert now['final_outcome'] == 'pending' and now['status'] == 'delivered'  # 12 mm still awaits its result

    assert evaluate(e, sample, (second, 'rejected')).status_code == 201
    now = read(e, sample)
    assert outcomes(now) == [(1, 'accepted'), (2, 'rejected')]
    assert now['final_outcome'] == 'partially_accepted' and now['status'] == 'evaluated'
    assert now['items'][0]['evaluated_at'] is not None

    listed = e.client.get(f'{BASE}/samples', headers=e.headers, params={'outcome': 'partially_accepted'}).json()
    assert [s['id'] for s in listed['items']] == [sample['id']]
    assert e.client.get(f'{BASE}/samples', headers=e.headers, params={'outcome': 'accepted'}).json()['total'] == 0

    # A later evaluation of the same item wins; removing it brings the earlier result back.
    later = evaluate(e, sample, (second, 'accepted'), date='2026-12-05T10:00:00Z').json()[0]
    assert read(e, sample)['final_outcome'] == 'accepted'
    assert e.client.delete(f"{BASE}/sample-evaluations/{later['id']}", headers=e.headers).status_code == 204
    assert read(e, sample)['final_outcome'] == 'partially_accepted'


def test_modified_item_is_replaced_by_a_new_item_of_the_same_sample(env):
    e = env
    sample = create(e, item(5), item(12))
    first, second = (i['id'] for i in sample['items'])
    assert evaluate(e, sample, (first, 'accepted'), (second, 'needs_modification')).status_code == 201
    now = read(e, sample)
    assert now['final_outcome'] == 'pending' and now['status'] == 'evaluated'

    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers,
                              json=dict(items=keep(now) + [item(11, revises_item_id=second)]))
    assert response.status_code == 200, response.text
    now = response.json()
    assert outcomes(now) == [(1, 'accepted'), (2, 'revised'), (3, 'pending')]
    assert now['items'][2]['revises_item_id'] == second
    assert now['status'] == 'in_preparation'  # the new item has to be prepared and delivered
    assert now['final_outcome'] == 'pending'

    third = now['items'][2]['id']
    assert evaluate(e, sample, (second, 'accepted')).json()['detail']['code'] == 'SAMPLE_ITEM_CLOSED'
    assert evaluate(e, sample, (third, 'accepted')).status_code == 201
    now = read(e, sample)
    assert now['final_outcome'] == 'accepted' and now['status'] == 'evaluated'  # the old 12 mm no longer counts


def test_cancelling_an_item_or_the_sample(env):
    e = env
    sample = create(e, item(5), item(12))
    first = sample['items'][0]['id']
    assert evaluate(e, sample, (first, 'accepted')).status_code == 201

    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers, json=dict(items=keep(read(e, sample), line2={'cancelled': True})))
    assert response.status_code == 200, response.text
    assert outcomes(response.json()) == [(1, 'accepted'), (2, 'cancelled')]
    assert response.json()['final_outcome'] == 'accepted' and response.json()['status'] == 'delivered'

    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers, json=dict(status='cancelled'))
    assert response.json()['final_outcome'] == 'cancelled'
    assert {o for _n, o in outcomes(response.json())} == {'cancelled'}
    assert evaluate(e, sample, (first, 'rejected')).status_code == 400

    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers, json=dict(status='delivered'))
    assert outcomes(response.json()) == [(1, 'accepted'), (2, 'cancelled')]
    assert response.json()['final_outcome'] == 'accepted'


def test_evaluated_item_keeps_its_specification_and_cannot_be_removed(env):
    e = env
    sample = create(e, item(5), item(12), item(20))
    first = sample['items'][0]['id']
    assert evaluate(e, sample, (first, 'accepted')).status_code == 201
    now = read(e, sample)

    changed = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers,
                             json=dict(items=keep(now, line1={'property_values': {'thickness': 6}})))
    assert changed.status_code == 409 and changed.json()['detail']['code'] == 'SAMPLE_ITEM_EVALUATED'
    removed = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers, json=dict(items=keep(now)[1:]))
    assert removed.status_code == 409 and removed.json()['detail']['code'] == 'SAMPLE_ITEM_IN_USE'
    assert len(read(e, sample)['items']) == 3  # nothing of a refused edit stays

    # An item nothing refers to may still be removed, and an item's quantity may still be corrected.
    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers,
                              json=dict(items=keep(now, line1={'quantity': 3})[:2]))
    assert response.status_code == 200, response.text
    assert [(i['line_no'], float(i['quantity'])) for i in response.json()['items']] == [(1, 3.0), (2, 2.0)]


def test_single_evaluation_needs_the_item_when_several_are_open(env):
    e = env
    sample = create(e, item(5), item(12))
    body = dict(evaluation_date='2026-12-02T10:00:00Z', result_status='accepted', next_action='proceed_to_quote')
    response = e.client.post(f"{BASE}/samples/{sample['id']}/evaluations", headers=e.headers, json=body)
    assert response.status_code == 422 and response.json()['detail']['code'] == 'SAMPLE_ITEM_REQUIRED'
    response = e.client.post(f"{BASE}/samples/{sample['id']}/evaluations", headers=e.headers,
                             json=dict(body, sample_item_id=sample['items'][1]['id']))
    assert response.status_code == 201 and response.json()['sample_line_no'] == 2


@pytest.mark.parametrize('extra,code', [
    (dict(revises_item_id='00000000-0000-0000-0000-000000000001'), 'SAMPLE_ITEM_NOT_FOUND'),
    (dict(id='00000000-0000-0000-0000-000000000001'), 'SAMPLE_ITEM_NOT_FOUND'),
])
def test_new_sample_items_cannot_point_at_other_items(env, extra, code):
    e = env
    response = e.client.post(f'{BASE}/customers/{e.customer.id}/samples', headers=e.headers,
                             json=dict(request_date='2026-12-01T10:00:00Z', items=[item(5, **extra)]))
    assert response.status_code == 404 and response.json()['detail']['code'] == code


def test_only_an_earlier_item_can_be_revised(env):
    e = env
    sample = create(e, item(5), item(12))
    rows = keep(sample, line1={'revises_item_id': sample['items'][1]['id']})
    response = e.client.patch(f"{BASE}/samples/{sample['id']}", headers=e.headers, json=dict(items=rows))
    assert response.status_code == 422 and response.json()['detail']['code'] == 'SAMPLE_ITEM_REVISES_INVALID'


def test_history_shows_the_outcome_changes(env):
    e = env
    sample = create(e, item(5), item(12))
    first, second = (i['id'] for i in sample['items'])
    assert evaluate(e, sample, (first, 'accepted'), (second, 'rejected')).status_code == 201
    entry = e.db.scalars(select(TenantActivityLog).where(TenantActivityLog.entity_id == UUID(sample['id']),
                                                        TenantActivityLog.action == 'sample.outcome_updated')).one()
    changes = entry.details['changes']
    assert {'field': 'final_outcome', 'old': 'pending', 'new': 'partially_accepted'}.items() <= next(
        c for c in changes if c['field'] == 'final_outcome').items()
    assert {(c.get('line'), c['new']) for c in changes if c['field'] == 'outcome'} == {(1, 'accepted'), (2, 'rejected')}
