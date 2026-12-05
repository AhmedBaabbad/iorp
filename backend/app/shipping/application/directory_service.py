from sqlalchemy import select, or_, text
from fastapi import HTTPException
from email_validator import validate_email, EmailNotValidError
from app.core.interfaces.reference_lists import unknown_list_values
from app.core.interfaces.workforce_directory import directory as workforce
from app.shipping.infrastructure.directory_models import Driver, DriverVehicle, Vehicle, Carrier

MODELS = {'drivers': Driver, 'vehicles': Vehicle, 'carriers': Carrier}
PERSONAL = ('name', 'phone', 'email', 'identity_no')


def driver_vehicles(db, org, driver_ids, active_only=False):
    """{driver id: [its vehicles]} (SHIP-PR1b), the default vehicle first, then by plate."""
    ids = {i for i in driver_ids if i}
    result = {i: [] for i in ids}
    if not ids:
        return result
    query = (select(DriverVehicle.driver_id, Vehicle).join(Vehicle, Vehicle.id == DriverVehicle.vehicle_id)
             .where(DriverVehicle.organization_id == org, Vehicle.organization_id == org, DriverVehicle.driver_id.in_(ids))
             .order_by(Vehicle.plate, Vehicle.id))
    if active_only:
        query = query.where(Vehicle.active.is_(True))
    for driver_id, vehicle in db.execute(query):
        result[driver_id].append(dict(id=vehicle.id, name=vehicle.name, plate=vehicle.plate, vehicle_type=vehicle.vehicle_type,
                                      active=vehicle.active))
    return result


def link_vehicles(db, org, driver, vehicle_ids, replace=True):
    """The driver's vehicles become `vehicle_ids` (or gain them); each must be an active vehicle of the organization."""
    wanted = list(dict.fromkeys(v for v in vehicle_ids if v))
    current = set(db.scalars(select(DriverVehicle.vehicle_id).where(DriverVehicle.organization_id == org, DriverVehicle.driver_id == driver.id)))
    new = [v for v in wanted if v not in current]
    if new:
        found = set(db.scalars(select(Vehicle.id).where(Vehicle.organization_id == org, Vehicle.id.in_(new), Vehicle.active.is_(True))))
        if len(found) != len(new):
            raise HTTPException(422, 'TRANSPORT_RECORD_UNAVAILABLE')
    if replace:
        for old in current - set(wanted):
            db.execute(DriverVehicle.__table__.delete().where(DriverVehicle.driver_id == driver.id, DriverVehicle.vehicle_id == old))
    for vehicle_id in new:
        db.add(DriverVehicle(organization_id=org, driver_id=driver.id, vehicle_id=vehicle_id))


def view(db, org, row, members=None, vehicles=None):
    result = {c.name: getattr(row, c.name) for c in row.__table__.columns}
    if isinstance(row, Driver):
        linked = vehicles.get(row.id, []) if vehicles is not None else driver_vehicles(db, org, [row.id]).get(row.id, [])
        result['vehicle_ids'] = [v['id'] for v in linked]
        result['vehicles'] = linked
    if isinstance(row, Driver) and row.affiliation == 'internal':
        member = members.get(row.workforce_member_id) if members is not None else workforce().member(db, org, row.workforce_member_id)
        result.update({key: member.get(key) if member else ('—' if key == 'name' else None) for key in PERSONAL})
    return result


def lock_identity(db, org, identity):
    # Serialize application-level identities shared by external drivers and workforce-owned internal drivers.
    if identity and db.get_bind().dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:identity, 0))'),
                   {'identity': str(org) + ':' + identity})


def duplicate_identity(db, org, identity, record_id=None):
    if not identity:
        return None
    query = select(Driver).where(Driver.organization_id == org,
        or_(Driver.identity_no == identity, Driver.affiliation == 'internal'))
    if record_id:
        query = query.where(Driver.id != record_id)
    for row in db.scalars(query):
        if view(db, org, row)['identity_no'] == identity:
            return row.id
    return None


def identity_conflict(existing):
    raise HTTPException(409, {'code': 'DRIVER_IDENTITY_EXISTS', 'existing_driver_id': str(existing)})


class TransportProvider:
    def validate_worker_identity(self, db, org, worker_id, identity):
        row = db.scalar(select(Driver).where(Driver.organization_id == org, Driver.workforce_member_id == worker_id))
        if row and identity:
            lock_identity(db, org, identity)
            existing = duplicate_identity(db, org, identity, row.id)
            if existing:
                identity_conflict(existing)

    def uses_worker(self, db, org, worker_id):
        return db.scalar(select(Driver.id).where(Driver.organization_id == org,
            Driver.workforce_member_id == worker_id).limit(1)) is not None

    def resolve(self, db, org, kind, record_id):
        model = MODELS[kind + 's']
        row = db.scalar(select(model).where(model.organization_id == org, model.id == record_id, model.active.is_(True)))
        if row is None:
            raise HTTPException(422, 'TRANSPORT_RECORD_UNAVAILABLE')
        if kind == 'driver' and row.affiliation == 'internal':
            if not workforce().member(db, org, row.workforce_member_id, active_only=True):
                raise HTTPException(422, 'TRANSPORT_RECORD_UNAVAILABLE')
        return view(db, org, row)


def validate(db, org, kind, values, previous=None):
    if kind == 'carriers' or (kind == 'drivers' and values.get('affiliation') == 'external'):
        from app.core.phones import normalize_phone
        try:values['phone'] = normalize_phone(values.get('phone'))
        except ValueError as exc:raise HTTPException(422, 'PHONE_INVALID') from exc
    if values.get('carrier_id'):
        query = select(Carrier.id).where(Carrier.organization_id == org, Carrier.id == values['carrier_id'])
        if values.get('active', True):
            query = query.where(Carrier.active.is_(True))
        if not db.scalar(query):
            raise HTTPException(422, 'TRANSPORT_RECORD_UNAVAILABLE')
    if kind == 'drivers':
        worker = values.get('workforce_member_id')
        if values['affiliation'] == 'internal':
            member = workforce().member(db, org, worker, active_only=values.get('active', True), lock=True) if worker else None
            if not member:
                raise HTTPException(422, 'ACTIVE_WORKER_REQUIRED')
            values.update({key: member[key] for key in PERSONAL})
        else:
            if worker:
                raise HTTPException(422, 'EXTERNAL_DRIVER_CANNOT_REFERENCE_EMPLOYEE')
            values['identity_no'] = (values.get('identity_no') or '').strip() or None
            if not values['identity_no'] and (previous is None or previous.affiliation != 'external' or previous.identity_no):
                raise HTTPException(422, 'DRIVER_IDENTITY_REQUIRED')
            if not (values.get('name') or '').strip():
                raise HTTPException(422, 'DIRECTORY_DATA_INVALID')
        if values.get('email'):
            try:
                values['email'] = validate_email(values['email'], check_deliverability=False).normalized
            except EmailNotValidError as exc:
                raise HTTPException(422, 'DRIVER_EMAIL_INVALID') from exc
        if values.get('default_vehicle_id'):
            if not db.scalar(select(Vehicle.id).where(Vehicle.organization_id == org,
                    Vehicle.id == values['default_vehicle_id'], Vehicle.active.is_(True))):
                raise HTTPException(422, 'TRANSPORT_RECORD_UNAVAILABLE')
        lock_identity(db, org, values.get('identity_no'))
        existing = duplicate_identity(db, org, values.get('identity_no'), previous.id if previous else None)
        if existing:
            identity_conflict(existing)
    if kind in ('vehicles', 'drivers'):
        if kind == 'vehicles':
            values['plate'] = ' '.join(values['plate'].upper().split())
        kept = [previous.vehicle_type] if previous is not None and previous.vehicle_type else []
        if values.get('vehicle_type') and unknown_list_values(db, org, 'vehicle_type', [values['vehicle_type']], kept):
            raise HTTPException(422, 'REFERENCE_VALUE_UNAVAILABLE')
    return values
