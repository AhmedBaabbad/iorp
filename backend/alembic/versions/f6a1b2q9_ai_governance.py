"""AI-001b: the AI organization settings and the usage ledger (AI-001 spec §6.2, §7.2, §11).

Adds only two tables:
- ai_organization_settings: AI switched on or off per organization (no row = off), its monthly cost cap, and who
  changed it, when and why. Its row is the lock every budget transition takes first.
- ai_usage_events: one row per generation attempt, with its status, the payload's hash, tokens and costs. Never the
  payload, the prompt, the provider's output, the order numbers or exception details.

The downgrade refuses while the usage ledger has rows (ADR-010 pattern): the log of what was sent and what it cost is
evidence, and it is never dropped silently. Archive it first, then downgrade.
"""
import sqlalchemy as sa
from alembic import op

revision = "f6a1b2q9"
down_revision = "f6a1b2q8"
branch_labels = None
depends_on = None

STATUSES = ("succeeded", "disabled", "forbidden", "rate_limited", "cost_cap_reached", "provider_timeout", "provider_error",
            "output_rejected", "pending", "reservation_expired")
REJECT_REASONS = ("schema_invalid", "forbidden_section", "metric_swap", "unit_mismatch", "period_swap", "ref_swap",
                  "value_mismatch", "direction_mismatch", "unsupported_inference")
COST = sa.Numeric(12, 6)


def _in(column, values):
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade():
    op.create_table(
        "ai_organization_settings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("monthly_cost_cap", COST, nullable=False),
        sa.Column("changed_by", sa.Uuid(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=False),
        sa.CheckConstraint("monthly_cost_cap >= 0", name="ck_ai_settings_cap"),
    )
    op.create_table(
        "ai_usage_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("foundation_organizations.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("feature", sa.String(40), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("reject_reason", sa.String(40), nullable=True),
        sa.Column("period_key", sa.String(10), nullable=False),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("prompt_version", sa.String(40), nullable=False),
        sa.Column("contract_version", sa.String(10), nullable=False),
        sa.Column("sections", sa.JSON(), nullable=True),
        sa.Column("orders_sent", sa.Integer(), nullable=True),
        sa.Column("payload_sha256", sa.String(64), nullable=True),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("model", sa.String(80), nullable=True),
        sa.Column("reserved_cost", COST, nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_actual", COST, nullable=True),
        sa.Column("cost_provisional", COST, nullable=True),
        sa.Column("cost_corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("claims_check", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in("status", STATUSES), name="ck_ai_usage_status"),
        sa.CheckConstraint(_in("feature", ("production_insights",)), name="ck_ai_usage_feature"),
        sa.CheckConstraint(_in("language", ("ar", "en")), name="ck_ai_usage_language"),
        sa.CheckConstraint(f"reject_reason IS NULL OR {_in('reject_reason', REJECT_REASONS)}", name="ck_ai_usage_reject_reason"),
        sa.CheckConstraint(f"claims_check IS NULL OR {_in('claims_check', ('passed', 'failed'))}", name="ck_ai_usage_claims_check"),
    )
    op.create_index("ix_ai_usage_org_created", "ai_usage_events", ["organization_id", "created_at"])


def downgrade():
    rows = op.get_bind().scalar(sa.text("SELECT count(*) FROM ai_usage_events"))
    if rows:
        raise RuntimeError(f"ai_usage_events holds {rows} rows: archive the AI usage log before downgrading; "
                           "it is never dropped silently (AI-001 spec §11)")
    op.drop_index("ix_ai_usage_org_created", table_name="ai_usage_events")
    op.drop_table("ai_usage_events")
    op.drop_table("ai_organization_settings")
