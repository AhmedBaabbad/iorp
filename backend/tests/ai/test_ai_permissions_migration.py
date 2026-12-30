"""N-01 (Codex, PR #59): an organization created before AI-001b gets the three ai:* permission rows from their own
migration (f6a1b2r0), so its administrator can grant them from the roles screen. The migration grants them to no role,
runs again safely, and its downgrade removes only the rows it added, refusing while one of them is granted.

On SQLite by default (each test has its own database); with RUN_POSTGRES_TESTS=1 the round trip also runs on
PostgreSQL in a disposable schema, picked up by CI's postgres step."""
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.ai.domain import permissions as AP
from app.foundation.infrastructure.models import Organization, Permission, Role, RolePermission
from tests.ai.ai_world import signed_in

ROLES_SCREEN = ("foundation:role_permissions:write", "foundation:roles:read", "foundation:permissions:read")


def _migration():
    path = Path(__file__).parents[2] / "alembic/versions/f6a1b2r0_ai_permissions.py"
    spec = importlib.util.spec_from_file_location("ai_permissions_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(db, action):
    connection = db.connection()
    with Operations.context(MigrationContext.configure(connection)):
        result = action()
    db.commit()
    return result


def _ai_rows(db, org_id):
    db.expire_all()
    return {p.code: p.id for p in db.query(Permission).filter(Permission.organization_id == org_id, Permission.code.like("ai:%"))}


def test_the_migration_follows_the_ai_governance_head_and_matches_the_catalog():
    migration = _migration()
    assert (migration.revision, migration.down_revision) == ("f6a1b2r0", "f6a1b2q9")
    assert set(migration.CODES) == set(AP.ALL)
    assert migration.CODES == {code: en for code, (en, _ar) in AP.LABELS.items()}


def test_existing_organizations_get_the_missing_rows_once_and_no_role_receives_them(db, test_org):
    migration = _migration()
    older = Organization(name="Older Org", code="older-org", status="active", timezone="UTC")
    db.add(older)
    db.flush()
    kept = Permission(organization_id=older.id, code=AP.USAGE_VIEW, name="kept as it was", description="kept", module_name="ai",
                      resource_name="usage", action_name="view")
    admin = Role(organization_id=test_org.id, name="Organization administrator", code="organization_admin", is_system=True)
    db.add_all([kept, admin])
    db.commit()
    grants_before = db.query(RolePermission).count()

    _run(db, migration.upgrade)
    assert set(_ai_rows(db, test_org.id)) == set(AP.ALL) and set(_ai_rows(db, older.id)) == set(AP.ALL)
    assert _ai_rows(db, older.id)[AP.USAGE_VIEW] == kept.id and db.get(Permission, kept.id).name == "kept as it was"
    assert db.query(RolePermission).count() == grants_before  # granted to no role, not even the administrator's
    rows = _ai_rows(db, test_org.id)

    _run(db, migration.upgrade)  # again: nothing new
    assert _ai_rows(db, test_org.id) == rows and db.query(Permission).filter(Permission.code.like("ai:%")).count() == 6

    _run(db, migration.downgrade)  # removes exactly what it added: the row that existed before stays
    assert _ai_rows(db, test_org.id) == {} and _ai_rows(db, older.id) == {AP.USAGE_VIEW: kept.id}


def test_the_administrator_grants_them_from_the_roles_screen_and_the_downgrade_keeps_that_grant(client, db, test_org):
    migration = _migration()
    _, headers = signed_in(client, db, test_org, *ROLES_SCREEN)
    planners = Role(organization_id=test_org.id, name="Planners", code="planners")
    db.add(planners)
    db.commit()
    grant = {"permission_code": AP.GENERATE}
    assert client.post(f"/api/v1/admin/roles/{planners.id}/permissions", json=grant, headers=headers).status_code == 404  # no row yet

    _run(db, migration.upgrade)
    listed = client.get("/api/v1/admin/permissions", headers=headers).json()
    ai = next(group for group in listed["modules"] if group["module"] == "ai")
    assert {p["code"] for p in ai["permissions"]} == set(AP.ALL)
    assert (ai["module_name_en"], ai["module_name_ar"]) == ("Artificial intelligence", "الذكاء الاصطناعي")
    response = client.post(f"/api/v1/admin/roles/{planners.id}/permissions", json=grant, headers=headers)
    assert response.status_code == 201, response.text
    granted = {p["code"] for group in response.json()["permissions"] for p in group["permissions"]}
    assert AP.GENERATE in granted

    with pytest.raises(RuntimeError, match="1 grant"):
        _run(db, migration.downgrade)
    db.rollback()
    assert set(_ai_rows(db, test_org.id)) == set(AP.ALL)  # the refusal changed nothing


@pytest.mark.skipif(os.environ.get("RUN_POSTGRES_TESTS") != "1", reason="Isolated PostgreSQL opt-in")
def test_the_round_trip_on_postgresql():
    from app.core.db import Base, engine
    from app.main import app  # noqa: F401  registers every table
    migration = _migration()
    schema = "test_ai_perm_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(sa.text(f'CREATE SCHEMA "{schema}"'))
    isolated = sa.create_engine(engine.url, connect_args={"options": f"-csearch_path={schema}"})

    def step(action):
        with isolated.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            return action(connection)
    try:
        Base.metadata.create_all(isolated)
        org = uuid4()
        step(lambda c: c.execute(sa.text("INSERT INTO foundation_organizations(id,name,code,status,timezone,default_locale,created_at,"
                                         "updated_at) VALUES (:id,'Perm test','AI-PERM','active','UTC','ar',now(),now())"), dict(id=org)))
        count = sa.text("SELECT count(*) FROM foundation_permissions WHERE organization_id = :org AND code LIKE 'ai:%'")
        step(lambda c: migration.upgrade())
        step(lambda c: migration.upgrade())
        assert step(lambda c: c.execute(count, dict(org=org)).scalar()) == 3
        assert step(lambda c: c.execute(sa.text("SELECT count(*) FROM foundation_role_permissions")).scalar()) == 0
        step(lambda c: migration.downgrade())
        assert step(lambda c: c.execute(count, dict(org=org)).scalar()) == 0
        step(lambda c: migration.upgrade())  # the last leg of upgrade -> downgrade -> upgrade (Codex N-02 on PR #62)
        assert step(lambda c: c.execute(count, dict(org=org)).scalar()) == 3
        assert step(lambda c: c.execute(sa.text("SELECT count(*) FROM foundation_role_permissions")).scalar()) == 0
    finally:
        isolated.dispose()
        with engine.begin() as connection:
            connection.execute(sa.text(f'DROP SCHEMA "{schema}" CASCADE'))
