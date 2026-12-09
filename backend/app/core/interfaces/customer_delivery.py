"""Commercial owns customer contacts and sites, shared with Shipping through plain data."""
from typing import Protocol
from uuid import UUID

from app.core.request_language import current_lang

class CustomerDelivery(Protocol):
    def customer_name(self, db, org, customer_id) -> str | None: ...
    def localized_names(self, db, org, customer_ids: set[UUID], lang: str) -> dict[UUID, str]: ...
    def matching_customer_ids(self, db, org, text: str) -> list[UUID]: ...
    def options(self,db,org,customer_id,kind,search='')->list[dict]: ...
    def default(self,db,org,customer_id,kind)->dict|None: ...
    def resolve(self,db,org,customer_id,kind,record_id)->dict: ...
    def add(self,db,tenant,customer_id,kind,payload)->dict: ...  # a new contact or site, saved by its owner

_provider:CustomerDelivery|None=None

def register_customer_delivery(provider:CustomerDelivery):
    global _provider
    _provider=provider

def directory()->CustomerDelivery:
    if _provider is None:raise RuntimeError('Customer delivery provider unavailable')
    return _provider


def localized_customer_names(db, org, customer_ids, lang: str | None = None) -> dict[UUID, str]:
    ids = {customer_id for customer_id in customer_ids if customer_id is not None}
    return _provider.localized_names(db, org, ids, lang or current_lang()) if _provider and ids else {}


def matching_customer_ids(db, org, text: str) -> list[UUID]:
    return _provider.matching_customer_ids(db, org, text) if _provider and text.strip() else []
