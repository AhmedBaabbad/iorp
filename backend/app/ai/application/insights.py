"""One production insights request, from the gates to the settled ledger row (AI-001 spec §2, §6).

The gates run in order and stop at the first refusal, each writing its ledger row (§6.1):
  1. IORP_AI_ENABLED (off: 404 ai_disabled and no row: the whole feature is off);
  2. ai:production_insights:generate and at least one of the four board reads, checked here, not in the route, so a
     `forbidden` row is written before anything is read or called;
  3. the organization switched on;
  4. the per-user rate limit, keyed (scope, user_id).
Then the snapshot through the core contract, the payload and its hash, the reservation of the most the request can
cost under the organization lock, one provider call (no retry), the claims check, and the settlement.

Never stored or logged: the payload, the filled prompt, the provider's output, the refs table and the order numbers,
or a provider exception's message or traceback. A provider failure is logged with its status and ledger id only.
The route (app/ai/api/routes.py) writes the text from local templates (render.py) with what `Outcome` carries.
"""
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.ai.application import budget
from app.ai.application.payload import build_payload, canonical_json, payload_sha256
from app.ai.application.prompts import production_insights_v1 as prompt
from app.ai.domain import claims
from app.ai.domain import permissions as P
from app.ai.domain import usage as U
from app.ai.infrastructure.models import AiOrganizationSettings, AiUsageEvent
from app.ai.providers.base import ModelProvider, ProviderTimeout
from app.ai.providers.registry import configured_provider
from app.core.config import settings as config
from app.core.dashboard import Period
from app.core.interfaces.production_insights import CONTRACT_VERSION, OrderRef, production_insights
from app.core.rate_limit import RateLimitExceeded, check_rate_limit_for
from app.core.tenancy import TenantContext
from app.core.utils import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class Outcome:
    """What one request ended with. `output`, `payload`, `refs` and `sections` are set only when it succeeded (for
    the local templates, in memory only); a refusal or failure carries its status and code and nothing else."""
    status: str
    http_status: int
    code: str | None
    event_id: UUID | None
    output: dict | None = None
    payload: dict | None = None
    refs: dict[str, OrderRef] | None = None
    sections: tuple[str, ...] | None = None

    def __repr__(self) -> str:  # never the payload, the output or the refs, even by accident in a log line
        return f"Outcome(status={self.status!r}, event_id={self.event_id})"


def _outcome(status: str, event_id: UUID | None, **success) -> Outcome:
    return Outcome(status, U.HTTP_CODES[status], U.error_code(status), event_id, **success)


def _allowed(tenant: TenantContext, code: str) -> bool:
    return tenant.is_organization_root or code in tenant.permissions


def _record(db: Session, row: dict, status: str) -> UUID:
    event = AiUsageEvent(**row, status=status, created_at=utc_now())
    try:
        db.add(event)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return event.id


def _enabled(db: Session, organization_id: UUID) -> bool:
    return bool(db.query(AiOrganizationSettings.enabled).filter(AiOrganizationSettings.organization_id == organization_id).scalar())


def reservation_cost(payload: dict, provider: ModelProvider) -> Decimal:
    """The most this request can cost (spec §6.3): the UTF-8 bytes of the filled prompt and the payload plus the
    adapter's margin (a token is at least one byte), and the output limit the adapter passes to the provider."""
    input_upper = len(prompt.fill().encode("utf-8")) + len(canonical_json(payload).encode("utf-8")) + provider.input_margin
    return budget.max_cost(input_upper, provider.price, config.ai_max_output_tokens)


def generate(db: Session, tenant: TenantContext, period: Period, language: str, *, provider: ModelProvider | None = None) -> Outcome:
    if not config.ai_enabled:
        return Outcome(U.DISABLED, U.HTTP_CODES[U.DISABLED], U.error_code(U.DISABLED), None)
    row = dict(organization_id=tenant.organization_id, user_id=tenant.user_id, feature=U.FEATURE, period_key=period,
               language=language, prompt_version=prompt.VERSION, contract_version=CONTRACT_VERSION)

    sections = [name for name, code in P.SECTION_READS.items() if _allowed(tenant, code)]
    if not _allowed(tenant, P.GENERATE) or not sections:
        return _outcome(U.FORBIDDEN, _record(db, row, U.FORBIDDEN))
    if not _enabled(db, tenant.organization_id):
        return _outcome(U.DISABLED, _record(db, row, U.DISABLED))
    try:
        check_rate_limit_for(U.RATE_LIMIT_SCOPE, str(tenant.user_id), limit=U.RATE_LIMIT_PER_HOUR, window_seconds=3600)
    except RateLimitExceeded:
        return _outcome(U.RATE_LIMITED, _record(db, row, U.RATE_LIMITED))

    provider = provider or configured_provider()
    result = production_insights().snapshot(db, tenant.organization_id, period, lambda code: _allowed(tenant, code))
    payload = build_payload(result.snapshot)
    row.update(sections=sections, orders_sent=len(payload["orders_loss"] or []), payload_sha256=payload_sha256(payload),
               provider=provider.name)
    cost = reservation_cost(payload, provider)
    reservation = budget.reserve(db, row, cost, timeout_seconds=config.ai_timeout_seconds)
    if reservation.status != U.PENDING:
        return _outcome(reservation.status, reservation.event_id)
    event_id = reservation.event_id

    started, answer, failed = time.monotonic(), None, None
    try:
        answer = provider.generate(prompt_version=prompt.VERSION, payload=payload,
                                   max_output_tokens=config.ai_max_output_tokens, timeout_s=config.ai_timeout_seconds)
    except ProviderTimeout:
        failed = U.PROVIDER_TIMEOUT
    except Exception:  # noqa: BLE001 - any adapter failure is a provider failure; its details never leave this block
        failed = U.PROVIDER_ERROR
    latency = _since(started)
    # N-03 (Codex, PR #59), deferred to the first real adapter: spec §6.1 charges a provider_error its actual cost when
    # the provider still reported tokens. `fake` reports none with an error, so a failure is always charged
    # provisionally here; that adapter's error type will carry the tokens and settle them as cost_actual.
    if failed is not None:  # outside the except block: nothing below can attach the exception to a log record
        logger.warning("ai provider call failed: status=%s event=%s", failed, event_id)
        settled = budget.settle(db, tenant.organization_id, event_id, failed, cost=None, latency_ms=latency)
        # Already settled as a stale reservation: the row stays reservation_expired at its provisional cost, and the
        # request answers as a timeout, exactly like a late success (spec §6.3).
        return _outcome(failed if settled else U.PROVIDER_TIMEOUT, event_id)

    verdict = claims.verify(answer.output, payload)
    if verdict.passed and not _refs_known(verdict.insights, result.refs):
        # Every "Order n" must map back to a real order (spec §5); one that does not drops the whole summary.
        verdict = claims.Verdict(False, claims.REF_SWAP)
    status = U.SUCCEEDED if verdict.passed else U.OUTPUT_REJECTED
    actual = budget.actual_cost(provider.price, answer.input_tokens, answer.output_tokens)
    if actual is not None and actual > cost:
        logger.warning("ai actual cost above its reservation: event=%s", event_id)
    settled = budget.settle(
        db, tenant.organization_id, event_id, status, cost=actual, latency_ms=latency, model=answer.model[:80],
        input_tokens=answer.input_tokens, output_tokens=answer.output_tokens, reject_reason=verdict.reject_reason,
        claims_check=U.CLAIMS_PASSED if verdict.passed else U.CLAIMS_FAILED,
    )
    if not settled:  # a later reservation settled it as stale meanwhile: the late result is not shown (spec §6.3)
        return _outcome(U.PROVIDER_TIMEOUT, event_id)
    if not verdict.passed:
        return _outcome(U.OUTPUT_REJECTED, event_id)
    return _outcome(U.SUCCEEDED, event_id, output={"insights": list(verdict.insights)}, payload=payload, refs=dict(result.refs),
                    sections=tuple(sections))


def _refs_known(insights, refs: dict[str, OrderRef]) -> bool:
    """Whether every order reference the claims name is in the refs table (the payload's own orders always are)."""
    named = {c["ref"] for i in insights for c in i["claims"] if c["metric_key"].startswith("orders_loss.")}
    return named <= set(refs)


def _since(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def usage_statement(organization_id: UUID) -> Select:
    """The organization's ledger, newest first, ending with the id so a page never repeats a row (ARCH-PAGE-001)."""
    return (select(AiUsageEvent).where(AiUsageEvent.organization_id == organization_id)
            .order_by(AiUsageEvent.created_at.desc(), AiUsageEvent.id.desc()))


def usage(db: Session, organization_id: UUID, *, limit: int = 50, offset: int = 0) -> list[AiUsageEvent]:
    """One slice of the organization's ledger, newest first (the usage screen reads it through usage_statement)."""
    return list(db.scalars(usage_statement(organization_id).limit(limit).offset(offset)))
