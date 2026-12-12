from typing import Annotated
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import AliasChoices, AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator, model_validator, StringConstraints
from pydantic_core import PydanticCustomError
from app.core.contact_records import ContactInput, SiteInput

from app.core.types import ISOAwareDatetime, ISODatetime

from app.commercial.domain.enums import (
    CommercialOrderStatus,
    CustomerStatus,
    FollowUpPriority,
    FollowUpStatus,
    InteractionType,
    PriorityLevel,
    QuoteStatus,
    RelationshipStage,
    SampleEvaluationNextAction,
    SampleEvaluationResultStatus,
    SampleFinalOutcome,
    SampleItemOutcome,
    SampleStatus,
)

# MD-003: a key of one of the organization's reference lists (validated against the list by the service).
ListKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,59}$")]



class CustomerContactInput(ContactInput):
    phone: str | None = Field(None, max_length=30)
    secondary_phone: str | None = Field(None, max_length=30)
    notes: str | None = Field(None, max_length=2000)


class CustomerSiteInput(SiteInput):
    notes: str | None = Field(None, max_length=2000)


class PrimaryContactInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    email: EmailStr | None = None
    role: str | None = Field(default=None, max_length=120)

    @field_validator('phone')
    @classmethod
    def normalize_contact_phone(cls, value):
        from app.core.phones import normalize_phone
        try:
            return normalize_phone(value)
        except ValueError as exc:
            raise PydanticCustomError('PHONE_INVALID', 'PHONE_INVALID') from exc

    @model_validator(mode="before")
    @classmethod
    def require_name(cls, data):
        if isinstance(data, dict) and not str(data.get("name") or "").strip():
            raise PydanticCustomError("CONTACT_NAME_REQUIRED", "CONTACT_NAME_REQUIRED")
        return data


class CustomerNamesInput(BaseModel):
    # `name` accepts legacy callers; explicit bilingual fields always take precedence.
    name: str | None = Field(default=None, min_length=1, max_length=255)
    name_ar: str | None = Field(default=None, max_length=255)
    name_en: str | None = Field(default=None, max_length=255)

    @field_validator("name", "name_ar", "name_en", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class CustomerCreate(CustomerNamesInput):
    @model_validator(mode="after")
    def require_customer_name(self):
        if not (self.name_ar or self.name_en or (self.name and not {'name_ar', 'name_en'} & self.model_fields_set)):
            raise PydanticCustomError("CUSTOMER_NAME_REQUIRED", "CUSTOMER_NAME_REQUIRED")
        return self

    sector: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    city_other: str | None = Field(default=None, max_length=120)
    primary_contact: PrimaryContactInput | None = None
    status: CustomerStatus = CustomerStatus.ACTIVE
    relationship_stage: RelationshipStage = RelationshipStage.LEAD
    opportunity_source: str | None = Field(default=None, max_length=120)
    priority_level: PriorityLevel = PriorityLevel.MEDIUM
    sales_owner_user_id: UUID | None = None
    key_influencer_name: str | None = Field(default=None, max_length=255)
    notes: str | None = None

    @field_validator("primary_contact", mode="before")
    @classmethod
    def empty_contact_is_optional(cls, data):
        if isinstance(data, dict) and not any(str(value or "").strip() for value in data.values()):
            return None
        return data


class CustomerUpdate(CustomerNamesInput):
    sector: str | None = Field(default=None, max_length=120)
    city: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    city_other: str | None = Field(default=None, max_length=120)
    status: CustomerStatus | None = None
    relationship_stage: RelationshipStage | None = None
    opportunity_source: str | None = Field(default=None, max_length=120)
    priority_level: PriorityLevel | None = None
    sales_owner_user_id: UUID | None = None
    key_influencer_name: str | None = Field(default=None, max_length=255)
    notes: str | None = None


class RoleSummary(BaseModel):
    id: UUID
    code: str
    name: str


class WorkforceSummary(BaseModel):
    id: UUID
    employee_code: str
    worker_type: str
    display_name: str | None


class SalesOwnerSummary(BaseModel):
    id: UUID
    full_name: str
    email: str
    roles: list[RoleSummary] = Field(default_factory=list)
    workforce: WorkforceSummary | None = None


class CreatedBySummary(BaseModel):
    id: UUID
    full_name: str


class EligibleSalesOwnerResponse(BaseModel):
    id: UUID
    full_name: str
    email: str
    status: str
    roles: list[RoleSummary] = Field(default_factory=list)
    workforce: WorkforceSummary | None = None


class CustomerOwnerBulkReassignRequest(BaseModel):
    from_user_id: UUID
    to_user_id: UUID


class CustomerOwnerBulkReassignResponse(BaseModel):
    from_user_id: UUID
    to_user_id: UUID
    reassigned_count: int


class CustomerRead(BaseModel):
    id: UUID
    organization_id: UUID
    customer_code: str
    name: str
    name_ar: str | None = None
    name_en: str | None = None
    sector: str | None
    city: str | None
    country: str | None
    city_other: str | None = None
    phone: str | None = Field(validation_alias=AliasChoices("effective_phone", "phone"))
    email: str | None = Field(validation_alias=AliasChoices("effective_email", "email"))
    status: CustomerStatus
    relationship_stage: RelationshipStage
    opportunity_source: str | None
    priority_level: PriorityLevel
    sales_owner_user_id: UUID | None
    sales_owner: SalesOwnerSummary | None = None
    created_by: CreatedBySummary | None = None
    key_influencer_name: str | None
    notes: str | None
    created_at: ISODatetime
    updated_at: ISODatetime

    model_config = ConfigDict(from_attributes=True)


class CustomerPage(BaseModel):
    """One page of the customer list (core/pagination.py)."""
    items: list[CustomerRead]
    total: int
    page: int
    page_size: int
    pages: int


class CustomerLookupItem(BaseModel):
    """A customer as a picker shows it."""
    id: UUID
    customer_code: str
    name: str
    name_ar: str | None = None
    name_en: str | None = None
    status: CustomerStatus

    model_config = ConfigDict(from_attributes=True)


class CustomerDeletionImpact(BaseModel):
    production_demands: int = 0
    interactions: int
    follow_ups: int
    samples: int
    quotes: int
    orders: int
    is_blocked: bool


class SampleDeletionImpact(BaseModel):
    evaluations: int
    quotes: int
    is_blocked: bool


class QuoteDeletionImpact(BaseModel):
    items: int
    orders: int
    is_blocked: bool


class OrderDeletionImpact(BaseModel):
    items: int
    is_blocked: bool


class CustomerInteractionCreate(BaseModel):
    interaction_type: ListKey
    interaction_date: AwareDatetime
    subject: str = Field(min_length=1, max_length=255)
    summary: str | None = None
    outcome: str | None = Field(default=None, max_length=255)
    next_step_hint: str | None = Field(default=None, max_length=255)


class CustomerInteractionUpdate(BaseModel):
    interaction_type: ListKey | None = None
    interaction_date: AwareDatetime | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=255)
    summary: str | None = None
    outcome: str | None = Field(default=None, max_length=255)
    next_step_hint: str | None = Field(default=None, max_length=255)


class CustomerInteractionRead(BaseModel):
    id: UUID
    customer_id: UUID
    interaction_type: ListKey
    interaction_date: ISOAwareDatetime
    subject: str
    summary: str | None
    outcome: str | None
    next_step_hint: str | None
    created_by_user_id: UUID
    created_at: ISODatetime

    model_config = ConfigDict(from_attributes=True)


class CustomerInteractionPage(BaseModel):
    items: list[CustomerInteractionRead]
    total: int
    page: int
    page_size: int
    pages: int


class FollowUpCreate(BaseModel):
    interaction_id: UUID | None = None
    assigned_user_id: UUID | None = None
    due_date: AwareDatetime
    priority: FollowUpPriority = FollowUpPriority.MEDIUM
    reason: str = Field(min_length=1, max_length=255)
    notes: str | None = None


class FollowUpUpdate(BaseModel):
    due_date: AwareDatetime | None = None
    priority: FollowUpPriority | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=255)
    notes: str | None = None
    assigned_user_id: UUID | None = None


class FollowUpComplete(BaseModel):
    completed_at: AwareDatetime | None = None
    notes: str | None = None


class FollowUpCustomerSummary(BaseModel):
    id: UUID
    customer_code: str
    customer_name: str
    name_ar: str | None = None
    name_en: str | None = None


class FollowUpAssignedUser(BaseModel):
    id: UUID
    full_name: str
    email: str
    workforce: WorkforceSummary | None = None


class FollowUpRead(BaseModel):
    id: UUID
    customer: FollowUpCustomerSummary
    interaction_id: UUID | None
    assigned_user_id: UUID | None
    assigned_user: FollowUpAssignedUser | None = None
    created_by: CreatedBySummary | None = None
    due_date: ISOAwareDatetime
    priority: FollowUpPriority
    status: FollowUpStatus
    is_overdue: bool = False
    reason: str
    notes: str | None
    completed_at: ISOAwareDatetime | None
    created_at: ISODatetime
    updated_at: ISODatetime

    @computed_field
    @property
    def is_unassigned(self) -> bool:
        return self.assigned_user_id is None

    model_config = ConfigDict(from_attributes=True)


class FollowUpListResponse(BaseModel):
    items: list[FollowUpRead]
    total: int
    page: int
    page_size: int


class FollowUpBulkReassignRequest(BaseModel):
    from_user_id: UUID
    to_user_id: UUID


class FollowUpBulkReassignResponse(BaseModel):
    from_user_id: UUID
    to_user_id: UUID
    reassigned_count: int


class SampleSpecificationInput(BaseModel):
    @model_validator(mode='before')
    @classmethod
    def unambiguous_specification(cls, data):
        if isinstance(data,dict) and 'property_values' in data and 'requested_spec_json' in data:
            raise ValueError('Supply property_values only; the legacy alias cannot be combined with it.')
        return data


class SampleItemInput(SampleSpecificationInput):
    """One item of a sample (SAMPLES-002). An existing item is named by its id; an item without id is added."""
    id: UUID | None = None
    product_type: str = Field(min_length=1, max_length=120)
    requested_spec_json: dict[str, Any] | None = Field(default=None, validation_alias=AliasChoices('property_values','requested_spec_json'))
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    unit: str | None = Field(default=None, max_length=32)
    # A new item added as the modification of an earlier item of the same sample.
    revises_item_id: UUID | None = None
    cancelled: bool = False


LEGACY_ITEM_FIELDS = ('product_type', 'requested_spec_json', 'requested_sample_quantity', 'unit')


class SampleCreate(SampleSpecificationInput):
    """items: the requested items. A request may still give one item in the older single-item shape
    (product_type, property_values, requested_sample_quantity, unit)."""
    status: SampleStatus = SampleStatus.REQUESTED
    is_sample_requested: bool = False
    request_date: AwareDatetime
    notes: str | None = None
    items: list[SampleItemInput] | None = Field(default=None, min_length=1, max_length=50)
    product_type: str | None = Field(default=None, min_length=1, max_length=120)
    requested_spec_json: dict[str, Any] | None = Field(default=None, validation_alias=AliasChoices('property_values','requested_spec_json'))
    requested_sample_quantity: Decimal | None = None
    unit: str | None = Field(default=None, max_length=32)

    @model_validator(mode='after')
    def one_shape(self):
        if self.items is None:
            if not self.product_type:
                raise ValueError('A sample needs at least one item.')
            quantity = self.requested_sample_quantity if self.requested_sample_quantity and self.requested_sample_quantity > 0 else None
            self.items = [SampleItemInput(product_type=self.product_type, requested_spec_json=self.requested_spec_json,
                                          quantity=quantity, unit=self.unit)]
        elif any(getattr(self, f) is not None for f in LEGACY_ITEM_FIELDS):
            raise ValueError('Give the items, or one item in the single-item shape, not both.')
        return self


class SampleUpdate(SampleSpecificationInput):
    """items: the full list of the sample's items after the edit (an item left out is removed, when nothing refers to
    it). The single-item shape edits the only item of a single-item sample."""
    request_date: AwareDatetime | None = None
    status: SampleStatus | None = None
    is_sample_requested: bool | None = None
    notes: str | None = None
    items: list[SampleItemInput] | None = Field(default=None, min_length=1, max_length=50)
    product_type: str | None = Field(default=None, min_length=1, max_length=120)
    requested_spec_json: dict[str, Any] | None = Field(default=None, validation_alias=AliasChoices('property_values','requested_spec_json'))
    requested_sample_quantity: Decimal | None = None
    unit: str | None = Field(default=None, max_length=32)

    @model_validator(mode='after')
    def one_shape(self):
        if self.items is not None and any(f in self.model_fields_set for f in LEGACY_ITEM_FIELDS):
            raise ValueError('Give the items, or one item in the single-item shape, not both.')
        return self


class SamplePropertyOption(BaseModel):
    value: str
    label_ar: str
    label_en: str


class SamplePropertyDefinition(BaseModel):
    key: str
    name_ar: str
    name_en: str
    kind: str
    unit: str | None = None
    allows_range: bool = False
    required: bool = False
    options: list[SamplePropertyOption] = Field(default_factory=list)


class SampleProductDefinition(BaseModel):
    key: str
    name_ar: str
    name_en: str
    active: bool
    default_unit: str | None = None
    properties: list[SamplePropertyDefinition]


class SampleItemRead(BaseModel):
    id: UUID
    line_no: int
    product_type: str
    requested_spec_json: dict[str, Any] | None
    quantity: Decimal | None
    unit: str | None
    revises_item_id: UUID | None = None
    cancelled_at: ISOAwareDatetime | None = None
    outcome: SampleItemOutcome
    # The date of the latest evaluation the outcome follows.
    evaluated_at: ISOAwareDatetime | None = None
    product_definition: SampleProductDefinition | None = None

    model_config = ConfigDict(from_attributes=True)

    @computed_field
    @property
    def property_values(self) -> dict[str, Any] | None:
        return self.requested_spec_json


class SampleListItem(BaseModel):
    id: UUID
    customer_id: UUID
    sample_code: str
    is_sample_requested: bool
    request_date: ISOAwareDatetime
    status: SampleStatus
    final_outcome: SampleFinalOutcome
    items: list[SampleItemRead] = Field(default_factory=list)
    created_by_user_id: UUID
    created_by_name: str | None = None
    created_at: ISODatetime
    updated_at: ISODatetime
    # On a list page only: the customer, read once for the whole page.
    customer_name: str | None = None
    customer_name_ar: str | None = None
    customer_name_en: str | None = None
    customer_code: str | None = None

    model_config = ConfigDict(from_attributes=True)


class SamplePage(BaseModel):
    items: list[SampleListItem]
    total: int
    page: int
    page_size: int
    pages: int


class SampleRead(SampleListItem):
    notes: str | None


class SampleEvaluationCreate(BaseModel):
    """One item's evaluation. sample_item_id may be left out when the sample has a single item still open."""
    sample_item_id: UUID | None = None
    evaluation_date: AwareDatetime
    result_status: SampleEvaluationResultStatus
    comments: str | None = None
    next_action: SampleEvaluationNextAction


class SampleEvaluationItemInput(BaseModel):
    sample_item_id: UUID
    result_status: SampleEvaluationResultStatus
    next_action: SampleEvaluationNextAction
    comments: str | None = Field(default=None, max_length=4000)


class SampleEvaluationBatchCreate(BaseModel):
    """One evaluation sitting: a result for each item evaluated (SAMPLES-002)."""
    evaluation_date: AwareDatetime
    items: list[SampleEvaluationItemInput] = Field(min_length=1, max_length=50)


class SampleEvaluationUpdate(BaseModel):
    evaluation_date: AwareDatetime | None = None
    result_status: SampleEvaluationResultStatus | None = None
    comments: str | None = None
    next_action: SampleEvaluationNextAction | None = None


class SampleEvaluationRead(BaseModel):
    id: UUID
    sample_id: UUID
    sample_item_id: UUID
    sample_line_no: int | None = None
    evaluation_date: ISOAwareDatetime
    result_status: SampleEvaluationResultStatus
    comments: str | None
    next_action: SampleEvaluationNextAction
    evaluated_by_user_id: UUID
    evaluated_by_name: str | None = None
    created_at: ISODatetime

    model_config = ConfigDict(from_attributes=True)


class QuoteItemCreate(BaseModel):
    line_no: int = Field(ge=1)
    product_type: str = Field(min_length=1, max_length=120)
    requested_spec_json: dict[str, Any] | None = None
    quantity: Decimal = Field(gt=0)
    unit: str = Field(min_length=1, max_length=32)  # a code from commercial/domain/units.py (older free text is kept)
    unit_price: Decimal = Field(ge=0)
    # Percentage of this line taken before VAT (0 = no discount on the line).
    discount_percent: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2)
    description_ar: str | None = Field(default=None, max_length=1000)
    description_en: str | None = Field(default=None, max_length=1000)


class QuoteItemRead(BaseModel):
    id: UUID
    quote_id: UUID
    line_no: int
    product_type: str
    requested_spec_json: dict[str, Any] | None
    quantity: Decimal
    unit: str
    unit_price: Decimal
    line_total: Decimal
    discount_percent: Decimal = Decimal("0")
    discount_amount: Decimal = Decimal("0")
    net_total: Decimal | None = None
    description_ar: str | None = None
    description_en: str | None = None

    model_config = ConfigDict(from_attributes=True)


class QuoteCreate(BaseModel):
    sample_id: UUID | None = None
    issue_date: AwareDatetime
    valid_until: AwareDatetime
    currency: str = Field(default="SAR", pattern="^(SAR|USD)$")
    # The discount is a percentage on each line (QuoteItemCreate.discount_percent); the quotation's amount is their sum.
    # With tax_rate (VAT %), the server computes tax_amount and ignores the one sent.
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    tax_amount: Decimal = Field(default=Decimal("0"), ge=0)
    attention: str | None = Field(default=None, max_length=255)
    subject: str | None = Field(default=None, max_length=255)
    notes: str | None = None
    items: list[QuoteItemCreate] = Field(min_length=1)


class QuoteUpdate(BaseModel):
    sample_id: UUID | None = None
    issue_date: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    # The status changes through issue, accept, reject, expire and revise (SALES-001), never here.
    currency: str | None = Field(default=None, pattern="^(SAR|USD)$")
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    tax_amount: Decimal | None = Field(default=None, ge=0)
    attention: str | None = Field(default=None, max_length=255)
    subject: str | None = Field(default=None, max_length=255)
    notes: str | None = None
    items: list[QuoteItemCreate] | None = Field(default=None, min_length=1)


class QuoteListItem(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    sample_id: UUID | None
    quote_number: str
    issue_date: ISOAwareDatetime
    valid_until: ISOAwareDatetime
    status: QuoteStatus
    currency: str
    subtotal_amount: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    created_by_user_id: UUID
    created_at: ISODatetime
    updated_at: ISODatetime

    customer_name: str | None = None
    customer_name_ar: str | None = None
    customer_name_en: str | None = None
    customer_code: str | None = None

    model_config = ConfigDict(from_attributes=True)


class StatusHistoryEntry(BaseModel):
    action: str
    from_status: str | None = None
    to_status: str
    revision: int
    reason: str | None = None
    actor_name: str | None = None
    created_at: ISODatetime


class LifecycleReason(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class OptionalReason(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class QuoteOrderSummary(BaseModel):
    id: UUID
    order_number: str
    status: CommercialOrderStatus


class QuotePage(BaseModel):
    items: list[QuoteListItem]
    total: int
    page: int
    page_size: int
    pages: int


class QuoteRead(QuoteListItem):
    revision: int = 1
    allowed_actions: list[str] = Field(default_factory=list)
    history: list[StatusHistoryEntry] = Field(default_factory=list)
    orders: list[QuoteOrderSummary] = Field(default_factory=list)
    notes: str | None
    tax_rate: Decimal | None = None
    attention: str | None = None
    subject: str | None = None
    items: list[QuoteItemRead]


class CommercialOrderItemCreate(BaseModel):
    line_no: int = Field(ge=1)
    product_type: str = Field(min_length=1, max_length=120)
    requested_spec_json: dict[str, Any] | None = None
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    unit: str = Field(min_length=1, max_length=32)
    agreed_unit_price: Decimal | None = Field(default=None, ge=0)


class CommercialOrderItemRead(BaseModel):
    id: UUID
    commercial_order_id: UUID
    line_no: int
    product_type: str
    requested_spec_json: dict[str, Any] | None
    quantity: Decimal
    unit: str
    agreed_unit_price: Decimal | None
    line_total: Decimal | None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("agreed_unit_price")
    @classmethod
    def _price_places(cls, value):
        # Stored with four places for a discounted price (11.4855); a whole-halala price reads as before (2.50).
        if value is None:
            return value
        short = value.quantize(Decimal("0.01"))
        return short if short == value else value.normalize()


class CommercialOrderCreate(BaseModel):
    # Prices are optional; a priced order has a currency (the quotation's, or the organization's default).
    currency: str | None = Field(default=None, pattern='^(SAR|USD)$')
    customer_reference: str | None = Field(default=None, max_length=120)
    quote_id: UUID | None = None
    order_date: AwareDatetime
    requested_delivery_date: AwareDatetime | None = None
    notes: str | None = None
    # VAT %: the organization's rate or 0 (without VAT). Omitted on create: the quotation's rate, else the organization's.
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    items: list[CommercialOrderItemCreate] = Field(min_length=1)


class CommercialOrderUpdate(BaseModel):
    """A draft only. The status changes through confirm, revise and cancel (SALES-001)."""
    currency: str | None = Field(default=None, pattern='^(SAR|USD)$')
    customer_reference: str | None = Field(default=None, max_length=120)
    quote_id: UUID | None = None
    order_date: AwareDatetime | None = None
    requested_delivery_date: AwareDatetime | None = None
    notes: str | None = None
    # VAT %: the organization's rate or 0 (without VAT). Omitted on create: the quotation's rate, else the organization's.
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    items: list[CommercialOrderItemCreate] | None = Field(default=None, min_length=1)


class CommercialOrderListItem(BaseModel):
    id: UUID
    organization_id: UUID
    customer_id: UUID
    quote_id: UUID | None
    order_number: str
    order_date: ISOAwareDatetime
    status: CommercialOrderStatus
    requested_delivery_date: ISOAwareDatetime | None
    customer_reference: str | None = None
    revision: int = 1
    created_by_user_id: UUID
    created_at: ISODatetime
    updated_at: ISODatetime

    customer_name: str | None = None
    customer_name_ar: str | None = None
    customer_name_en: str | None = None
    customer_code: str | None = None
    quote_number: str | None = None

    model_config = ConfigDict(from_attributes=True)


class CommercialOrderPage(BaseModel):
    items: list[CommercialOrderListItem]
    total: int
    page: int
    page_size: int
    pages: int


class CommercialOrderRead(CommercialOrderListItem):
    confirm_blocked_reason: Literal["preparer"] | None = None
    currency: str | None = None
    confirmed_at: ISODatetime | None = None
    confirmed_by_user_id: UUID | None = None
    allowed_actions: list[str] = Field(default_factory=list)
    # {line id: quantity the production demands in force took}; fulfilment: none · partial · full.
    transferred_quantities: dict[str, Decimal] = Field(default_factory=dict)
    fulfilment: str = "none"
    history: list[StatusHistoryEntry] = Field(default_factory=list)
    notes: str | None
    # Before VAT, VAT and including VAT; tax and total are null while the rate is not set (an older order).
    tax_rate: Decimal | None = None
    subtotal_amount: Decimal | None = None
    tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    items: list[CommercialOrderItemRead]
