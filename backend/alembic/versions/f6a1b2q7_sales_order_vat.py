"""Record VAT on sales orders: the rate only, the amounts are computed from the lines.

Orders made from a quotation take that quotation's rate; the others stay null ("VAT not set") until edited as drafts.
"""
import sqlalchemy as sa
from alembic import op


revision = "f6a1b2q7"
down_revision = "f6a1b2q6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("commercial_orders", sa.Column("tax_rate", sa.Numeric(5, 2), nullable=True))
    op.execute("""
        UPDATE commercial_orders
           SET tax_rate = (SELECT q.tax_rate FROM commercial_quotes q
                            WHERE q.id = commercial_orders.quote_id AND q.organization_id = commercial_orders.organization_id)
         WHERE quote_id IS NOT NULL
    """)


def downgrade():
    op.drop_column("commercial_orders", "tax_rate")
