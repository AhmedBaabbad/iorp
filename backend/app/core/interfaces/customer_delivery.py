"""Commercial owns customer contacts and sites, shared with Shipping through plain data."""
from typing import Protocol

class CustomerDelivery(Protocol):
    def customer_name(self, db, org, customer_id) -> str | None: ...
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
