"""AI-001c (N-01, Codex on PR #59): the three ai:* permissions for every organization that already exists.

A new organization gets them with the rest of the catalog; one created before AI-001b had no rows, so its administrator
could not grant them from the roles screen. This adds the missing rows, and nothing else:
- no role receives them (AI-001 spec §7.1): the organization administrator holds everything already, and grants them
  to another role from the roles screen;
- it runs again safely: a row that exists is left as it is;
- every row it adds is recorded, so the downgrade removes exactly those. The downgrade refuses while any of them is
  granted to a role: that grant is an administrator's decision, and it is not dropped silently (as in ADR-010).
"""
from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision = "f6a1b2r0"
down_revision = "f6a1b2q9"
branch_labels = None
depends_on = None

# Frozen here (a migration never imports the application): app/ai/domain/permissions.py LABELS, at this revision.
CODES = {
    "ai:production_insights:generate": "Generate production insights",
    "ai:settings:manage": "Manage AI settings",
    "ai:usage:view": "View AI usage",
}
ADDED = "rbac_r0_added_permissions"


def _tables(bind, *names):
    meta = sa.MetaData()
    tables = [sa.Table(name, meta, autoload_with=bind) for name in names]
    for table in tables:
        for column in table.c:
            if column.name == "id" or column.name.endswith("_id"):
                column.type = sa.Uuid()
    return tables


def upgrade():
    bind = op.get_bind()
    if not sa.inspect(bind).has_table(ADDED):
        op.create_table(ADDED, sa.Column("id", sa.Uuid(), primary_key=True))
    orgs, permissions, added = _tables(bind, "foundation_organizations", "foundation_permissions", ADDED)
    now = datetime.now(timezone.utc)
    created = 0
    for org in bind.scalars(sa.select(orgs.c.id)):
        existing = set(bind.scalars(sa.select(permissions.c.code).where(permissions.c.organization_id == org,
                                                                         permissions.c.code.in_(list(CODES)))))
        for code, name in CODES.items():
            if code in existing:
                continue
            pid = uuid4()
            module, resource, action = code.split(":")
            bind.execute(permissions.insert().values(
                id=pid, organization_id=org, code=code, name=name, description=f"Allows the account to {name[0].lower()}{name[1:]}.",
                module_name=module, resource_name=resource, action_name=action, created_at=now, updated_at=now))
            bind.execute(added.insert().values(id=pid))
            created += 1
    print(f"ai: {created} permission(s) added; granted to no role")


def downgrade():
    bind = op.get_bind()
    permissions, grants, added = _tables(bind, "foundation_permissions", "foundation_role_permissions", ADDED)
    ids = sa.select(added.c.id)
    granted = bind.scalar(sa.select(sa.func.count()).select_from(grants).where(grants.c.permission_id.in_(ids)))
    if granted:
        raise RuntimeError(
            f"Refusing to downgrade f6a1b2r0: {granted} grant(s) of an ai:* permission it added exist. "
            "Remove those grants from the roles screen first; they are not dropped silently.")
    bind.execute(permissions.delete().where(permissions.c.id.in_(ids)))
    op.drop_table(ADDED)
