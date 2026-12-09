"""Reference lists as other modules see them (MD-002): sectors, opportunity sources, countries and cities.

Master data owns them; customers (commercial), suppliers (procurement) and shipments (shipping) store an item's key in
their own columns. They ask here, never by importing master data nor reading its tables; master data registers the
provider at the composition root. Read-only.

Choosing from a list: once the organization has an item in a list, a value written to a field of that list must be the
key of one of its active items. A value a record already stores (a legacy text, an item since deactivated) may stay on it.
Legacy texts are mapped from master data: each module registers a holder that rewrites its own records (`holder_for`).
"""
from dataclasses import dataclass
from typing import Iterable, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.interfaces.product_types import count_values, replace_value


@dataclass(frozen=True)
class ListItemInfo:
    key: str
    name_ar: str
    name_en: str
    active: bool
    parent_key: str | None = None

    def name(self, lang: str) -> str:
        preferred, fallback = (self.name_ar, self.name_en) if lang == "ar" else (self.name_en, self.name_ar)
        return (preferred or "").strip() or (fallback or "").strip()


class ReferenceLists(Protocol):
    def text_item(self, db: Session, organization_id: UUID, list_name: str, text: str) -> ListItemInfo | None: ...
    def active_text(self, db: Session, organization_id: UUID, list_name: str, text: str) -> bool: ...
    def defined(self, db: Session, organization_id: UUID, list_name: str) -> bool: ...
    def items(self, db: Session, organization_id: UUID, list_name: str, keys: Iterable[str]) -> dict[str, ListItemInfo]: ...


_provider: ReferenceLists | None = None


def register_reference_lists(provider: ReferenceLists) -> None:
    global _provider
    _provider = provider


def list_items(db: Session, organization_id: UUID, list_name: str, keys: Iterable[str]) -> dict[str, ListItemInfo]:
    keys = {k for k in keys if k}
    return _provider.items(db, organization_id, list_name, keys) if _provider and keys else {}


def names(db: Session, organization_id: UUID, list_name: str, values: Iterable[str], lang: str) -> dict[str, str]:
    """{stored value: what to print}: an item's name in `lang`, a legacy text as written."""
    values = {v for v in values if v}
    found = list_items(db, organization_id, list_name, values)
    return {v: (found[v].name(lang) or v) if v in found else v for v in values}


def unknown_list_values(db: Session, organization_id: UUID, list_name: str, values: Iterable[str], keep: Iterable[str] = ()) -> list[str]:
    """The values that may not be written: not an active item of the list, and not already stored on the record (keep)."""
    if _provider is None or not _provider.defined(db, organization_id, list_name):
        return []
    kept = set(keep)
    wanted = {v for v in values if v and v not in kept}
    found = list_items(db, organization_id, list_name, wanted)
    return sorted(v for v in wanted if not (v in found and found[v].active))


def assert_reference_text(db, organization_id, list_name, value, previous=None):
    """Validate canonical operational text, allowing unchanged legacy values.

    Existing/unconfigured text remains valid. Once configured, new text must match an active value.
    A consumer may explicitly register a bilingual rename notification through ReferenceHolder.
    """
    if not value or value==previous or _provider is None or not _provider.defined(db,organization_id,list_name):return
    if not _provider.active_text(db,organization_id,list_name,value):
        from fastapi import HTTPException
        raise HTTPException(422,'REFERENCE_VALUE_UNAVAILABLE')


def reference_text_item(db, organization_id, list_name, text) -> ListItemInfo | None:
    """Resolve a canonical English snapshot to both official names, including inactive items."""
    return _provider.text_item(db, organization_id, list_name, text) if _provider and text else None


def reference_list_defined(db, organization_id, list_name) -> bool:
    return bool(_provider and _provider.defined(db, organization_id, list_name))


@dataclass(frozen=True)
class ReferenceHolder:
    """Where a module stores a list's values: usage(db, org) -> {text: records}; rename(db, org, old, key) -> records."""
    module: str
    list_name: str
    usage: object
    rename: object
    text_renamed: object = None


def reference_text_renamed(db, organization_id, list_name, old_ar, old_en, new_ar, new_en):
    """The owner notifies consumers inside its transaction; each consumer writes its own tables."""
    for holder in reference_holders(list_name):
        if holder.text_renamed is not None:
            holder.text_renamed(db, organization_id, old_ar, old_en, new_ar, new_en)


_holders: list[ReferenceHolder] = []


def register_reference_holder(holder: ReferenceHolder) -> None:
    if all((h.module, h.list_name) != (holder.module, holder.list_name) for h in _holders):
        _holders.append(holder)


def reference_holders(list_name: str) -> tuple[ReferenceHolder, ...]:
    return tuple(h for h in _holders if h.list_name == list_name)


def holder_for(module: str, list_name: str, columns) -> ReferenceHolder:
    """A holder over (model, column, scope(organization_id)) triples, each in the registering module's own tables."""
    def usage(db, organization_id):
        totals: dict[str, int] = {}
        for _model, column, scope in columns:
            for value, count in count_values(db, column, scope(organization_id)).items():
                totals[value] = totals.get(value, 0) + count
        return totals

    def rename(db, organization_id, old, new):
        return sum(replace_value(db, model, column, scope(organization_id), old, new) for model, column, scope in columns)
    return ReferenceHolder(module, list_name, usage, rename)


# MD-003: a new organization starts with every list's usual values (editable afterwards). Master data registers the
# seeder at the composition root; foundation calls it when it provisions an organization, never importing master data.
_seeder = None


def register_list_seeder(seeder) -> None:
    global _seeder
    _seeder = seeder


def seed_organization_lists(db: Session, organization_id: UUID) -> None:
    """Adds the usual values of every reference list to a new organization (in the caller's transaction)."""
    if _seeder is not None:
        _seeder(db, organization_id)
