"""Names of the records a log entry is about, in the viewer's language (bilingual rule): customers and products resolve
live by id; the name stored with the entry stays the fallback (a deleted record, an empty language, any other type)."""
from uuid import UUID

CUSTOMER_TYPES = ("customer",)
PRODUCT_TYPES = ("product", "masterdata_product")


def entity_uuid(entry, types) -> UUID | None:
    if entry.entity_type in types and entry.entity_id:
        try:
            return UUID(str(entry.entity_id))
        except ValueError:
            return None
    return None


def live_entity_names(db, organization_id, entries, lang=None) -> dict[UUID, str]:
    from app.core.interfaces.customer_delivery import localized_customer_names
    from app.core.interfaces.product_catalog import product_names_by_id
    from app.core.request_language import current_lang
    language = lang or current_lang()
    names = dict(localized_customer_names(db, organization_id, {entity_uuid(e, CUSTOMER_TYPES) for e in entries}, language))
    names.update(product_names_by_id(db, organization_id, {entity_uuid(e, PRODUCT_TYPES) for e in entries}, language))
    return names


def entity_name(entry, names: dict) -> str | None:
    return names.get(entity_uuid(entry, CUSTOMER_TYPES + PRODUCT_TYPES)) or entry.entity_name
