"""Add an optional English name; existing Arabic names and snapshots remain intact."""
from alembic import op
import sqlalchemy as sa

revision = 'f6a1b2q0'
down_revision = 'f6a1b2p9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('foundation_users', sa.Column('full_name_en', sa.String(255), nullable=True))


def downgrade():
    op.drop_column('foundation_users', 'full_name_en')
