"""Request and response shapes for the final order result (PROD-OUTPUT-001)."""
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.types import ISODatetime
from app.production.domain.enums import ResultDisposition

QUANTITY = dict(max_digits=15, decimal_places=3)


class ResultEntryCreate(BaseModel):
    """organization_id is never accepted: it comes from the signed-in user."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    # Optional for single-item orders (auto-assigned), required for multi-item orders.
    production_order_item_id: UUID | None = None
    disposition: ResultDisposition
    quantity: Decimal = Field(gt=0, **QUANTITY)
    # Optional; when sent it must equal the order item's unit.
    unit: str | None = Field(default=None, max_length=32)
    secondary_quantity: Decimal | None = Field(default=None, gt=0, **QUANTITY)
    secondary_unit: str | None = Field(default=None, min_length=1, max_length=32)
    # Required for samples; forced by the server for every other disposition.
    counts_as_loss: bool | None = None
    reason_code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)


class ResultEntryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    production_order_item_id: UUID | None = None
    disposition: ResultDisposition | None = None
    quantity: Decimal | None = Field(default=None, gt=0, **QUANTITY)
    unit: str | None = Field(default=None, max_length=32)
    secondary_quantity: Decimal | None = Field(default=None, gt=0, **QUANTITY)
    secondary_unit: str | None = Field(default=None, min_length=1, max_length=32)
    counts_as_loss: bool | None = None
    reason_code: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def reject_null_required_values(self):
        for field in ("disposition", "quantity"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class ResultCorrectionCreate(BaseModel):
    """Signed delta against an original entry; disposition, item and unit are the original's."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    quantity: Decimal = Field(**QUANTITY)
    secondary_quantity: Decimal | None = Field(default=None, **QUANTITY)
    correction_reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def non_zero(self):
        if self.quantity == 0:
            raise ValueError("quantity cannot be zero")
        return self


class ResultEntryRead(BaseModel):
    id: UUID
    production_order_item_id: UUID | None
    line_no: int | None
    disposition: ResultDisposition
    quantity: Decimal
    unit: str
    secondary_quantity: Decimal | None
    secondary_unit: str | None
    counts_as_loss: bool
    reason_code: str | None
    notes: str | None
    entry_type: str
    corrects_entry_id: UUID | None
    correction_reason: str | None
    created_by_user_id: UUID
    created_by_name: str | None
    updated_by_user_id: UUID | None
    created_at: ISODatetime
    updated_at: ISODatetime


class ResultOriginalRead(ResultEntryRead):
    effective_quantity: Decimal
    corrections: list[ResultEntryRead]
    actions: list[str]


class WeightLossItemRef(BaseModel):
    id: UUID
    line_no: int


class WeightLossItem(WeightLossItemRef):
    planned_quantity: Decimal
    unit: str
    unit_weight_kg: Decimal | None
    planned_weight_kg: Decimal | None
    scrap_weight_kg: Decimal | None
    gross_unit_weight_kg: Decimal | None
    core_weight_kg: Decimal | None
    core_source: Literal["item", "default"] | None
    net_unit_weight_kg: Decimal | None


class CoreWeightItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    core_weight_kg: Decimal | None = Field(ge=0, max_digits=10, decimal_places=4)


class CoreWeightsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CoreWeightItemInput] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.item_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate item IDs")
        return self


class WeightLossRead(BaseModel):
    planned_weight_kg: Decimal | None
    scrap_weight_kg: Decimal | None
    waste_weight_kg: Decimal
    good_weight_kg: Decimal | None
    total_loss_kg: Decimal | None
    remaining_weight_kg: Decimal | None
    exceeds_planned_weight: bool
    excess_weight_kg: Decimal | None
    excess_pct: Decimal | None
    default_core_weight_kg: Decimal | None
    core_missing: bool
    waste_pct: Decimal | None
    total_loss_pct: Decimal | None
    missing_items: list[WeightLossItemRef]
    waste_unconverted_count: int
    items: list[WeightLossItem]


class OrderResultRead(BaseModel):
    order: dict[str, Any]
    available: bool
    editable: bool
    locked: bool
    allocation_level: str
    items: list[dict[str, Any]]
    totals: list[dict[str, Any]]
    entries: list[ResultOriginalRead]
    close_check: dict[str, Any]
    actions: list[str]
    weight_loss: WeightLossRead
    can_edit_core_weights: bool


class ResultOverviewRow(BaseModel):
    id: UUID
    number: str
    status: str
    product_type: str
    entry_count: int
    correction_count: int
    # Completed orders only: every item has an entry, so the order can be closed.
    ready_to_close: bool
    totals: list[dict[str, Any]]
    waste_pct: Decimal | None
    total_loss_pct: Decimal | None
    weight_loss_missing: bool
