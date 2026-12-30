"""AI routes (AI-001 spec §4.3). The organization always comes from the tenant context, never from the request.

  POST /ai/production-insights  generate a draft. The service checks ai:production_insights:generate and at least one of
                                the four board reads itself, so a `forbidden` ledger row is written before anything is
                                read or called; the route only declares the codes (permission_checked_in_handler).
  GET  /ai/settings             the organization's switch and monthly cost cap, and what this month has committed.
  PUT  /ai/settings             change them, with a reason. A cap below this month's commitments is a validation error.
  GET  /ai/usage                the organization's ledger, page by page.

A refusal answers its status and fixed code from the ledger table (§6.1), {"detail": {"code": "ai_..."}}; the screen
shows the AR/EN message of that code. Nothing the provider returned, and no internal error detail, reaches a response.
"""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.ai.application import budget, insights, render
from app.ai.application import settings as ai_settings
from app.ai.application.prompts import production_insights_v1 as prompt
from app.ai.domain import permissions as P
from app.ai.domain import usage as U
from app.core.config import settings as config
from app.core.dashboard import Period
from app.core.interfaces.user_directory import directory
from app.core.pagination import PageParams, page_of, page_params, paginate
from app.core.request_language import current_lang
from app.core.utils import utc_now
from app.dependencies import CurrentUserContext, get_current_user, get_db, permission_checked_in_handler, require_permission

ORGANIZATION_FIELD = "organization_id"


def refuse_organization_in_query(request: Request) -> None:
    """An organization named in the query is refused like one in a body: the same 422 FastAPI answers for a field a
    schema forbids, before any service runs, so no ledger row is written (§6.1). The organization is the session's."""
    if ORGANIZATION_FIELD in request.query_params:
        raise RequestValidationError([{"type": "extra_forbidden", "loc": ("query", ORGANIZATION_FIELD),
                                       "msg": "Extra inputs are not permitted", "input": None}])


router = APIRouter(prefix="/ai", tags=["ai"], dependencies=[Depends(refuse_organization_in_query)])

DRAFT = "draft"
CAP_BELOW_COMMITMENTS = "ai_cap_below_commitments"
SETTINGS_INVALID = "ai_settings_invalid"
REASON_MAX = 500


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an organization_id, or anything else, is refused, never read
    period: Period
    language: Literal["ar", "en"]


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    monthly_cost_cap: Decimal = Field(ge=0, le=ai_settings.MAX_CAP, max_digits=12, decimal_places=6)
    change_reason: str = Field(min_length=1, max_length=REASON_MAX)


def _money(value: Decimal | None) -> str | None:
    return None if value is None else format(Decimal(value).quantize(Decimal("0.000001")), "f")


@router.post("/production-insights",
             dependencies=[Depends(permission_checked_in_handler(P.GENERATE, *P.SECTION_READS.values()))])
def generate(body: GenerateRequest, current: CurrentUserContext = Depends(get_current_user), db: Session = Depends(get_db)):
    """A draft summary of the period, written from local templates in the requested language. Not stored."""
    outcome = insights.generate(db, current.tenant, body.period, body.language)
    if outcome.status != U.SUCCEEDED:
        raise HTTPException(outcome.http_status, detail={"code": outcome.code})
    return draft(outcome, body.language)


def draft(outcome: insights.Outcome, language: str) -> dict:
    """The 200 answer (spec §4.3) of a request that succeeded: the text from the local templates, the orders it names
    with their links, what the summary covers. The evaluation (tests/ai/test_ai_evaluation.py) reads the same."""
    payload = outcome.payload
    written = render.render(outcome.output["insights"], payload, outcome.refs, language)
    loss = payload["loss"]
    return {
        "status": DRAFT,
        "language": language,
        "period": payload["period"],
        "text": written.text,
        "references": [{"ref": r.ref, "order_number": r.order_number, "href": r.href} for r in written.references],
        "coverage": {"sections": list(outcome.sections), "orders_missing_weights": None if loss is None else loss["orders_missing_weights"]},
        "prompt_version": prompt.VERSION,
        "contract_version": payload["contract_version"],
        "generated_at": utc_now().isoformat(),
    }


def _settings_view(db: Session, current: CurrentUserContext) -> dict:
    organization_id = current.tenant.organization_id
    found = ai_settings.read(db, organization_id)
    reserved, spent = budget.totals(db, organization_id, budget.month_start(utc_now()))
    names = directory().names(db, organization_id, [found.changed_by] if found.changed_by else [], current_lang())
    return {
        "enabled": found.enabled,
        "monthly_cost_cap": _money(found.monthly_cost_cap),
        "currency": config.ai_cost_currency or None,
        "month": {"spent": _money(spent), "reserved": _money(reserved)},
        "changed_by": str(found.changed_by) if found.changed_by else None,
        "changed_by_name": names.get(found.changed_by) if found.changed_by else None,
        "changed_at": found.changed_at.isoformat() if found.changed_at else None,
        "change_reason": found.change_reason,
        "feature_enabled": config.ai_enabled,
        "provider": config.ai_provider,
    }


@router.get("/settings")
def read_settings(current: CurrentUserContext = Depends(require_permission(P.SETTINGS_MANAGE)), db: Session = Depends(get_db)):
    return _settings_view(db, current)


@router.put("/settings")
def update_settings(body: SettingsUpdate, current: CurrentUserContext = Depends(require_permission(P.SETTINGS_MANAGE)),
                    db: Session = Depends(get_db)):
    try:
        ai_settings.update(db, current.tenant, enabled=body.enabled, monthly_cost_cap=body.monthly_cost_cap,
                           change_reason=body.change_reason)
    except ai_settings.CapBelowCommitments as exc:
        raise HTTPException(422, detail={"code": CAP_BELOW_COMMITMENTS, "committed": _money(exc.committed)}) from exc
    except ValueError as exc:  # a blank reason after trimming; the schema already bounds the cap
        raise HTTPException(422, detail={"code": SETTINGS_INVALID}) from exc
    return _settings_view(db, current)


@router.get("/usage")
def usage(params: PageParams = Depends(page_params), current: CurrentUserContext = Depends(require_permission(P.USAGE_VIEW)),
          db: Session = Depends(get_db)):
    """The organization's ledger, newest first: one row per generation attempt, refusals included."""
    organization_id = current.tenant.organization_id
    rows, total = paginate(db, insights.usage_statement(organization_id), params)
    names = directory().names(db, organization_id, {row.user_id for row in rows}, current_lang())
    items = [{
        "id": str(row.id),
        "created_at": row.created_at.isoformat(),
        "user_id": str(row.user_id),
        "user_name": names.get(row.user_id),
        "status": row.status,
        "reject_reason": row.reject_reason,
        "period_key": row.period_key,
        "language": row.language,
        "provider": row.provider,
        "model": row.model,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "reserved_cost": _money(row.reserved_cost),
        "cost_actual": _money(row.cost_actual),
        "cost_provisional": _money(row.cost_provisional),
        "latency_ms": row.latency_ms,
    } for row in rows]
    return page_of(items, total, params)
