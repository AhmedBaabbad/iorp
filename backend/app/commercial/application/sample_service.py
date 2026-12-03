from json import dumps
from uuid import UUID

from app.core.interfaces.user_directory import directory
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import Base
from app.commercial.application import record_history as H
from app.core.interfaces import product_catalog
from app.commercial.api.schemas import (LEGACY_ITEM_FIELDS, SampleCreate, SampleDeletionImpact, SampleEvaluationBatchCreate,
                                        SampleEvaluationCreate, SampleItemInput, SampleUpdate)
from app.commercial.domain import sample_outcome as outcome_rules
from app.commercial.domain.enums import SampleItemOutcome, SampleStatus
from app.commercial.infrastructure.models import Sample, SampleEvaluation, SampleItem
from app.core.utils import utc_now
from app.commercial.infrastructure.repositories import customer_labels
from app.commercial.infrastructure.repositories import (
    CustomerRepository,
    QuoteRepository,
    SampleEvaluationRepository,
    SampleRepository,
)
from app.core.tenancy import TenantContext
from app.core import numbering
from app.foundation.application.services import FoundationService


class SampleError(Exception):
    """A sample rule refused the request: a stable code and its HTTP status (the route answers {"code": ...})."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


class SampleService:
    def __init__(self, db: Session, owner_user_id: UUID | None = None) -> None:
        """owner_user_id: see only the records of this sales owner's customers (RBAC-002, visibility.py)."""
        self.db = db
        self.customers = CustomerRepository(db)
        self.samples = SampleRepository(db)
        self.sample_evaluations = SampleEvaluationRepository(db)
        self.quotes = QuoteRepository(db)
        self.samples.owner_user_id = owner_user_id
        self.quotes.owner_user_id = owner_user_id
        self.customers.owner_user_id = owner_user_id
        self.sample_evaluations.owner_user_id = owner_user_id

    def create_sample(
        self,
        tenant: TenantContext,
        customer_id: UUID,
        data: SampleCreate,
    ) -> Sample | None:
        customer = self.customers.get_by_id(tenant.organization_id, customer_id)
        if customer is None:
            return None
        if data.status == SampleStatus.EVALUATED:
            raise ValueError(
                "Sample status 'evaluated' can only be set by creating a sample evaluation."
            )
        for item in data.items:  # refused before anything is written, the sample number included
            if item.id is not None or item.revises_item_id is not None:
                raise SampleError("SAMPLE_ITEM_NOT_FOUND", 404)
            product_catalog.validate_sample_properties(self.db, tenant.organization_id, item.product_type, item.requested_spec_json or {})

        year = numbering.organization_year(self.db, tenant.organization_id)
        highest = self.samples.get_highest_sample_code_sequence(tenant.organization_id, year)
        self.samples.ensure_code_counter(tenant.organization_id, year, highest)
        counter = self.samples.get_code_counter_for_update(tenant.organization_id, year)
        if counter is None:
            raise ValueError("Sample code counter could not be initialized.")
        counter.last_value += 1
        sample_code = f"RFS-{year}-{counter.last_value:03d}"

        sample = Sample(
            customer_id=customer.id,
            sample_code=sample_code,
            created_by_user_id=tenant.user_id,
            status=data.status,
            is_sample_requested=data.is_sample_requested,
            request_date=data.request_date,
            notes=data.notes,
        )

        try:
            self.samples.add(sample)
            self._write_items(tenant, sample, data.items)
            self.recompute(sample)
            self.db.flush()
            H.event(self.db, tenant, H.SAMPLE, sample.id, sample.sample_code, "sample.created")
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ValueError("Sample could not be saved due to invalid or duplicate data.") from exc

        self.db.refresh(sample)
        return self._attach_sample_created_by_name(tenant, sample)

    # ── items and outcomes (SAMPLES-002) ───────────────────────────────────────────────────────
    def _write_items(self, tenant: TenantContext, sample: Sample, inputs) -> bool:
        """Bring the sample's items to the given list; returns whether an item was added.

        An item keeps its line number; a new item takes the next one. An evaluated item keeps its product and
        specification (a different one is a new item, or the modification of this one). An item may be removed only
        while nothing refers to it (no evaluation, no later item modifying it, no complaint line); otherwise it is
        cancelled instead."""
        existing = {item.id: item for item in sample.items}
        evaluated = self.sample_evaluations.evaluated_item_ids(sample.id) if existing else set()
        seen, added, targets = set(), False, {}
        next_line = max((item.line_no for item in sample.items), default=0) + 1
        now = utc_now()
        for data in inputs:
            item = existing.get(data.id) if data.id else None
            if data.id and item is None:
                raise SampleError("SAMPLE_ITEM_NOT_FOUND", 404)
            if data.id in seen:
                raise SampleError("SAMPLE_ITEM_DUPLICATE", 422)
            values = data.requested_spec_json or {}
            if item is None:
                product_catalog.validate_sample_properties(self.db, tenant.organization_id, data.product_type, values)
                item = SampleItem(line_no=next_line, product_type=data.product_type, requested_spec_json=data.requested_spec_json)
                next_line += 1
                sample.items.append(item)
                added = True
            else:
                seen.add(item.id)
                changed = data.product_type != item.product_type or dumps(values, sort_keys=True) != dumps(item.requested_spec_json or {}, sort_keys=True)
                if changed:
                    if item.id in evaluated:
                        raise SampleError("SAMPLE_ITEM_EVALUATED", 409)
                    item.requested_spec_json = product_catalog.validate_sample_properties(
                        self.db, tenant.organization_id, data.product_type, values,
                        existing_key=item.product_type, existing_values=item.requested_spec_json)
                    item.product_type = data.product_type
            item.quantity = data.quantity if sample.is_sample_requested else None
            item.unit = data.unit
            if data.cancelled and item.cancelled_at is None:
                item.cancelled_at = now
            elif not data.cancelled:
                item.cancelled_at = None
            targets[id(item)] = data.revises_item_id
        self.db.flush()
        wanted = {target for target in targets.values() if target}
        for item in list(sample.items):
            if item.id in existing and item.id not in seen:
                if item.id in evaluated or item.id in wanted or self.samples.item_in_complaints(item.id):
                    raise SampleError("SAMPLE_ITEM_IN_USE", 409)
                sample.items.remove(item)
        if not sample.items:
            raise SampleError("SAMPLE_ITEMS_REQUIRED", 422)
        lines = {item.id: item.line_no for item in sample.items}
        for item in sample.items:
            target = targets.get(id(item))
            # Only an earlier item of the same sample can be modified by a later one.
            if target is not None and (target not in lines or lines[target] >= item.line_no):
                raise SampleError("SAMPLE_ITEM_REVISES_INVALID", 422)
            item.revises_item_id = target
        self.db.flush()
        return added

    def recompute(self, sample: Sample) -> None:
        """Each item's outcome, then the sample's final outcome (commercial/domain/sample_outcome.py)."""
        latest = self.sample_evaluations.latest_results(sample.id)
        cancelled = sample.status == SampleStatus.CANCELLED
        revised = {item.revises_item_id for item in sample.items if item.revises_item_id and item.cancelled_at is None}
        for item in sample.items:
            item.outcome = outcome_rules.item_outcome(sample_cancelled=cancelled, item_cancelled=item.cancelled_at is not None,
                                                      revised=item.id in revised, latest_result=latest.get(item.id))
        sample.final_outcome = outcome_rules.final_outcome(cancelled, [item.outcome for item in sample.items])

    @staticmethod
    def _all_judged(sample: Sample) -> bool:
        counted = [item for item in sample.items if item.outcome not in outcome_rules.CLOSED]
        return bool(counted) and all(item.outcome != SampleItemOutcome.PENDING for item in counted)

    def _settle_status(self, sample: Sample) -> None:
        """After an evaluation changed: evaluated once every item that counts has a result, otherwise delivered."""
        if sample.status != SampleStatus.CANCELLED:
            sample.status = SampleStatus.EVALUATED if self._all_judged(sample) else SampleStatus.DELIVERED

    @staticmethod
    def _state(sample: Sample) -> tuple[dict, dict]:
        """(sample fields, items by line) as the history compares them."""
        lines = {item.id: item.line_no for item in sample.items}
        head = H.snapshot(sample, H.SAMPLE_FIELDS)
        items = {item.line_no: {**H.snapshot(item, H.SAMPLE_ITEM_FIELDS),
                                "revises": lines.get(item.revises_item_id),
                                "cancelled": item.cancelled_at is not None} for item in sample.items}
        return head, items

    def _history_changes(self, before, sample) -> list:
        head, items = self._state(sample)
        return (H.changes(before[0], head, H.SAMPLE_FIELDS)
                + H.line_changes(before[1], items, H.SAMPLE_ITEM_FIELDS + ("revises", "cancelled")))

    def get_deletion_impact(
        self,
        tenant: TenantContext,
        sample_id: UUID,
    ) -> SampleDeletionImpact | None:
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None

        quotes = self.quotes.count_by_sample(sample.id)
        return SampleDeletionImpact(
            evaluations=self.sample_evaluations.count_by_sample(sample.id),
            quotes=quotes,
            is_blocked=quotes > 0,
        )

    def delete_sample(self, tenant: TenantContext, sample_id: UUID) -> bool:
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return False

        if self.quotes.count_by_sample(sample.id) > 0:
            raise ValueError(
                "Cannot delete a sample that is referenced by quotes. Remove the quotes first.",
            )

        # The sample's own page goes with it: its deletion is kept in its customer's history.
        H.event(self.db, tenant, H.CUSTOMER, sample.customer_id, H.customer_name(self.db, tenant, sample.customer_id),
                "sample.deleted", extra=H.changes(H.snapshot(sample, ("status", "final_outcome")), {}, ("status", "final_outcome")),
                related=H.subject("sample", sample.id, sample.sample_code))
        self.sample_evaluations.delete_for_sample(sample_id)
        self.samples.delete(sample)
        self.db.commit()
        return True

    def list_samples(self, tenant: TenantContext) -> list[Sample]:
        samples = self.samples.list_by_organization(tenant.organization_id)
        return [self._attach_sample_created_by_name(tenant, sample) for sample in samples]

    def page_samples(self, tenant: TenantContext, filters, params):
        """One page of samples, with the customer, the author and the product read once for the whole page."""
        samples, total = self.samples.page(tenant.organization_id, filters, params)
        labels = customer_labels(self.db, tenant.organization_id, [s.customer_id for s in samples])
        foundation = FoundationService(self.db)
        people = {}
        for user_id in {s.created_by_user_id for s in samples}:
            user = foundation.get_user_by_id_in_organization(user_id, tenant.organization_id)
            people[user_id] = directory().names(self.db, tenant.organization_id, [user.id]).get(user.id) if user is not None else None
        self._describe_items(samples, tenant)
        for sample in samples:
            sample.customer_name, sample.customer_code, sample.customer_name_ar, sample.customer_name_en = labels.get(sample.customer_id, (None, None, None, None))
            sample.created_by_name = people.get(sample.created_by_user_id)
        return samples, total

    def list_samples_for_customer(
        self,
        tenant: TenantContext,
        customer_id: UUID,
    ) -> list[Sample] | None:
        customer = self.customers.get_by_id(tenant.organization_id, customer_id)
        if customer is None:
            return None

        samples = self.samples.list_by_customer(tenant.organization_id, customer_id)
        return [self._attach_sample_created_by_name(tenant, sample) for sample in samples]

    def get_sample(self, tenant: TenantContext, sample_id: UUID) -> Sample | None:
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None
        return self._attach_sample_created_by_name(tenant, sample)

    def update_sample(
        self,
        tenant: TenantContext,
        sample_id: UUID,
        data: SampleUpdate,
    ) -> Sample | None:
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None

        payload = data.model_dump(exclude_unset=True, exclude={"items", *LEGACY_ITEM_FIELDS})
        if payload.get("status") == SampleStatus.EVALUATED and sample.status != SampleStatus.EVALUATED:
            raise ValueError(
                "Sample status 'evaluated' can only be set by creating a sample evaluation."
            )
        items = data.items
        legacy = [f for f in LEGACY_ITEM_FIELDS if f in data.model_fields_set]
        if items is None and legacy:
            if len(sample.items) != 1:
                raise SampleError("SAMPLE_ITEMS_REQUIRED", 422)
            only = sample.items[0]
            items = [SampleItemInput(
                id=only.id,
                product_type=data.product_type if "product_type" in legacy and data.product_type else only.product_type,
                requested_spec_json=data.requested_spec_json if "requested_spec_json" in legacy else only.requested_spec_json,
                quantity=(data.requested_sample_quantity if data.requested_sample_quantity and data.requested_sample_quantity > 0 else None)
                if "requested_sample_quantity" in legacy else only.quantity,
                unit=data.unit if "unit" in legacy else only.unit,
                revises_item_id=only.revises_item_id, cancelled=only.cancelled_at is not None)]

        before = self._state(sample)
        for field, value in payload.items():
            setattr(sample, field, value)
        if payload.get("is_sample_requested") is False:
            for item in sample.items:
                item.quantity = None

        try:
            try:
                added = self._write_items(tenant, sample, items) if items is not None else False
            except (SampleError, product_catalog.ProductSpecificationError):
                self.db.rollback()  # nothing of a refused edit stays in the session
                raise
            if added and sample.status in (SampleStatus.DELIVERED, SampleStatus.EVALUATED):
                # A new item has to be prepared and delivered like the rest: the sample goes back to preparation.
                sample.status = SampleStatus.IN_PREPARATION
            self.recompute(sample)
            if sample.status == SampleStatus.EVALUATED and not self._all_judged(sample):
                sample.status = SampleStatus.DELIVERED
            self.db.flush()
            H.event(self.db, tenant, H.SAMPLE, sample.id, sample.sample_code, "sample.updated",
                    extra=self._history_changes(before, sample))
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ValueError("Sample could not be saved due to invalid or duplicate data.") from exc

        self.db.refresh(sample)
        return self._attach_sample_created_by_name(tenant, sample)

    def create_sample_evaluation(
        self,
        tenant: TenantContext,
        sample_id: UUID,
        data: SampleEvaluationCreate,
    ) -> SampleEvaluation | None:
        """One item's evaluation; without an item, the only item still open of the sample."""
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None
        item_id = data.sample_item_id
        if item_id is None:
            open_items = [item for item in sample.items if item.outcome not in outcome_rules.CLOSED]
            if len(open_items) != 1:
                raise SampleError("SAMPLE_ITEM_REQUIRED", 422)
            item_id = open_items[0].id
        values = data.model_dump(exclude={"sample_item_id", "evaluation_date"})
        created = self._evaluate(tenant, sample, data.evaluation_date, [dict(values, sample_item_id=item_id)])
        return created[0] if created else None

    def create_sample_evaluations(self, tenant: TenantContext, sample_id: UUID, data: SampleEvaluationBatchCreate):
        """One evaluation sitting: a result for each item evaluated, saved together."""
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None
        if len({item.sample_item_id for item in data.items}) != len(data.items):
            raise SampleError("SAMPLE_ITEM_DUPLICATE", 422)
        return self._evaluate(tenant, sample, data.evaluation_date, [item.model_dump() for item in data.items])

    def _evaluate(self, tenant, sample, evaluation_date, results) -> list[SampleEvaluation]:
        if sample.status == SampleStatus.CANCELLED:
            raise ValueError("Cannot evaluate a cancelled sample.")
        items = {item.id: item for item in sample.items}
        for result in results:
            item = items.get(result["sample_item_id"])
            if item is None:
                raise SampleError("SAMPLE_ITEM_NOT_FOUND", 404)
            if item.outcome in outcome_rules.CLOSED:
                raise SampleError("SAMPLE_ITEM_CLOSED", 409)
        before = self._state(sample)
        created = []
        try:
            for result in results:
                evaluation = SampleEvaluation(sample_id=sample.id, evaluated_by_user_id=tenant.user_id,
                                              evaluation_date=evaluation_date, **result)
                self.sample_evaluations.add(evaluation)
                created.append(evaluation)
            self.db.flush()
            self.recompute(sample)
            self._settle_status(sample)
            self.db.flush()
            for evaluation in created:
                line = items[evaluation.sample_item_id].line_no
                self._evaluation_event(tenant, sample, evaluation, "sample.evaluation_added",
                                       extra=[dict(change, line=line, line_change="added")
                                              for change in H.created(H.snapshot(evaluation, H.EVALUATION_FIELDS), H.EVALUATION_FIELDS)])
            H.event(self.db, tenant, H.SAMPLE, sample.id, sample.sample_code, "sample.outcome_updated",
                    extra=self._history_changes(before, sample))
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise ValueError("Sample evaluation could not be saved due to invalid data.") from exc
        for evaluation in created:
            self.db.refresh(evaluation)
        return [self._attach_evaluated_by_name(tenant, evaluation) for evaluation in created]

    def update_sample_evaluation(self, tenant: TenantContext, evaluation_id: UUID, data) -> SampleEvaluation | None:
        """Corrects an evaluation (commercial:evaluations:update); the item's and the sample's outcomes follow."""
        evaluation = self.sample_evaluations.get_by_id(tenant.organization_id, evaluation_id)
        if evaluation is None:
            return None
        sample = self.samples.get_by_id(tenant.organization_id, evaluation.sample_id)
        state = self._state(sample)
        before = H.snapshot(evaluation, H.EVALUATION_FIELDS)
        for field, value in data.model_dump(exclude_unset=True).items():
            if value is None:
                if field != "comments":
                    raise ValueError(f"{field} cannot be empty.")
            setattr(evaluation, field, value)
        self.db.flush()
        self.recompute(sample)
        self._settle_status(sample)
        self.db.flush()
        found = H.changes(before, H.snapshot(evaluation, H.EVALUATION_FIELDS), H.EVALUATION_FIELDS)
        if found:
            self._evaluation_event(tenant, sample, evaluation, "sample.evaluation_updated", extra=found + self._history_changes(state, sample))
        self.db.commit()
        self.db.refresh(evaluation)
        return self._attach_evaluated_by_name(tenant, evaluation)

    def delete_sample_evaluation(self, tenant: TenantContext, evaluation_id: UUID) -> bool:
        """Removes an evaluation recorded by mistake (commercial:evaluations:delete). The item goes back to its previous
        evaluation (or to awaiting one); a sample whose items are not all judged any more goes back to delivered."""
        evaluation = self.sample_evaluations.get_by_id(tenant.organization_id, evaluation_id)
        if evaluation is None:
            return False
        sample = self.samples.get_by_id(tenant.organization_id, evaluation.sample_id)
        state = self._state(sample) if sample is not None else None
        self.db.delete(evaluation)
        self.db.flush()
        if sample is not None:
            self.recompute(sample)
            if sample.status == SampleStatus.EVALUATED and not self._all_judged(sample):
                sample.status = SampleStatus.DELIVERED
            self.db.flush()
            self._evaluation_event(tenant, sample, evaluation, "sample.evaluation_deleted",
                                   extra=H.changes(H.snapshot(evaluation, H.EVALUATION_FIELDS), {}, H.EVALUATION_FIELDS)
                                   + self._history_changes(state, sample))
        self.db.commit()
        return True

    def _evaluation_event(self, tenant, sample, evaluation, action, extra):
        """Evaluations are kept under their sample: its history shows each one added, corrected or removed."""
        H.event(self.db, tenant, H.SAMPLE, sample.id, sample.sample_code, action, extra=extra,
                related=H.subject("evaluation", evaluation.id, evaluation.evaluation_date))

    def list_sample_evaluations(
        self,
        tenant: TenantContext,
        sample_id: UUID, **filters,
    ) -> list[SampleEvaluation] | None:
        sample = self.samples.get_by_id(tenant.organization_id, sample_id)
        if sample is None:
            return None

        result = self.sample_evaluations.list_by_sample(tenant.organization_id, sample_id, **filters)
        rows, total = result if filters.get('page') is not None else (result, 0)
        ids = {row.evaluated_by_user_id for row in rows}
        names = directory().names(self.db, tenant.organization_id, ids)
        lines = self.sample_evaluations.line_numbers([row.sample_item_id for row in rows])
        for row in rows:
            row.evaluated_by_name = names.get(row.evaluated_by_user_id)
            row.sample_line_no = lines.get(row.sample_item_id)
        return (rows, total) if filters.get('page') is not None else rows

    def get_sample_evaluation(
        self,
        tenant: TenantContext,
        evaluation_id: UUID,
    ) -> SampleEvaluation | None:
        evaluation = self.sample_evaluations.get_by_id(tenant.organization_id, evaluation_id)
        return self._attach_evaluated_by_name(tenant, evaluation) if evaluation else None

    def _attach_evaluated_by_name(self, tenant: TenantContext, evaluation: SampleEvaluation) -> SampleEvaluation:
        user = FoundationService(self.db).get_user_by_id_in_organization(
            evaluation.evaluated_by_user_id, tenant.organization_id,
        )
        evaluation.evaluated_by_name = directory().names(self.db, tenant.organization_id, [user.id]).get(user.id) if user is not None else None
        evaluation.sample_line_no = self.sample_evaluations.line_numbers([evaluation.sample_item_id]).get(evaluation.sample_item_id)
        return evaluation

    def _attach_sample_created_by_name(
        self,
        tenant: TenantContext,
        sample: Sample,
    ) -> Sample:
        foundation = FoundationService(self.db)
        user = foundation.get_user_by_id_in_organization(
            sample.created_by_user_id,
            tenant.organization_id,
        )
        sample.created_by_name = directory().names(self.db, tenant.organization_id, [user.id]).get(user.id) if user is not None else None
        self._describe_items([sample], tenant)
        return sample

    def _describe_items(self, samples, tenant) -> None:
        """Each item's product definition and the date of the evaluation its outcome follows."""
        items = [item for sample in samples for item in sample.items]
        definitions = product_catalog.products(self.db, tenant.organization_id, {item.product_type for item in items})
        dates = self.sample_evaluations.latest_dates([item.id for item in items])
        for item in items:
            definition = definitions.get(item.product_type)
            item.product_definition = self.product_view(definition) if definition else None
            item.evaluated_at = dates.get(item.id)

    @staticmethod
    def product_view(product):
        return dict(key=product.key,name_ar=product.name_ar,name_en=product.name_en,active=product.active,
            default_unit=product.default_unit,properties=[dict(key=p.key,name_ar=p.name_ar,name_en=p.name_en,
                kind=p.kind,unit=p.unit,required=p.required,allows_range=p.allows_range,options=[dict(value=v,label_ar=ar,label_en=en) for v,ar,en in p.options])
                for p in product.properties])

    def product_options(self,tenant):
        return [self.product_view(p) for p in product_catalog.sample_products(self.db,tenant.organization_id)]
