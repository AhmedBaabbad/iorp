"""Add truck departures, delivery stops and attempt membership."""
from datetime import datetime, timezone
from uuid import uuid4

import sqlalchemy as sa
from alembic import op


revision = "f6a1b2q6"
down_revision = "f6a1b2q5"
branch_labels = None
depends_on = None
TRIP_GRANTS = {
    "read": ("shipments:read", "Read Trips"),
    "manage": ("shipments:update", "Manage Trips"),
    "dispatch": ("shipments:dispatch", "Dispatch Trips"),
    "complete": ("shipments:close", "Complete Trips"),
}


def seed_permissions():
    db = op.get_bind()
    metadata = sa.MetaData()
    orgs, permissions, roles, grants = (sa.Table(name, metadata, autoload_with=db) for name in (
        "foundation_organizations", "foundation_permissions", "foundation_roles", "foundation_role_permissions",
    ))
    now = datetime.now(timezone.utc)
    for org_id in db.scalars(sa.select(orgs.c.id)).all():
        for action, (source, label) in TRIP_GRANTS.items():
            code = f"shipping:trips:{action}"
            permission_id = db.scalar(sa.select(permissions.c.id).where(permissions.c.organization_id == org_id,
                                                                       permissions.c.code == code))
            if permission_id is None:
                permission_id = uuid4()
                db.execute(permissions.insert().values(id=permission_id, organization_id=org_id, code=code,
                    name=label, description=label, module_name="shipping", resource_name="trips", action_name=action,
                    created_at=now, updated_at=now))
            matching = db.execute(sa.select(roles.c.id, grants.c.scope).join(grants, grants.c.role_id == roles.c.id)
                .join(permissions, permissions.c.id == grants.c.permission_id)
                .where(roles.c.organization_id == org_id, roles.c.is_system.is_(True), permissions.c.code == f"shipping:{source}")).all()
            for role_id, scope in matching:
                if not db.scalar(sa.select(grants.c.id).where(grants.c.role_id == role_id, grants.c.permission_id == permission_id)):
                    db.execute(grants.insert().values(id=uuid4(), role_id=role_id, permission_id=permission_id, scope=scope))


def upgrade():
    op.create_table(
        "shipping_trips",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False),
        sa.Column("trip_no", sa.String(40), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("trip_date", sa.Date(), nullable=False),
        *(sa.Column(name, sa.Uuid()) for name in ("driver_id", "vehicle_id", "carrier_id")),
        *(sa.Column(name, sa.String(size)) for name, size in (
            ("driver_name", 200), ("driver_phone", 30), ("driver_id_no", 40), ("driver_affiliation", 16),
            ("vehicle_plate", 40), ("vehicle_type", 80), ("carrier_name", 200), ("tracking_no", 80),
        )),
        sa.Column("notes", sa.Text()),
        sa.Column("gate_weight_kg", sa.Numeric(14, 3)),
        sa.Column("departed_at", sa.DateTime(timezone=True)),
        sa.Column("departed_by_user_id", sa.Uuid(), sa.ForeignKey("foundation_users.id")),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_reason", sa.Text()),
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("foundation_users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "trip_no", name="uq_shipping_trips_org_no"),
        sa.CheckConstraint("status IN ('planning','departed','completed','cancelled')", name="ck_shipping_trips_status"),
        sa.CheckConstraint("mode IN ('factory_delivery','carrier','customer_pickup')", name="ck_shipping_trips_mode"),
    )
    op.create_index("ix_shipping_trips_org_date", "shipping_trips", ["organization_id", "trip_date"])
    op.create_table(
        "shipping_trip_stops",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("shipping_trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Uuid()),
        sa.Column("customer_name", sa.String(255), nullable=False),
        sa.UniqueConstraint("trip_id", "sequence", name="uq_shipping_trip_stops_sequence"),
    )
    op.create_table(
        "shipping_trip_notes",
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("shipping_trips.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("shipment_id", sa.Uuid(), sa.ForeignKey("shipping_shipments.id"), primary_key=True),
        sa.Column("stop_id", sa.Uuid(), sa.ForeignKey("shipping_trip_stops.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True)),
    )
    op.create_index("uq_shipping_trip_notes_active_attempt", "shipping_trip_notes", ["shipment_id", "attempt"],
                    unique=True, postgresql_where=sa.text("released_at IS NULL"))
    op.create_index("ix_shipping_trip_notes_stop", "shipping_trip_notes", ["stop_id"])
    op.create_table(
        "shipping_trip_counters",
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
    )
    op.create_table(
        "shipping_trip_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("trip_id", sa.Uuid(), sa.ForeignKey("shipping_trips.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("foundation_users.id"), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shipping_trip_events_trip_time", "shipping_trip_events", ["trip_id", "created_at"])
    op.add_column("shipping_shipments", sa.Column("trip_id", sa.Uuid()))
    op.create_foreign_key("fk_shipping_shipments_trip_id", "shipping_shipments", "shipping_trips", ["trip_id"], ["id"])
    op.create_index("ix_shipping_shipments_trip_id", "shipping_shipments", ["trip_id"])
    op.alter_column("shipping_shipments", "delivery_method", existing_type=sa.String(20), nullable=True)
    for name in ("packaging_weight_kg", "other_weight_kg"):
        op.add_column("shipping_shipments", sa.Column(name, sa.Numeric(14, 3)))
    op.alter_column("shipping_shipment_lines", "unit_net_weight", existing_type=sa.Numeric(14, 3), type_=sa.Numeric(17, 6))
    op.add_column("shipping_shipment_lines", sa.Column("unit_weight_from_order", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("masterdata_product_properties", sa.Column("is_unit_weight", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_check_constraint("ck_product_property_unit_weight", "masterdata_product_properties",
                               "NOT is_unit_weight OR (kind = 'number' AND unit IS NOT NULL AND unit IN ('kg','g','ton','t'))")
    op.create_index("uq_masterdata_product_unit_weight", "masterdata_product_properties", ["product_id"],
                    unique=True, postgresql_where=sa.text("is_unit_weight"))
    seed_permissions()


def downgrade():
    db = op.get_bind()
    metadata = sa.MetaData()
    permissions = sa.Table("foundation_permissions", metadata, autoload_with=db)
    grants = sa.Table("foundation_role_permissions", metadata, autoload_with=db)
    matching = permissions.c.code.in_([f"shipping:trips:{action}" for action in TRIP_GRANTS])
    db.execute(grants.delete().where(grants.c.permission_id.in_(sa.select(permissions.c.id).where(matching))))
    db.execute(permissions.delete().where(matching))
    op.execute(sa.text("""
        UPDATE shipping_shipments AS s
        SET delivery_method = COALESCE(
            (SELECT CASE t.mode WHEN 'customer_pickup' THEN 'pickup' ELSE t.mode END FROM shipping_trips AS t WHERE t.id = s.trip_id),
            'factory_delivery'
        )
        WHERE s.delivery_method IS NULL
    """))
    op.alter_column("shipping_shipments", "delivery_method", existing_type=sa.String(20), nullable=False)
    op.drop_index("uq_masterdata_product_unit_weight", table_name="masterdata_product_properties")
    op.drop_constraint("ck_product_property_unit_weight", "masterdata_product_properties", type_="check")
    op.drop_column("masterdata_product_properties", "is_unit_weight")
    op.drop_column("shipping_shipment_lines", "unit_weight_from_order")
    op.alter_column("shipping_shipment_lines", "unit_net_weight", existing_type=sa.Numeric(17, 6), type_=sa.Numeric(14, 3))
    for name in ("packaging_weight_kg", "other_weight_kg"):
        op.drop_column("shipping_shipments", name)
    op.drop_index("ix_shipping_shipments_trip_id", table_name="shipping_shipments")
    op.drop_constraint("fk_shipping_shipments_trip_id", "shipping_shipments", type_="foreignkey")
    op.drop_column("shipping_shipments", "trip_id")
    for table in ("shipping_trip_events", "shipping_trip_counters", "shipping_trip_notes", "shipping_trip_stops", "shipping_trips"):
        op.drop_table(table)
