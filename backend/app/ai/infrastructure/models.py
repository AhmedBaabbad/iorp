"""AI tables (AI-001 spec §6.2, §7.2); the ai module is their only writer and every name carries the ai_ prefix.

ai_organization_settings: one row per organization that has ever been switched on; no row means disabled. Its row is
also the lock every budget transition takes first (spec §6.3).
ai_usage_events: one row per generation attempt after authentication, rejections and failures included. It never
holds the payload, the filled prompt, the provider's output, the refs table or the order numbers, or exception details.
"""
from datetime import datetime
from decimal import Decimal
import uuid

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.ai.domain.claims import REJECT_REASONS
from app.ai.domain.usage import CLAIMS_FAILED, CLAIMS_PASSED, FEATURE, LANGUAGES, USAGE_STATUSES
from app.core.db import Base
from app.core.utils import TZDateTime, utc_now

COST = Numeric(12, 6)


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class AiOrganizationSettings(Base):
    __tablename__ = "ai_organization_settings"
    __table_args__ = (CheckConstraint("monthly_cost_cap >= 0", name="ck_ai_settings_cap"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("foundation_organizations.id"), nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    monthly_cost_cap: Mapped[Decimal] = mapped_column(COST, nullable=False)
    changed_by: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, default=utc_now)
    change_reason: Mapped[str] = mapped_column(Text, nullable=False)


class AiUsageEvent(Base):
    __tablename__ = "ai_usage_events"
    __table_args__ = (
        CheckConstraint(_in("status", USAGE_STATUSES), name="ck_ai_usage_status"),
        CheckConstraint(_in("feature", (FEATURE,)), name="ck_ai_usage_feature"),
        CheckConstraint(_in("language", LANGUAGES), name="ck_ai_usage_language"),
        CheckConstraint(f"reject_reason IS NULL OR {_in('reject_reason', REJECT_REASONS)}", name="ck_ai_usage_reject_reason"),
        CheckConstraint(f"claims_check IS NULL OR {_in('claims_check', (CLAIMS_PASSED, CLAIMS_FAILED))}", name="ck_ai_usage_claims_check"),
        Index("ix_ai_usage_org_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("foundation_organizations.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    feature: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    reject_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    period_key: Mapped[str] = mapped_column(String(10), nullable=False)
    language: Mapped[str] = mapped_column(String(5), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(40), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(10), nullable=False)
    sections: Mapped[list | None] = mapped_column(JSON, nullable=True)
    orders_sent: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reserved_cost: Mapped[Decimal | None] = mapped_column(COST, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_actual: Mapped[Decimal | None] = mapped_column(COST, nullable=True)
    cost_provisional: Mapped[Decimal | None] = mapped_column(COST, nullable=True)
    cost_corrected_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    claims_check: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime, nullable=False, default=utc_now)
    settled_at: Mapped[datetime | None] = mapped_column(TZDateTime, nullable=True)
