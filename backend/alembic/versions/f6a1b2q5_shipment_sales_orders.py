"""Link shipment lines to sales orders and persist fulfilment decisions."""
from datetime import datetime, timezone
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "f6a1b2q5"
down_revision = "f6a1b2q4"
branch_labels = None
depends_on = None
PERMISSIONS = {
    "shipping:policies:manage": ("policies", "manage", "Manage Shipping Policies"),
    "shipping:fulfilment:override": ("fulfilment", "override", "Override Shipping Fulfilment"),
}


def upgrade():
    op.add_column("shipping_shipments", sa.Column("note_type", sa.String(16), nullable=False, server_default="sale"))
    op.add_column("shipping_shipments", sa.Column("predates_order_link", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE shipping_shipments SET predates_order_link = true")
    for name in ("order_item_id", "order_id"):
        op.add_column("shipping_shipment_lines", sa.Column(name, sa.Uuid()))
    op.add_column("shipping_shipment_lines", sa.Column("order_no", sa.String(64)))
    op.create_index("ix_shipping_lines_order_item", "shipping_shipment_lines", ["order_item_id"])
    op.create_index("ix_shipping_lines_order", "shipping_shipment_lines", ["order_id"])
    op.create_table(
        "shipping_policies",
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), primary_key=True),
        sa.Column("require_sales_order", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("over_tolerance_pct", sa.Numeric(5, 2), nullable=False, server_default="5"),
        sa.Column("under_tolerance_pct", sa.Numeric(5, 2), nullable=False, server_default="5"),
        sa.Column("over_action", sa.String(8), nullable=False, server_default="warn"),
        sa.Column("allow_quick_order", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by_user_id", sa.Uuid(), sa.ForeignKey("foundation_users.id"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "shipping_fulfilment_overrides",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False),
        sa.Column("shipment_line_id", sa.Uuid(), sa.ForeignKey("shipping_shipment_lines.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity_over", sa.Numeric(21, 6), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("foundation_users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shipping_overrides_line", "shipping_fulfilment_overrides", ["organization_id", "shipment_line_id"])
    op.create_table(
        "shipping_order_item_closures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("closed_by", sa.Uuid(), sa.ForeignKey("foundation_users.id"), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reopened_by", sa.Uuid(), sa.ForeignKey("foundation_users.id")),
        sa.Column("reopened_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_shipping_closures_item", "shipping_order_item_closures", ["organization_id", "order_item_id"])
    bind = op.get_bind()
    metadata = sa.MetaData()
    organizations = sa.Table("foundation_organizations", metadata, autoload_with=bind)
    permissions = sa.Table("foundation_permissions", metadata, autoload_with=bind)
    now = datetime.now(timezone.utc)
    for org_id in bind.scalars(sa.select(organizations.c.id)).all():
        for code, (resource, action, label) in PERMISSIONS.items():
            if bind.scalar(sa.select(permissions.c.id).where(permissions.c.organization_id == org_id, permissions.c.code == code)):
                continue
            bind.execute(permissions.insert().values(id=uuid4(), organization_id=org_id, code=code, name=label,
                description=label, module_name="shipping", resource_name=resource, action_name=action, created_at=now, updated_at=now))


def downgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    permissions = sa.Table("foundation_permissions", metadata, autoload_with=bind)
    grants = sa.Table("foundation_role_permissions", metadata, autoload_with=bind)
    ids = sa.select(permissions.c.id).where(permissions.c.code.in_(PERMISSIONS))
    bind.execute(grants.delete().where(grants.c.permission_id.in_(ids)))
    bind.execute(permissions.delete().where(permissions.c.code.in_(PERMISSIONS)))
    op.drop_table("shipping_order_item_closures")
    op.drop_table("shipping_fulfilment_overrides")
    op.drop_table("shipping_policies")
    op.drop_index("ix_shipping_lines_order", table_name="shipping_shipment_lines")
    op.drop_index("ix_shipping_lines_order_item", table_name="shipping_shipment_lines")
    for name in ("order_no", "order_id", "order_item_id"):
        op.drop_column("shipping_shipment_lines", name)
    op.drop_column("shipping_shipments", "predates_order_link")
    op.drop_column("shipping_shipments", "note_type")
