"""A customer's contacts and delivery sites: the single writer, for the customer page and for Shipping's "+ new"."""
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.commercial.api.schemas import CustomerContactInput, CustomerSiteInput
from app.commercial.infrastructure.contact_models import CustomerContact, CustomerSite
from app.core.contact_records import save, view
from app.core.location_fields import assert_city_country, normalize_city


def _phone(value):
    from app.core.phones import normalize_phone
    try:
        return normalize_phone(value)
    except ValueError as exc:
        raise HTTPException(422, 'PHONE_INVALID') from exc


def save_record(db, tenant, customer, kind, payload, record_id=None):
    """Validate and save one contact or site of `customer` (already found, locked and authorized by the caller)."""
    org = tenant.organization_id
    schema = CustomerContactInput if kind == 'contacts' else CustomerSiteInput
    try:
        data = schema.model_validate(payload)
    except ValidationError as exc:
        if any(error['type'] == 'LOCATION_URL_INVALID' for error in exc.errors()):
            raise HTTPException(422, 'LOCATION_URL_INVALID') from exc
        raise HTTPException(422, 'DIRECTORY_DATA_INVALID') from exc
    previous = None
    if kind == 'contacts':
        data.phone, data.secondary_phone = _phone(data.phone), _phone(data.secondary_phone)
    else:
        previous = db.scalar(select(CustomerSite).where(CustomerSite.organization_id == org,
            CustomerSite.customer_id == customer.id, CustomerSite.id == record_id)) if record_id else None
        values = data.model_dump()
        if 'country' not in payload:
            values['country'] = previous.country if previous else customer.country
        try:
            values = normalize_city(values, previous)
            assert_city_country(db, org, values, previous)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        data = CustomerSiteInput.model_validate(values)
        from app.core.interfaces.reference_lists import unknown_list_values
        for field in ('city', 'country'):
            value = getattr(data, field)
            if value and unknown_list_values(db, org, field, [value], [getattr(previous, field)] if previous else []):
                raise HTTPException(422, 'LIST_VALUE_UNKNOWN')
        if data.contact_id and not db.scalar(select(CustomerContact.id).where(CustomerContact.organization_id == org,
                CustomerContact.customer_id == customer.id, CustomerContact.id == data.contact_id,
                True if previous and data.contact_id == previous.contact_id else CustomerContact.active.is_(True))):
            raise HTTPException(422, 'CONTACT_NOT_IN_CUSTOMER')

    def history(before, row):
        # Contacts and sites are kept under their customer: its history shows who changed what.
        from app.commercial.application import record_history as H
        fields = H.CONTACT_FIELDS if kind == 'contacts' else H.SITE_FIELDS

        def values(v):
            v = dict(v)
            if kind == 'sites':
                cid = v.pop('contact_id', None)
                v['contact'] = db.scalar(select(CustomerContact.name).where(CustomerContact.organization_id == org,
                    CustomerContact.id == cid)) if cid else None
            return v
        after = values(view(row))
        action = 'customer.' + ('contact' if kind == 'contacts' else 'site') + ('_updated' if before else '_added')
        related = H.subject('contact' if kind == 'contacts' else 'site', row.id, row.name)
        if before:
            H.event(db, tenant, H.CUSTOMER, customer.id, customer.name, action, values(before), after, fields, related=related)
        else:
            H.event(db, tenant, H.CUSTOMER, customer.id, customer.name, action, extra=H.created(after, fields), related=related)
    model = CustomerContact if kind == 'contacts' else CustomerSite
    return save(db, tenant, model, 'customer_id', customer.id, data, record_id, on_saved=history)
