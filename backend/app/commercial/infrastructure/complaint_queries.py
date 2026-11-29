"""Tenant-scoped read adapters. References never mutate another module's records."""
from app.core.interfaces.user_directory import directory
from sqlalchemy import select, or_
from app.core.db import Base
from app.core.authorization.scope_resolver import resolve_effective_scope
from app.core.interfaces.authorization_policy import AccessScope

LINKS = {
    'order': ('commercial_orders', 'order_number', 'commercial:orders:read', '/commercial-orders/'),
    'shipment': ('shipping_shipments', 'shipment_no', 'shipping:shipments:read', '/shipments/'),
    'return': ('shipping_returns', 'return_no', 'shipping:returns:read', '/shipment-returns/'),
    'ncr': ('non_conformance_reports', 'report_number', 'quality:ncr_reports:read', '/non-conformance-reports/'),
}


def table(name):
    return Base.metadata.tables[name]


def user_names(db, org, ids):
    return directory().names(db, org, ids)


def eligible_users(db, tenant, customer, search='', user_id=None):
    eligible = directory().holders(db, tenant.organization_id, 'commercial:complaints:read') & directory().holders(db, tenant.organization_id, 'commercial:complaints:update')
    rows = []
    for row in directory().search_users(db, tenant.organization_id, search, limit=100):
        uid, name, root = row['id'], row['name'], row['is_organization_root']
        if uid not in eligible or (user_id and uid != user_id):
            continue
        scope = resolve_effective_scope(db, uid, tenant.organization_id, 'commercial:complaints:read', root)
        if scope == AccessScope.ORGANIZATION or customer.sales_owner_user_id == uid:
            rows.append(dict(id=uid, name=name))
    return rows


def reference_query(org, customer_id, kind):
    """A record of this organization and this customer (each linkable table carries both columns)."""
    t = table(LINKS[kind][0])
    return select(t).where(t.c.organization_id == org, t.c.customer_id == customer_id)


def organization_zone(db, org):
    """The organization's time zone (core/numbering.py reads it once for every module)."""
    from app.core.numbering import organization_zone as zone
    return zone(db, org)


def organization_today(db, org):
    """Today at the organization's location: deadlines are local dates, not UTC."""
    from datetime import datetime
    return datetime.now(organization_zone(db, org)).date()
