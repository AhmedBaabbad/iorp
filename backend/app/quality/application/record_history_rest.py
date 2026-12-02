"""Module-owned record policies and explicit transactional write boundaries (PR3)."""
from sqlalchemy import select
from app.core.interfaces.record_history import register_earlier_steps, register_record_history
from app.core.interfaces.record_history_tracking import register_model, instrument, parent_record
from app.quality.infrastructure.models import NCRAction, NonConformanceItem, NonConformanceReport, QualityCertificate, QualityCheck, QualityCheckMeasurement, QualityDefect, QualityRejection, QualitySpecification, QualitySpecificationLine, QualityTestParameter


def register_rest():
    register_record_history('quality_specification', 'quality:specifications:read', lambda db, tenant, identity, model=QualitySpecification: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualitySpecification, 'quality_specification')
    register_record_history('quality_test_parameter', 'quality:specifications:read', lambda db, tenant, identity, model=QualityTestParameter: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualityTestParameter, 'quality_test_parameter')
    register_record_history('quality_check', 'quality:quality_checks:read', lambda db, tenant, identity, model=QualityCheck: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualityCheck, 'quality_check')
    register_record_history('quality_defect', 'quality:quality_defects:read', lambda db, tenant, identity, model=QualityDefect: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualityDefect, 'quality_defect')
    register_record_history('quality_rejection', 'quality:rejections:read', lambda db, tenant, identity, model=QualityRejection: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualityRejection, 'quality_rejection')
    register_record_history('ncr', 'quality:ncr_reports:read', lambda db, tenant, identity, model=NonConformanceReport: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(NonConformanceReport, 'ncr')
    register_record_history('ncr_action', 'quality:ncr_actions:read', lambda db, tenant, identity, model=NCRAction: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(NCRAction, 'ncr_action')
    register_record_history('quality_certificate', 'quality:certificates:read', lambda db, tenant, identity, model=QualityCertificate: db.scalar(select(model.id).where(model.organization_id == tenant.organization_id, model.id == identity)) is not None)
    register_model(QualityCertificate, 'quality_certificate')
    for entity_type, kind, words in (('quality_check', 'check', 'quality.history.actions'), ('quality_certificate', 'certificate', 'quality.history.actions'),
                                     ('quality_rejection', 'rejection', 'quality.history.actions'), ('ncr', 'ncr', 'ncr.events')):
        register_earlier_steps(entity_type, lambda db, tenant, identity, kind=kind, words=words: _steps(db, tenant, kind, identity, words))
    register_model(QualitySpecificationLine, 'quality_specification', parent=lambda row, db: parent_record(db, row, QualitySpecification, 'specification_id'))
    register_model(QualityCheckMeasurement, 'quality_check', parent=lambda row, db: parent_record(db, row, QualityCheck, 'quality_check_id'))
    register_model(NonConformanceItem, 'ncr', parent=lambda row, db: parent_record(db, row, NonConformanceReport, 'non_conformance_report_id'))
    from app.quality.application.specification_service import SpecificationService
    instrument(SpecificationService, {'create': 'created', 'update': 'updated', 'activate': 'activated', 'revise': 'revised', 'copy': 'copied', 'create_parameter': 'updated', 'update_parameter': 'updated', 'add_standard_parameters': 'updated'})
    from app.quality.application.check_service import QualityCheckService
    instrument(QualityCheckService, {'create': 'created', 'update': 'updated', 'start': 'started', 'close': 'closed', 'cancel': 'cancelled'})
    from app.quality.application.measurement_service import MeasurementService
    instrument(MeasurementService, {'apply': 'updated', 'record': 'measured'})
    from app.quality.application.services import QualityDefectService
    instrument(QualityDefectService, {'create_quality_defect': 'created', 'create_quality_defects': 'created', 'update_quality_defect': 'updated'})
    from app.quality.application.rejection_service import QualityRejectionService
    instrument(QualityRejectionService, {'create': 'created', 'update': 'updated', 'decide': 'decided', 'execute': 'executed'})
    from app.quality.application.ncr_service import NCRService
    instrument(NCRService, {'create': 'created', 'update': 'updated', 'add_item': 'updated', 'update_item': 'updated', 'remove_item': 'updated', 'contain': 'contained', 'investigate': 'investigated', 'submit': 'submitted', 'verify': 'verified', 'review_effectiveness': 'updated', 'cancel': 'cancelled', 'add_action': 'updated', 'update_action': 'updated', 'complete_action': 'completed', 'cancel_action': 'cancelled'})
    from app.quality.application.certificate_service import CertificateService
    instrument(CertificateService, {'create': 'created', 'update': 'updated', 'issue': 'issued', 'revoke': 'revoked', 'replace': 'replaced'})
    from app.quality.application.incoming_inspection_service import IncomingInspectionService
    instrument(IncomingInspectionService, {'open': 'created', 'decide': 'decided'})


def _steps(db, tenant, kind, identity, words):
    """The quality status steps kept before the record history."""
    from app.quality.infrastructure.models import QualityStatusHistory as H
    rows = db.scalars(select(H).where(H.organization_id == tenant.organization_id, H.entity_type == kind, H.entity_id == identity))
    return [dict(at=e.created_at, label=f'{words}.{e.action}', actor_id=e.actor_user_id, reason=e.reason,
                 from_status=e.from_status, to_status=e.to_status) for e in rows]
