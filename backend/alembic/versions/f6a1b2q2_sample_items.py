"""Samples hold items; each item has its own outcome and the sample a final outcome worked out from them (SAMPLES-002).

Every existing sample becomes a sample with one item (line 1) carrying its product, specification, quantity and unit.
The item takes the sample's own id, so what already points at the sample as "the inspected/complained item" (quality
checks, complaint lines) stays valid as an item reference.

The old hand-chosen decision is kept as the item's result: when it says accepted/rejected and the latest evaluation
does not already say so, one evaluation carrying it over is added (dated no earlier than the latest evaluation), so the
item's outcome still follows its latest evaluation.

Downgrade puts line 1 back on the sample; extra items and the partially-accepted outcome cannot be expressed in the
old shape (the pre-migration backup holds them).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'f6a1b2q2'
down_revision = 'f6a1b2q1'
branch_labels = None
depends_on = None

ITEM_OUTCOMES = ('pending', 'accepted', 'rejected', 'needs_modification', 'revised', 'cancelled')
FINAL_OUTCOMES = ('pending', 'accepted', 'partially_accepted', 'rejected', 'cancelled')
CARRIED = 'نُقل من القرار التجاري السابق / Carried over from the previous commercial decision'

LATEST = """
    SELECT DISTINCT ON (sample_id) sample_id, result_status::text AS result, evaluation_date
    FROM commercial_sample_evaluations ORDER BY sample_id, evaluation_date DESC, created_at DESC
"""


def upgrade():
    item_outcome = postgresql.ENUM(*ITEM_OUTCOMES, name='sample_item_outcome')
    final_outcome = postgresql.ENUM(*FINAL_OUTCOMES, name='sample_final_outcome')
    item_outcome.create(op.get_bind(), checkfirst=True)
    final_outcome.create(op.get_bind(), checkfirst=True)

    op.create_table(
        'commercial_sample_items',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('sample_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('commercial_samples.id', ondelete='CASCADE'), nullable=False),
        sa.Column('line_no', sa.Integer(), nullable=False),
        sa.Column('product_type', sa.String(120), nullable=False),
        sa.Column('requested_spec_json', sa.JSON(), nullable=True),
        sa.Column('quantity', sa.Numeric(14, 2), nullable=True),
        sa.Column('unit', sa.String(32), nullable=True),
        sa.Column('revises_item_id', postgresql.UUID(as_uuid=True),
                  sa.ForeignKey('commercial_sample_items.id', ondelete='SET NULL'), nullable=True),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('outcome', postgresql.ENUM(*ITEM_OUTCOMES, name='sample_item_outcome', create_type=False), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('sample_id', 'line_no', name='uq_commercial_sample_items_line'),
    )
    op.create_index('ix_commercial_sample_items_sample_id', 'commercial_sample_items', ['sample_id'])

    # 1. The hand-chosen decision becomes the item's latest result when no evaluation says so already.
    op.execute(sa.text(f"""
        INSERT INTO commercial_sample_evaluations
            (id, sample_id, evaluation_date, result_status, comments, next_action, evaluated_by_user_id, created_at)
        SELECT gen_random_uuid(), s.id, GREATEST(s.updated_at, COALESCE(l.evaluation_date, s.updated_at)),
               s.sample_decision::text::sample_evaluation_result_status, :carried,
               (CASE WHEN s.sample_decision::text = 'accepted' THEN 'proceed_to_quote' ELSE 'close_request' END)::sample_evaluation_next_action,
               s.created_by_user_id, now()
        FROM commercial_samples s LEFT JOIN ({LATEST}) l ON l.sample_id = s.id
        WHERE s.sample_decision::text IN ('accepted', 'rejected') AND (l.result IS NULL OR l.result <> s.sample_decision::text)
    """).bindparams(carried=CARRIED))

    # 2. Each sample becomes a sample with one item, under the sample's own id.
    op.execute(sa.text(f"""
        INSERT INTO commercial_sample_items (id, sample_id, line_no, product_type, requested_spec_json, quantity, unit, outcome, created_at)
        SELECT s.id, s.id, 1, s.product_type, s.requested_spec_json, s.requested_sample_quantity, s.unit,
               (CASE WHEN s.status::text = 'cancelled' THEN 'cancelled' ELSE COALESCE(l.result, 'pending') END)::sample_item_outcome,
               s.created_at
        FROM commercial_samples s LEFT JOIN ({LATEST}) l ON l.sample_id = s.id
    """))

    # 3. Evaluations judge an item.
    op.add_column('commercial_sample_evaluations', sa.Column('sample_item_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.execute('UPDATE commercial_sample_evaluations SET sample_item_id = sample_id')
    op.alter_column('commercial_sample_evaluations', 'sample_item_id', nullable=False)
    op.create_foreign_key('fk_sample_evaluations_item', 'commercial_sample_evaluations', 'commercial_sample_items',
                          ['sample_item_id'], ['id'], ondelete='CASCADE')
    op.create_index('ix_commercial_sample_evaluations_sample_item_id', 'commercial_sample_evaluations', ['sample_item_id'])

    # 4. The sample's final outcome, from its single item.
    op.add_column('commercial_samples', sa.Column('final_outcome', postgresql.ENUM(*FINAL_OUTCOMES, name='sample_final_outcome', create_type=False),
                                                  nullable=False, server_default='pending'))
    op.execute("""
        UPDATE commercial_samples s SET final_outcome = (CASE i.outcome::text
            WHEN 'cancelled' THEN 'cancelled' WHEN 'accepted' THEN 'accepted' WHEN 'rejected' THEN 'rejected' ELSE 'pending' END
        )::sample_final_outcome
        FROM commercial_sample_items i WHERE i.sample_id = s.id
    """)
    op.alter_column('commercial_samples', 'final_outcome', server_default=None)
    op.create_index('ix_commercial_samples_final_outcome', 'commercial_samples', ['final_outcome'])

    # 5. A sample inspection names the item it inspects (plain UUID like sample_id: quality keeps no FK into sales).
    op.add_column('quality_checks', sa.Column('sample_item_id', postgresql.UUID(as_uuid=True), nullable=True))
    op.execute('UPDATE quality_checks SET sample_item_id = sample_id WHERE sample_id IS NOT NULL')
    op.create_index('ix_quality_checks_sample_item_id', 'quality_checks', ['sample_item_id'])

    # 6. What moved to the items leaves the sample.
    for column in ('product_type', 'requested_spec_json', 'requested_sample_quantity', 'unit', 'sample_decision'):
        op.drop_column('commercial_samples', column)
    op.execute('DROP TYPE IF EXISTS sampledecision_enum')


def downgrade():
    decision = postgresql.ENUM('pending', 'accepted', 'rejected', name='sampledecision_enum')
    decision.create(op.get_bind(), checkfirst=True)
    op.add_column('commercial_samples', sa.Column('product_type', sa.String(120), nullable=True))
    op.add_column('commercial_samples', sa.Column('requested_spec_json', sa.JSON(), nullable=True))
    op.add_column('commercial_samples', sa.Column('requested_sample_quantity', sa.Numeric(14, 2), nullable=True))
    op.add_column('commercial_samples', sa.Column('unit', sa.String(32), nullable=True))
    op.add_column('commercial_samples', sa.Column('sample_decision', postgresql.ENUM(name='sampledecision_enum', create_type=False), nullable=True))
    op.execute("""
        UPDATE commercial_samples s SET product_type = i.product_type, requested_spec_json = i.requested_spec_json,
               requested_sample_quantity = i.quantity, unit = i.unit,
               sample_decision = (CASE s.final_outcome::text WHEN 'accepted' THEN 'accepted' WHEN 'rejected' THEN 'rejected'
                                  ELSE 'pending' END)::sampledecision_enum
        FROM (SELECT DISTINCT ON (sample_id) * FROM commercial_sample_items ORDER BY sample_id, line_no) i
        WHERE i.sample_id = s.id
    """)
    op.execute("UPDATE commercial_samples SET product_type = '' WHERE product_type IS NULL")
    op.alter_column('commercial_samples', 'product_type', nullable=False)

    op.drop_index('ix_quality_checks_sample_item_id', table_name='quality_checks')
    op.drop_column('quality_checks', 'sample_item_id')
    op.drop_index('ix_commercial_samples_final_outcome', table_name='commercial_samples')
    op.drop_column('commercial_samples', 'final_outcome')
    op.drop_index('ix_commercial_sample_evaluations_sample_item_id', table_name='commercial_sample_evaluations')
    op.drop_constraint('fk_sample_evaluations_item', 'commercial_sample_evaluations', type_='foreignkey')
    op.drop_column('commercial_sample_evaluations', 'sample_item_id')
    op.drop_index('ix_commercial_sample_items_sample_id', table_name='commercial_sample_items')
    op.drop_table('commercial_sample_items')
    op.execute('DROP TYPE IF EXISTS sample_final_outcome')
    op.execute('DROP TYPE IF EXISTS sample_item_outcome')
