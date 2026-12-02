"""An item of an open production order confirmed complete: final, out of the open items, recorded in the order's history."""
from tests.test_production_allocation_lifecycle import env, item_id, ROOT  # noqa: F401  (fixtures)


def test_completed_item_is_final_and_recorded(env):
    d = env.demand('50', '50')
    po = env.order((item_id(d, 0), '50'), (item_id(d, 1), '50'))
    a = next(x for x in po['allocations'] if x['production_demand_item_id'] == item_id(d))
    assert a['completed_at'] is None

    r = env.client.post(f"{ROOT}/allocations/{a['id']}/complete")
    assert r.status_code == 200, r.text
    done = next(x for x in r.json()['allocations'] if x['id'] == a['id'])
    # Completing keeps the quantity reserved for the customer (still an active allocation).
    assert done['completed_at'] and done['status'] == 'active' and r.json()['active_allocated_quantity'] == po['active_allocated_quantity']

    # Final: not completed again, not returned to planning, quantity not changed.
    for response in (env.client.post(f"{ROOT}/allocations/{a['id']}/complete"), env.release(a['id'], 'Wrong'),
                     env.client.patch(f"{ROOT}/allocations/{a['id']}", json={'allocated_quantity': '40'})):
        assert response.status_code == 409 and response.json()['detail']['code'] == 'ALLOCATION_COMPLETED', response.text

    entries = env.client.get(f"/api/v1/record-history/production_order/{po['id']}").json()['items']
    event = next(e for e in entries if e['action'] == 'production_allocation.completed')
    assert event['actor_name'] == env.user.full_name and event['details']['changes'] == []
    assert event['details']['related']['demand_number'] == d['demand_number']


def test_missing_item_cannot_be_completed(env):
    from uuid import uuid4
    r = env.client.post(f"{ROOT}/allocations/{uuid4()}/complete")
    assert r.status_code == 404 and r.json()['detail']['code'] == 'ALLOCATION_NOT_FOUND'
