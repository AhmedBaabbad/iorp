from datetime import date
from sqlalchemy import event, select, func
import pytest


def test_governance_change_rolls_back_when_mandatory_audit_fails(db, test_org, test_user):
    from app.foundation.application.services import FoundationService
    from app.foundation.api.schemas import RoleCreateRequest
    from app.foundation.infrastructure.models import Role, TenantAuditEntry
    def fail(*args): raise RuntimeError('simulated audit outage')
    event.listen(TenantAuditEntry, 'before_insert', fail)
    try:
        with pytest.raises(RuntimeError, match='audit outage'):
            FoundationService(db).create_role_for_tenant(test_org.id, RoleCreateRequest(name='Must rollback', code='must_rollback'), test_user)
    finally:
        event.remove(TenantAuditEntry, 'before_insert', fail)
    assert db.scalar(select(func.count()).select_from(Role).where(Role.code == 'must_rollback')) == 0


@pytest.mark.parametrize('commit_succeeded', [False, True])
def test_file_compensation_preserves_committed_file_and_removes_uncommitted(db, test_org, test_user, tmp_path, monkeypatch, commit_succeeded):
    from app.shipping.application.attachment_service import AttachmentService
    from app.shipping.infrastructure.models import Shipment, ShippingAttachment
    from app.core.storage import LocalFileStorage
    from app.core.tenancy import TenantContext
    row = Shipment(organization_id=test_org.id, shipment_no='AUDIT', delivery_method='factory_delivery', status='dispatched',
                   shipment_date=date.today(), customer_name='Test', created_by_user_id=test_user.id)
    db.add(row); db.commit()
    service = AttachmentService(db, TenantContext(test_user.id, test_org.id), LocalFileStorage(str(tmp_path)))
    original_commit = db.commit
    def fail():
        if commit_succeeded: original_commit()
        raise RuntimeError('lost connection during commit')
    monkeypatch.setattr(db, 'commit', fail)
    with pytest.raises(RuntimeError):
        service.add_to_shipment(row.id, 'document', 'test.pdf', b'%PDF-synthetic-test\n%%EOF')
    assert len(list(tmp_path.rglob('*.pdf'))) == int(commit_succeeded)
    assert db.scalar(select(func.count()).select_from(ShippingAttachment)) == int(commit_succeeded)


def test_readiness_is_503_without_leaking_database_error(client, monkeypatch):
    def unavailable(): raise RuntimeError('sensitive-database-connection-details')
    monkeypatch.setattr('app.core.db.check_database_connection', unavailable)
    response = client.get('/health/ready')
    assert response.status_code == 503 and response.json() == {'status': 'not_ready'}
    assert client.get('/health').status_code == 200
    monkeypatch.setattr('app.core.db.check_database_connection', lambda: True)
    monkeypatch.setattr('app.core.migrations.schema_is_current', lambda: True)
    assert client.get('/health/ready').json() == {'status': 'ready'}


def test_readiness_refuses_a_database_whose_migrations_were_not_run(client, monkeypatch):
    """A new image on a database left behind (migrate step skipped) is not ready, and says why without revision ids."""
    monkeypatch.setattr('app.core.db.check_database_connection', lambda: True)
    monkeypatch.setattr('app.core.migrations.schema_is_current', lambda: False)
    response = client.get('/health/ready')
    assert response.status_code == 503 and response.json() == {'status': 'not_ready', 'reason': 'migrations_pending'}
    def broken(): raise RuntimeError('alembic_version unreadable')
    monkeypatch.setattr('app.core.migrations.schema_is_current', broken)
    assert client.get('/health/ready').status_code == 503
    assert client.get('/health').status_code == 200  # liveness stays independent of the schema


def test_schema_comparison_reads_the_code_heads_and_the_database_revision(monkeypatch, caplog):
    from contextlib import contextmanager
    from app.core import migrations
    heads = migrations.code_heads()
    assert len(heads) == 1 and all(heads)  # one linear history shipped with the code
    @contextmanager
    def connect():
        yield None
    monkeypatch.setattr('app.core.db.engine', type('E', (), {'connect': staticmethod(connect)}))
    monkeypatch.setattr(migrations, 'database_revisions', lambda connection: frozenset(heads))
    assert migrations.schema_is_current() is True
    monkeypatch.setattr(migrations, 'database_revisions', lambda connection: frozenset({'older_revision'}))
    with caplog.at_level('WARNING'):
        assert migrations.schema_is_current() is False
    assert 'older_revision' in caplog.text and 'migrate' in caplog.text
