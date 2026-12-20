"""Shared pytest fixtures for the IORP backend test suite.

All tests use an isolated SQLite in-memory database — no running PostgreSQL
required.  Each test function receives a fresh database (function-scoped
engine + create_all), giving complete isolation between tests.
"""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

# Import all model modules so Base.metadata knows every table before create_all.
import app.commercial.infrastructure.models  # noqa: F401
import app.foundation.infrastructure.models  # noqa: F401
import app.production.infrastructure.models  # noqa: F401
import app.quality.infrastructure.models  # noqa: F401
import app.platform.infrastructure.models  # noqa: F401
import app.notifications.infrastructure.models  # noqa: F401
from app.core.db import Base
from app.core.rate_limit import _attempts as _rate_limit_attempts
from app.core.security import hash_password
from app.dependencies import get_db
from app.foundation.domain.enums import OrganizationStatus, UserStatus
from app.foundation.infrastructure.models import Organization, User
from app.main import app
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles


# SQLite gives a column typed "UUID" numeric affinity: an id whose hex is all digits and one "e" (e.g. "1234e567...")
# would be stored as a number and read back as a float, failing now and then ("'float' object has no attribute
# 'replace'"). As text (CHAR has text affinity) every id is kept exactly; PostgreSQL has a real UUID type.
@compiles(PG_UUID, "sqlite")
def _uuid_as_text_on_sqlite(type_, compiler, **kw):
    return "CHAR(32)"


# ── Database / session ────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Rate-limit counters are process-global; clear them so one test's login
    attempts can't exhaust another test's quota."""
    _rate_limit_attempts.clear()
    yield


def pytest_configure(config):
    config.addinivalue_line("markers", "real_email: the test exercises EmailService.send_email itself (SMTP mocked by the test)")


@pytest.fixture(autouse=True)
def mailbox(monkeypatch, request):
    """No test sends real e-mail: every message lands here as {address: the link token in it (or None)}.
    A test may still replace send_email itself (e.g. to make delivery fail)."""
    box: dict[str, str | None] = {}
    if request.node.get_closest_marker("real_email"):
        return box

    def send(self, to_email, subject, html_body, text_body=None):
        found = re.search(r"token=([A-Za-z0-9_\-]+)", text_body or html_body)
        box[to_email] = found.group(1) if found else None
        return True
    monkeypatch.setattr("app.core.email.service.EmailService.send_email", send)
    return box


@pytest.fixture
def activate(client, mailbox):
    """SEC-003: completes a new account's activation link, as its owner would, choosing `password`."""
    def _activate(email: str, password: str, platform: bool = False):
        path = "/api/v1/platform/auth/reset-password" if platform else "/api/v1/auth/reset-password"
        r = client.post(path, json={"token": mailbox[email], "new_password": password, "new_password_confirmation": password})
        assert r.status_code in (200, 204), r.text
    return _activate


@pytest.fixture
def db():
    """Fresh SQLite in-memory database for a single test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


# ── FastAPI test client ───────────────────────────────────────────────────────

@pytest.fixture
def client(db):
    """TestClient wired to the in-memory test database via DI override."""
    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


# ── Seed helpers ──────────────────────────────────────────────────────────────

@pytest.fixture
def test_org(db):
    """One active organization, committed to the test DB."""
    org = Organization(
        name="Test Org",
        code="test-org",
        status=OrganizationStatus.ACTIVE,
        timezone="UTC",
    )
    db.add(org)
    db.commit()
    db.refresh(org)
    return org


@pytest.fixture
def test_user(db, test_org):
    """One active user in test_org, password is 'Test1234!'."""
    user = User(
        organization_id=test_org.id,
        full_name="Test User",
        email="test@example.com",
        password_hash=hash_password("Test1234!"),
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def auth_headers(client, test_user):
    """Bearer headers for test_user, obtained via the login endpoint."""
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "Test1234!"},
    )
    assert resp.status_code == 200, f"Login failed during fixture setup: {resp.json()}"
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ── Two organizations (shared isolation fixture) ──────────────────────────────

@pytest.fixture
def isolated_tenants(client, db):
    """Two active organizations, A and B, each with an admin role holding every permission, a user, a customer, a
    follow-up, a worker, a work center and a quality check; user A is signed in ("headers"). Shared by every
    two-organization isolation test (tests/test_tenant_isolation.py, tests/security/, tests/test_batch1_isolation.py)."""
    from app.commercial.domain.enums import FollowUpPriority, FollowUpStatus
    from app.commercial.infrastructure.models import Customer, FollowUp
    from app.foundation.domain.permission_catalog import PERMISSIONS
    from app.foundation.infrastructure.models import Permission, Role, RolePermission, UserRole
    from app.production.domain.enums import WorkCenterStatus, WorkCenterType
    from app.production.infrastructure.models import WorkCenter
    from app.quality.domain.enums import QualityCheckType
    from app.quality.infrastructure.models import QualityCheck
    from app.workforce.domain.enums import EmploymentType, WorkerType, WorkforceMemberStatus
    from app.workforce.infrastructure.models import WorkforceMember
    from datetime import datetime, timezone
    org_a = Organization(name="Organization A", code="ORG-A", status=OrganizationStatus.ACTIVE, timezone="UTC")
    org_b = Organization(name="Organization B", code="ORG-B", status=OrganizationStatus.ACTIVE, timezone="UTC")
    db.add_all([org_a, org_b])
    db.flush()
    user_a = User(organization_id=org_a.id, full_name="User A", email="tenant-a@example.com", password_hash=hash_password("Test1234!"), status=UserStatus.ACTIVE)
    user_b = User(organization_id=org_b.id, full_name="User B", email="tenant-b@example.com", password_hash=hash_password("Test1234!"), status=UserStatus.ACTIVE)
    role_a = Role(organization_id=org_a.id, name="Admin A", code="admin")
    role_b = Role(organization_id=org_b.id, name="Admin B", code="admin")
    db.add_all([user_a, user_b, role_a, role_b])
    db.flush()
    for item in PERMISSIONS:
        permission_a = Permission(organization_id=org_a.id, **item)
        permission_b = Permission(organization_id=org_b.id, **item)
        db.add_all([permission_a, permission_b])
        db.flush()
        db.add_all([RolePermission(role_id=role_a.id, permission_id=permission_a.id), RolePermission(role_id=role_b.id, permission_id=permission_b.id)])
    db.add_all([UserRole(user_id=user_a.id, role_id=role_a.id), UserRole(user_id=user_b.id, role_id=role_b.id)])
    customer_a = Customer(organization_id=org_a.id, customer_code="CUST-A", name="Customer A", created_by_user_id=user_a.id, sales_owner_user_id=user_a.id)
    customer_b = Customer(organization_id=org_b.id, customer_code="CUST-B", name="Customer B", created_by_user_id=user_b.id, sales_owner_user_id=user_b.id)
    db.add_all([customer_a, customer_b])
    db.flush()
    follow_a = FollowUp(customer_id=customer_a.id, assigned_user_id=user_a.id, created_by_user_id=user_a.id, due_date=datetime(2030, 1, 1, tzinfo=timezone.utc), priority=FollowUpPriority.MEDIUM, status=FollowUpStatus.PENDING, reason="A")
    follow_b = FollowUp(customer_id=customer_b.id, assigned_user_id=user_b.id, created_by_user_id=user_b.id, due_date=datetime(2030, 1, 1, tzinfo=timezone.utc), priority=FollowUpPriority.MEDIUM, status=FollowUpStatus.PENDING, reason="B")
    member_a = WorkforceMember(organization_id=org_a.id, employee_code="EMP-A", full_name="Worker A", worker_type=WorkerType.OPERATOR, employment_type=EmploymentType.EMPLOYEE, status=WorkforceMemberStatus.ACTIVE)
    member_b = WorkforceMember(organization_id=org_b.id, employee_code="EMP-B", full_name="Worker B", worker_type=WorkerType.OPERATOR, employment_type=EmploymentType.EMPLOYEE, status=WorkforceMemberStatus.ACTIVE)
    work_center_a = WorkCenter(organization_id=org_a.id, code="WC-A", name="Work Center A", center_type=WorkCenterType.EXTRUSION, status=WorkCenterStatus.ACTIVE)
    work_center_b = WorkCenter(organization_id=org_b.id, code="WC-B", name="Work Center B", center_type=WorkCenterType.EXTRUSION, status=WorkCenterStatus.ACTIVE)
    quality_check_a = QualityCheck(organization_id=org_a.id, inspection_code="QI-A-0001", check_datetime=datetime(2030, 1, 1, tzinfo=timezone.utc), check_type=QualityCheckType.IN_PROCESS_INSPECTION, qty_inspected=10, qty_accepted=10, qty_rejected=0, checked_by_user_id=user_a.id)
    quality_check_b = QualityCheck(organization_id=org_b.id, inspection_code="QI-B-0001", check_datetime=datetime(2030, 1, 1, tzinfo=timezone.utc), check_type=QualityCheckType.IN_PROCESS_INSPECTION, qty_inspected=10, qty_accepted=10, qty_rejected=0, checked_by_user_id=user_b.id)
    db.add_all([follow_a, follow_b, member_a, member_b, work_center_a, work_center_b, quality_check_a, quality_check_b])
    db.commit()
    login = client.post("/api/v1/auth/login", json={"email": user_a.email, "password": "Test1234!"})
    return {
        "org_a": org_a, "org_b": org_b, "user_a": user_a, "user_b": user_b,
        "role_a": role_a, "role_b": role_b, "customer_a": customer_a, "customer_b": customer_b,
        "follow_a": follow_a, "follow_b": follow_b, "member_a": member_a, "member_b": member_b,
        "work_center_a": work_center_a, "work_center_b": work_center_b,
        "quality_check_a": quality_check_a, "quality_check_b": quality_check_b,
        "headers": {"Authorization": f"Bearer {login.json()['access_token']}"},
    }
