"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.masterdata.infrastructure.models import ListItem, Product, ProductProperty


def register_rest():
    register_record_history('masterdata_product', 'masterdata:products:read', lambda db, tenant, identity, model=Product: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(Product, 'masterdata_product')
    register_record_history('masterdata_list_item', 'masterdata:lists:read', lambda db, tenant, identity, model=ListItem: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(ListItem, 'masterdata_list_item')
    register_model(ProductProperty, 'masterdata_product', parent=lambda row, db: parent_record(db, row, Product, 'product_id'))
    from app.masterdata.application.services import ProductService
    instrument(ProductService, {'create': 'created', 'update': 'updated'})
    from app.masterdata.application.list_service import ListService
    instrument(ListService, {'create': 'created', 'update': 'updated', 'delete': 'deleted', 'add_standard': 'updated'})
    from app.masterdata.application.services import SettingsService
    instrument(SettingsService, {'update': 'updated'})
    from types import SimpleNamespace
    from app.masterdata.infrastructure.models import MasterDataSettings
    register_model(MasterDataSettings, 'masterdata_settings', parent=lambda row, db: SimpleNamespace(id=row.organization_id, organization_id=row.organization_id, name=None))
    register_record_history('masterdata_settings', 'masterdata:settings:read', lambda db, tenant, identity: identity == tenant.organization_id)
