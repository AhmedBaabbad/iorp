"""Test parameters and product specifications (QUAL-SPEC-001): the single writer of both.

A specification revision is edited only while a draft; activating it supersedes the revision in force with the
same code. Changing a specification in force means revising it: a new draft copying its lines, revision + 1.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.pagination import paginate
from app.core.utils import utc_now
from app.core.interfaces.product_catalog import unknown_product_types, numeric_properties
from app.core.interfaces.activity_log import get_registered_activity_logger
from app.core.interfaces.reference_lists import assert_reference_text, reference_text_item, reference_list_defined
from app.quality.domain import specifications as rules
from app.quality.domain.rules import QualityError
from app.quality.infrastructure.models import QualitySpecification, QualitySpecificationLine, QualityTestParameter
from .support import log_activity, user_names

LINE_FIELDS = ("target_source", "order_spec_key", "target_value", "tolerance_minus", "tolerance_plus", "min_value", "max_value",
               "requirement_ar", "requirement_en", "acceptance_ar", "acceptance_en", "method_ar", "method_en", "readings_required")


class SpecificationService:
    def __init__(self, db, tenant):
        self.db, self.tenant, self.org = db, tenant, tenant.organization_id

    # ── test parameters ─────────────────────────────────────────────────────────────────────────
    def _method_values(self, method_en, method_ar, previous_en=None, previous_ar=None):
        try:
            assert_reference_text(self.db, self.org, "test_method", method_en, previous_en)
        except HTTPException as exc:
            raise QualityError("REFERENCE_VALUE_UNAVAILABLE", 422) from exc
        item = reference_text_item(self.db, self.org, "test_method", method_en)
        if item is not None:
            return dict(method_en=item.name_en, method_ar=item.name_ar)
        if (not method_en and method_ar and (method_en or None, method_ar or None) != (previous_en or None, previous_ar or None)
                and reference_list_defined(self.db, self.org, "test_method")):
            raise QualityError("REFERENCE_VALUE_UNAVAILABLE", 422)
        return dict(method_en=method_en, method_ar=method_ar)

    def parameters(self, active_only=False, *, page=None, search="", status=None):
        query = select(QualityTestParameter).where(QualityTestParameter.organization_id == self.org)
        if active_only:
            query = query.where(QualityTestParameter.is_active.is_(True))
        if status:
            query = query.where(QualityTestParameter.is_active.is_(status == 'active'))
        if search:
            query = query.where(QualityTestParameter.code.icontains(search, autoescape=True) | QualityTestParameter.name_ar.icontains(search, autoescape=True) | QualityTestParameter.name_en.icontains(search, autoescape=True))
        query = query.order_by(QualityTestParameter.sort_order, QualityTestParameter.code, QualityTestParameter.id)
        return paginate(self.db, query, page) if page is not None else list(self.db.scalars(query))

    def _parameter(self, parameter_id) -> QualityTestParameter:
        parameter = self.db.scalar(select(QualityTestParameter).where(QualityTestParameter.id == parameter_id,
                                                                      QualityTestParameter.organization_id == self.org))
        if parameter is None:
            raise QualityError("PARAMETER_NOT_FOUND", 404)
        return parameter

    def create_parameter(self, data) -> QualityTestParameter:
        method = self._method_values(data.method_en, data.method_ar)
        code = data.code.strip().upper()
        if self.db.scalar(select(QualityTestParameter.id).where(QualityTestParameter.organization_id == self.org, QualityTestParameter.code == code)):
            raise QualityError("PARAMETER_CODE_TAKEN", parameter_code=code)
        parameter = QualityTestParameter(organization_id=self.org, code=code, name_ar=data.name_ar, name_en=data.name_en, kind=data.kind,
                                         unit=data.unit if data.kind == rules.NUMERIC else None, **method,
                                         sort_order=data.sort_order, is_active=True)
        self.db.add(parameter)
        self.db.commit()
        return parameter

    def update_parameter(self, parameter_id, data) -> QualityTestParameter:
        parameter = self._parameter(parameter_id)
        values = data.model_dump(exclude_unset=True)
        values.update(self._method_values(values.get("method_en", parameter.method_en), values.get("method_ar", parameter.method_ar), parameter.method_en, parameter.method_ar))
        # The kind decides how a parameter is measured; specifications and inspections already rely on it.
        for field in ("name_ar", "name_en", "unit", "method_ar", "method_en", "is_active", "sort_order"):
            if field in values:
                setattr(parameter, field, values[field] if not (field == "unit" and parameter.kind != rules.NUMERIC) else None)
        self.db.commit()
        return parameter

    def add_standard_parameters(self) -> list[QualityTestParameter]:
        """The strapping-band parameters, added once; existing codes are left as the organization edited them."""
        existing = set(self.db.scalars(select(QualityTestParameter.code).where(QualityTestParameter.organization_id == self.org)))
        for order, (code, name_ar, name_en, kind, unit, method) in enumerate(rules.STANDARD_PARAMETERS, 1):
            if code not in existing:
                wording = self._method_values(method, None)
                self.db.add(QualityTestParameter(organization_id=self.org, code=code, name_ar=name_ar, name_en=name_en, kind=kind,
                                                 unit=unit, **wording, sort_order=order * 10, is_active=True))
        self.db.commit()
        return self.parameters()

    # ── specifications ──────────────────────────────────────────────────────────────────────────
    def _get(self, spec_id, lock=False) -> QualitySpecification:
        query = select(QualitySpecification).where(QualitySpecification.id == spec_id, QualitySpecification.organization_id == self.org)
        spec = self.db.scalar(query.with_for_update() if lock else query)
        if spec is None:
            raise QualityError("SPECIFICATION_NOT_FOUND", 404)
        return spec

    def get(self, spec_id) -> QualitySpecification:
        return self._get(spec_id)

    def list(self, status=None, product_type=None, search=None, *, page=None):
        query = select(QualitySpecification).where(QualitySpecification.organization_id == self.org)
        if status:
            query = query.where(QualitySpecification.status == status)
        if product_type:
            query = query.where(QualitySpecification.product_type == product_type)
        if search:
            query = query.where(QualitySpecification.code.icontains(search, autoescape=True) | QualitySpecification.title.icontains(search, autoescape=True))
        query = query.order_by(QualitySpecification.code, QualitySpecification.revision.desc(), QualitySpecification.id)
        return paginate(self.db, query, page) if page is not None else list(self.db.scalars(query.limit(500)))

    def active_for(self, product_type) -> list[QualitySpecification]:
        return list(self.db.scalars(select(QualitySpecification).where(
            QualitySpecification.organization_id == self.org, QualitySpecification.status == rules.ACTIVE,
            func.lower(QualitySpecification.product_type) == (product_type or "").lower()).order_by(QualitySpecification.code)))

    def lines(self, spec_id) -> list[tuple[QualitySpecificationLine, QualityTestParameter]]:
        return list(self.db.execute(select(QualitySpecificationLine, QualityTestParameter)
                                    .join(QualityTestParameter, QualityTestParameter.id == QualitySpecificationLine.parameter_id)
                                    .where(QualitySpecificationLine.specification_id == spec_id)
                                    .order_by(QualitySpecificationLine.position, QualityTestParameter.sort_order)).all())

    def view(self, spec, detail=False, can=lambda _code: False) -> dict:
        names = user_names(self.db, self.org, [spec.created_by_user_id, spec.activated_by_user_id])
        actions = [a for a, ok in (("edit", spec.status == rules.DRAFT and can("update")), ("activate", spec.status == rules.DRAFT and can("activate")),
                                   ("revise", spec.status != rules.DRAFT and can("create")), ("copy", can("create"))) if ok]
        view = dict(created_by_name=names.get(spec.created_by_user_id), activated_by_name=names.get(spec.activated_by_user_id), actions=actions)
        if detail:
            properties = {p.key: p for p in numeric_properties(self.db, self.org)}
            view["lines"] = [dict({f: getattr(line, f) for f in LINE_FIELDS}, id=line.id, position=line.position, parameter_id=p.id,
                                  parameter_code=p.code, name_ar=p.name_ar, name_en=p.name_en, kind=p.kind, unit=p.unit,
                                  parameter_method_ar=p.method_ar, parameter_method_en=p.method_en,
                                  order_spec_name_ar=properties[line.order_spec_key].name_ar if line.order_spec_key in properties else p.name_ar,
                                  order_spec_name_en=properties[line.order_spec_key].name_en if line.order_spec_key in properties else p.name_en) for line, p in self.lines(spec.id)]
        return view

    def _write_lines(self, spec, lines):
        saved = self.lines(spec.id)
        previous = {line.parameter_id: line.order_spec_key for line, _ in saved}
        previous_methods = {line.parameter_id: (line.method_en, line.method_ar) for line, _ in saved}
        available = {prop.key for prop in numeric_properties(self.db, self.org)}
        parameters = {p.id: p for p in self.parameters()}
        seen = set()
        for previous_line in self.db.scalars(select(QualitySpecificationLine).where(QualitySpecificationLine.specification_id == spec.id)):
            self.db.delete(previous_line)
        self.db.flush()
        for position, line in enumerate(lines, 1):
            parameter = parameters.get(line.parameter_id)
            if parameter is None:
                raise QualityError("PARAMETER_NOT_FOUND", 404)
            if parameter.id in seen:
                raise QualityError("PARAMETER_REPEATED", 400, parameter=parameter.code)
            if parameter.kind == rules.NUMERIC and line.target_source == rules.ORDER_LINE and line.order_spec_key and line.order_spec_key not in available and previous.get(line.parameter_id) != line.order_spec_key:
                raise QualityError("ORDER_SPEC_KEY_UNKNOWN", 400, key=line.order_spec_key)
            seen.add(parameter.id)
            values = {f: getattr(line, f) for f in LINE_FIELDS}
            values.update(self._method_values(line.method_en, line.method_ar, *previous_methods.get(line.parameter_id, (None, None))))
            if parameter.kind == rules.ATTRIBUTE:
                values.update(target_source=rules.NO_TARGET, order_spec_key=None, target_value=None, tolerance_minus=None, tolerance_plus=None,
                              min_value=None, max_value=None, readings_required=1)
            rules.assert_line(parameter.kind, dict(values, parameter_code=parameter.code))
            self.db.add(QualitySpecificationLine(specification_id=spec.id, parameter_id=parameter.id, position=position, **values))

    def _assert_product(self, product_type, keep=None):
        """MD-001: the product comes from the organization's products (asked through core); the one already stored may stay."""
        if unknown_product_types(self.db, self.org, [product_type], [keep] if keep else ()):
            raise QualityError("PRODUCT_TYPE_UNKNOWN", 400, product_type=product_type)

    def create(self, data) -> QualitySpecification:
        code = data.code.strip().upper()
        self._assert_product(data.product_type)
        if self.db.scalar(select(QualitySpecification.id).where(QualitySpecification.organization_id == self.org, QualitySpecification.code == code)):
            raise QualityError("SPECIFICATION_CODE_TAKEN", spec_code=code)
        spec = QualitySpecification(organization_id=self.org, code=code, revision=1, title=data.title, product_type=data.product_type,
                                    grade=data.grade, notes=data.notes, status=rules.DRAFT, created_by_user_id=self.tenant.user_id)
        self.db.add(spec)
        self.db.flush()
        self._write_lines(spec, data.lines)
        self.db.commit()
        log_activity(self.db, self.org, self.tenant.user_id, "quality_specification.created", "quality_specification", spec.id, f"{code} rev {spec.revision}")
        return spec

    def update(self, spec_id, data) -> QualitySpecification:
        spec = self._get(spec_id, lock=True)
        rules.assert_draft(spec.status)
        values = data.model_dump(exclude_unset=True)
        if values.get("product_type"):
            self._assert_product(values["product_type"], keep=spec.product_type)
        for field in ("title", "product_type", "grade", "notes"):
            if field in values:
                setattr(spec, field, values[field])
        if data.lines is not None:
            self._write_lines(spec, data.lines)
        self.db.commit()
        return spec

    def activate(self, spec_id) -> QualitySpecification:
        spec = self._get(spec_id, lock=True)
        count = self.db.scalar(select(func.count()).select_from(QualitySpecificationLine).where(QualitySpecificationLine.specification_id == spec.id))
        rules.assert_can_activate(spec.status, count)
        for current in self.db.scalars(select(QualitySpecification).where(
                QualitySpecification.organization_id == self.org, QualitySpecification.code == spec.code,
                QualitySpecification.status == rules.ACTIVE).with_for_update()):
            current.status = rules.SUPERSEDED
        self.db.flush()  # the revision in force steps aside before this one takes its place (one active per code)
        spec.status, spec.activated_at, spec.activated_by_user_id = rules.ACTIVE, utc_now(), self.tenant.user_id
        self.db.commit()
        log_activity(self.db, self.org, self.tenant.user_id, "quality_specification.activated", "quality_specification", spec.id, f"{spec.code} rev {spec.revision}")
        return spec

    def revise(self, spec_id) -> QualitySpecification:
        source = self._get(spec_id, lock=True)
        if source.status == rules.DRAFT:
            raise QualityError("SPECIFICATION_IS_DRAFT")
        if self.db.scalar(select(QualitySpecification.id).where(QualitySpecification.organization_id == self.org, QualitySpecification.code == source.code,
                                                                QualitySpecification.status == rules.DRAFT)):
            raise QualityError("SPECIFICATION_DRAFT_EXISTS", spec_code=source.code)
        latest = self.db.scalar(select(func.max(QualitySpecification.revision)).where(QualitySpecification.organization_id == self.org,
                                                                                      QualitySpecification.code == source.code))
        draft = QualitySpecification(organization_id=self.org, code=source.code, revision=latest + 1, title=source.title, product_type=source.product_type,
                                     grade=source.grade, notes=source.notes, status=rules.DRAFT, created_by_user_id=self.tenant.user_id)
        self.db.add(draft)
        self.db.flush()
        for line, _parameter in self.lines(source.id):
            self.db.add(QualitySpecificationLine(specification_id=draft.id, parameter_id=line.parameter_id, position=line.position,
                                                 **{f: getattr(line, f) for f in LINE_FIELDS}))
        self.db.commit()
        return draft

    def copy(self, spec_id, data):
        source = self._get(spec_id, lock=True)
        code = data.code.strip().upper()
        if self.db.scalar(select(QualitySpecification.id).where(QualitySpecification.organization_id == self.org, QualitySpecification.code == code)):
            raise QualityError("SPECIFICATION_CODE_TAKEN", 409, spec_code=code)
        product_type = data.product_type if data.product_type is not None else source.product_type
        self._assert_product(product_type, keep=source.product_type)
        draft = QualitySpecification(organization_id=self.org, code=code, revision=1, title=data.title,
            product_type=product_type, grade=data.grade if "grade" in data.model_fields_set else source.grade,
            notes=source.notes, status=rules.DRAFT, created_by_user_id=self.tenant.user_id)
        self.db.add(draft)
        try:
            self.db.flush()
            for line, _ in self.lines(source.id):
                self.db.add(QualitySpecificationLine(specification_id=draft.id, parameter_id=line.parameter_id,
                    position=line.position, **{field: getattr(line, field) for field in LINE_FIELDS}))
            self.db.flush()
            if not self.db.info.get('record_history_write'):
                get_registered_activity_logger().log_activity_strict(self.db, self.org, "quality_specification.copied",
                    "quality_specification", entity_id=draft.id, entity_name=draft.code, actor_id=self.tenant.user_id,
                    details={"source_id": str(source.id)})
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            if self.db.scalar(select(QualitySpecification.id).where(QualitySpecification.organization_id == self.org, QualitySpecification.code == code)):
                raise QualityError("SPECIFICATION_CODE_TAKEN", 409, spec_code=code) from exc
            raise
        except Exception:
            self.db.rollback()
            raise
        return draft
