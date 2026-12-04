"""SHIP-PR1: a customer contact gains a second phone and notes (e.g. receiving hours); a site gains access notes."""
from alembic import op
import sqlalchemy as sa

revision = 'f6a1b2q3'
down_revision = 'f6a1b2q2'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('commercial_customer_contacts', sa.Column('secondary_phone', sa.String(30), nullable=True))
    op.add_column('commercial_customer_contacts', sa.Column('notes', sa.Text(), nullable=True))
    op.add_column('commercial_customer_sites', sa.Column('notes', sa.Text(), nullable=True))


def downgrade():
    op.drop_column('commercial_customer_sites', 'notes')
    op.drop_column('commercial_customer_contacts', 'notes')
    op.drop_column('commercial_customer_contacts', 'secondary_phone')
