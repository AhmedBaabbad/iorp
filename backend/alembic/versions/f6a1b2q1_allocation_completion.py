"""An order item confirmed as finished: when and by whom (final; the allocation stays active)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'f6a1b2q1'
down_revision = 'f6a1b2q0'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('production_allocations', sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('production_allocations', sa.Column('completed_by_user_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key('fk_allocation_completed_by', 'production_allocations', 'foundation_users',
                          ['completed_by_user_id'], ['id'], ondelete='SET NULL')


def downgrade():
    op.drop_constraint('fk_allocation_completed_by', 'production_allocations', type_='foreignkey')
    op.drop_column('production_allocations', 'completed_by_user_id')
    op.drop_column('production_allocations', 'completed_at')
