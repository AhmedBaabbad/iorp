"""Shared pieces of the AI-001b tests: a tenant context, AI switched on for an organization, and its ledger rows."""
from decimal import Decimal

from app.ai.application import settings as ai_settings
from app.ai.domain import permissions as AP
from app.ai.infrastructure.models import AiUsageEvent
from app.ai.providers.base import Price
from app.core.tenancy import TenantContext
from tests.insights_world import ALL_READS

FULL = ALL_READS | {AP.GENERATE}
PRICED = Price(Decimal("0.000010"), Decimal("0.000030"))  # a non-zero price, so a reservation costs something


def tenant(org, user, permissions=FULL) -> TenantContext:
    return TenantContext(user_id=user.id, organization_id=org.id, permissions=frozenset(permissions))


def switch_on(db, org, user, cap=Decimal(0), enabled=True):
    return ai_settings.update(db, tenant(org, user, {AP.SETTINGS_MANAGE}), enabled=enabled, monthly_cost_cap=cap,
                              change_reason="switched for the test")


def events(db, org) -> list[AiUsageEvent]:
    db.expire_all()
    return db.query(AiUsageEvent).filter(AiUsageEvent.organization_id == org.id).order_by(AiUsageEvent.created_at).all()


def signed_in(client, db, org, *codes, name=None):
    """A user of `org` holding exactly `codes` through one role, signed in through the login route: their headers."""
    from uuid import uuid4

    from app.core.security import hash_password
    from app.foundation.domain.enums import UserStatus
    from app.foundation.infrastructure.models import Permission, Role, RolePermission, User, UserRole
    role = Role(organization_id=org.id, name=f"AI test {uuid4().hex[:6]}", code=f"r{uuid4().hex[:8]}")
    tag = uuid4().hex[:8]
    person = User(organization_id=org.id, full_name=name or f"AI User {tag}", email=f"ai-{tag}@example.com",
                  password_hash=hash_password("Secret12345!"), status=UserStatus.ACTIVE)
    db.add_all([role, person])
    db.flush()
    for code in codes:
        permission = db.query(Permission).filter_by(organization_id=org.id, code=code).first()
        if permission is None:
            module, resource, action = code.split(":")
            permission = Permission(organization_id=org.id, code=code, name=code, description=code, module_name=module,
                                    resource_name=resource, action_name=action)
            db.add(permission)
            db.flush()
        db.add(RolePermission(role_id=role.id, permission_id=permission.id, scope="organization"))
    db.add(UserRole(user_id=person.id, role_id=role.id))
    db.commit()
    response = client.post("/api/v1/auth/login", json={"email": person.email, "password": "Secret12345!"})
    assert response.status_code == 200, response.text
    return person, {"Authorization": f"Bearer {response.json()['access_token']}"}
