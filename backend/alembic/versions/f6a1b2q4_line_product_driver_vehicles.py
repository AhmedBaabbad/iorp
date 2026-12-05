"""SHIP-PR1b: a shipment line names a product and its specification; a driver has several vehicles.

The line's description stays (legacy lines and the printed snapshot). Each driver's current default vehicle becomes
its first linked vehicle.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = 'f6a1b2q4'
down_revision = 'f6a1b2q3'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('shipping_shipment_lines', sa.Column('product_type', sa.String(120), nullable=True))
    op.add_column('shipping_shipment_lines', sa.Column('spec_json', sa.JSON(), nullable=True))
    op.create_table(
        'shipping_driver_vehicles',
        sa.Column('organization_id', UUID(as_uuid=True), sa.ForeignKey('foundation_organizations.id'), nullable=False),
        sa.Column('driver_id', UUID(as_uuid=True), sa.ForeignKey('shipping_drivers.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('vehicle_id', UUID(as_uuid=True), sa.ForeignKey('shipping_vehicles.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_shipping_driver_vehicles_org', 'shipping_driver_vehicles', ['organization_id'])
    op.create_index('ix_shipping_driver_vehicles_vehicle', 'shipping_driver_vehicles', ['vehicle_id'])
    op.execute("""
        INSERT INTO shipping_driver_vehicles (organization_id, driver_id, vehicle_id)
        SELECT d.organization_id, d.id, d.default_vehicle_id FROM shipping_drivers d
        JOIN shipping_vehicles v ON v.id = d.default_vehicle_id AND v.organization_id = d.organization_id
        WHERE d.default_vehicle_id IS NOT NULL
    """)


def downgrade():
    op.drop_index('ix_shipping_driver_vehicles_vehicle', table_name='shipping_driver_vehicles')
    op.drop_index('ix_shipping_driver_vehicles_org', table_name='shipping_driver_vehicles')
    op.drop_table('shipping_driver_vehicles')
    op.drop_column('shipping_shipment_lines', 'spec_json')
    op.drop_column('shipping_shipment_lines', 'product_type')
