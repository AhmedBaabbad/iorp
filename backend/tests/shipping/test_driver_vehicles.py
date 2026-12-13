"""SHIP-PR1b: a driver's vehicles, and a shipment line that names a product and its specification."""
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.shipping.infrastructure.directory_models import Driver, DriverVehicle, Vehicle
from app.shipping.infrastructure.models import ShipmentLine
from tests.shipping.test_shipments import ship  # noqa: F401  (fixture)

ROOT = '/api/v1/shipping/directory'
NOTES = '/api/v1/shipping/shipments'


def vehicle(env, plate, vehicle_type=None):
    row = Vehicle(organization_id=env.org.id, name=plate, plate=plate, vehicle_type=vehicle_type, created_by=env.user.id, updated_by=env.user.id)
    env.db.add(row)
    env.db.commit()
    return row


def driver(env, identity='ID-V1', **values):
    r = env.client.post(f'{ROOT}/drivers', json=dict(name='Saleh', affiliation='external', identity_no=identity, **values))
    assert r.status_code == 201, r.text
    return r.json()


def test_a_driver_has_several_vehicles_and_the_options_carry_plate_and_type(ship):
    a, b = vehicle(ship, 'ABC 1'), vehicle(ship, 'XYZ 2')
    row = driver(ship, vehicle_ids=[str(a.id), str(b.id)])
    assert row['default_vehicle_id'] == str(a.id)  # the first one, when no default is given
    assert {v['plate'] for v in row['vehicles']} == {'ABC 1', 'XYZ 2'}
    option = next(o for o in ship.client.get(f'{ROOT}/drivers/options').json() if o['id'] == row['id'])
    assert [v['plate'] for v in option['vehicles']] == ['ABC 1', 'XYZ 2']
    plates = ship.client.get(f'{ROOT}/vehicles/options').json()
    assert all('vehicle_type' in v for v in plates)
    # The list replaces the driver's vehicles; the default vehicle always stays one of them.
    body = dict(name='Saleh', affiliation='external', identity_no='ID-V1', default_vehicle_id=str(a.id), vehicle_ids=[str(b.id)], version=row['version'])
    saved = ship.client.put(f"{ROOT}/drivers/{row['id']}", json=body).json()
    assert set(saved['vehicle_ids']) == {str(a.id), str(b.id)}
    body.update(vehicle_ids=[], version=saved['version'])
    assert ship.client.put(f"{ROOT}/drivers/{row['id']}", json=body).json()['vehicle_ids'] == [str(a.id)]


def test_an_existing_default_vehicle_becomes_a_linked_vehicle(ship):
    a = vehicle(ship, 'OLD 1')
    row = driver(ship, default_vehicle_id=str(a.id))
    assert row['vehicle_ids'] == [str(a.id)]


def test_the_quick_driver_brings_its_vehicle_and_reuses_a_known_plate(ship):
    r = ship.client.post(f'{ROOT}/drivers/quick', json=dict(name='Ali', identity_no='Q-1', vehicle_plate=' new  77 '))
    assert r.status_code == 201, r.text
    created = ship.db.scalar(select(Vehicle).where(Vehicle.organization_id == ship.org.id, Vehicle.plate == 'NEW 77'))
    assert created is not None and r.json()['default_vehicle_id'] == str(created.id) and r.json()['vehicle_ids'] == [str(created.id)]
    again = ship.client.post(f'{ROOT}/drivers/quick', json=dict(name='Omar', identity_no='Q-2', vehicle_plate='NEW 77')).json()
    assert again['default_vehicle_id'] == str(created.id)
    assert len(ship.db.scalars(select(Vehicle).where(Vehicle.plate == 'NEW 77')).all()) == 1


def test_the_directory_form_adds_a_typed_plate_next_to_the_chosen_vehicles(ship):
    """One driver form everywhere: the directory also takes a new plate, linked beside the vehicles picked from the list."""
    a = vehicle(ship, 'SAVED 1')
    row = driver(ship, vehicle_ids=[str(a.id)], vehicle_plate='typed 9')
    typed = ship.db.scalar(select(Vehicle).where(Vehicle.organization_id == ship.org.id, Vehicle.plate == 'TYPED 9'))
    assert typed is not None
    assert set(row['vehicle_ids']) == {str(a.id), str(typed.id)} and row['default_vehicle_id'] == str(a.id)
    only = driver(ship, identity='ID-V2', vehicle_plate='SOLO 3')
    assert only['default_vehicle_id'] == only['vehicle_ids'][0]


def test_a_vehicle_chosen_on_a_shipment_can_be_linked_to_its_driver(ship):
    a, b = vehicle(ship, 'ONE 1'), vehicle(ship, 'TWO 2')
    row = driver(ship, vehicle_ids=[str(a.id)])
    r = ship.client.post(f"{ROOT}/drivers/{row['id']}/vehicles/{b.id}")
    assert r.status_code == 200, r.text
    assert set(r.json()['vehicle_ids']) == {str(a.id), str(b.id)} and r.json()['default_vehicle_id'] == str(a.id)
    assert ship.client.post(f"{ROOT}/drivers/{row['id']}/vehicles/{b.id}").status_code == 200  # linking twice is harmless
    assert ship.client.post(f"{ROOT}/drivers/{uuid4()}/vehicles/{b.id}").status_code == 404
    assert ship.client.post(f"{ROOT}/drivers/{row['id']}/vehicles/{uuid4()}").status_code == 422


def test_another_organizations_driver_or_vehicle_is_not_linked(ship):
    from app.foundation.infrastructure.models import Organization
    other = Organization(name='Other org', code='other-org-dv', timezone='UTC')
    ship.db.add(other)
    ship.db.commit()
    foreign = Vehicle(organization_id=other.id, name='F', plate='FOREIGN', created_by=ship.user.id, updated_by=ship.user.id)
    foreign_driver = Driver(organization_id=other.id, name='F', affiliation='external', identity_no='F-1',
                            created_by=ship.user.id, updated_by=ship.user.id)
    ship.db.add_all([foreign, foreign_driver])
    ship.db.commit()
    row = driver(ship)
    assert ship.client.post(f"{ROOT}/drivers/{row['id']}/vehicles/{foreign.id}").status_code == 422
    mine = vehicle(ship, 'MINE 1')
    assert ship.client.post(f"{ROOT}/drivers/{foreign_driver.id}/vehicles/{mine.id}").status_code == 404
    assert ship.db.scalars(select(DriverVehicle).where(DriverVehicle.driver_id == foreign_driver.id)).all() == []


@pytest.fixture
def film(ship):
    from app.masterdata.infrastructure.models import Product, ProductProperty
    row = Product(organization_id=ship.org.id, code='PRD-SH', key='pp_strap', name_ar='شريط ربط', name_en='PP strap',
                  created_by_user_id=ship.user.id)
    row.properties = [ProductProperty(line_no=1, key='width', name_ar='العرض', name_en='Width', kind='number', unit='mm'),
                      ProductProperty(line_no=2, key='thickness', name_ar='السماكة', name_en='Thickness', kind='number', unit='mm',
                                      allows_range=True),
                      ProductProperty(line_no=3, key='color', name_ar='اللون', name_en='Colour', kind='text')]
    ship.db.add(row)
    ship.db.commit()
    return row


def product_line(**over):
    return {**dict(product_type='pp_strap', spec_json={'width': 5, 'thickness': {'min': 0.3, 'max': 0.4}, 'color': 'Black'},
                   quantity='10', unit='roll', unit_net_weight='10'), **over}


def test_a_line_names_a_product_and_its_specification_fills_width_and_thickness(ship, film):
    s = ship.create(lines=[product_line()])
    line = s['lines'][0]
    assert line['product_type'] == 'pp_strap' and line['description'] == 'شريط ربط / PP strap'
    assert float(line['width_mm']) == 5 and float(line['thickness_mm']) == 0.3 and float(line['thickness_max_mm']) == 0.4
    assert line['spec_json']['color'] == 'Black'
    stored = ship.db.scalar(select(ShipmentLine).where(ShipmentLine.id == UUID(line['id'])))
    assert stored.product_type == 'pp_strap'
    preview = lambda lang: ship.client.post("/api/v1/reports/shipping.delivery_note/preview", json=dict(shipment_id=s["id"], lang=lang))  # noqa: E731
    english, arabic = preview("en").text, preview("ar").text
    assert 'PP strap' in english and 'Colour: Black' in english and 'Width' not in english.split('Colour')[1][:40]
    assert 'شريط ربط' in arabic and 'اللون: Black' in arabic


def test_an_unknown_product_or_an_empty_line_is_refused_and_a_legacy_line_keeps_its_text(ship, film):
    r = ship.client.post(NOTES, json=ship.body(lines=[product_line(product_type='not_a_product')]))
    assert r.status_code == 400 and r.json()['detail']['code'] == 'PRODUCT_UNKNOWN'
    r = ship.client.post(NOTES, json=ship.body(lines=[product_line(product_type=None, spec_json=None)]))
    assert r.status_code == 400 and r.json()['detail']['code'] == 'LINE_PRODUCT_REQUIRED'
    legacy = ship.create()  # the fixture's typed description
    assert legacy['lines'][0]['description'] == 'PP Strap' and legacy['lines'][0]['product_type'] is None
