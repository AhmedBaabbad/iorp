"""Store optional organization and item core weights in kilograms."""
import sqlalchemy as sa
from alembic import op

revision = "f6a1b2q8"
down_revision = "f6a1b2q7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("masterdata_settings", sa.Column("default_core_weight_kg", sa.Numeric(10, 4), nullable=True))
    op.add_column("production_order_items", sa.Column("core_weight_kg", sa.Numeric(10, 4), nullable=True))


def downgrade():
    op.drop_column("production_order_items", "core_weight_kg")
    op.drop_column("masterdata_settings", "default_core_weight_kg")
