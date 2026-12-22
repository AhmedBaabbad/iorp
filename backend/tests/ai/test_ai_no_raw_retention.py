"""AI-001 spec §9.8: nothing raw is kept, in the ledger or the logs, in each of the five scenarios.

Shared data: a unique canary in the order numbers (it reaches the refs table only), distinctive synthetic figures in
the payload (a planned weight of 913.57 kg), and CANARY-PROMPT written into the prompt template. Each scenario checks
the canaries really available in it: the success output is schema-valid (no free text, so no CANARY-OUT; its raw JSON
is the canary), the schema rejection carries CANARY-OUT in an extra field, the provider error and the timeout raise
CANARY-EXC (the error with the payload in its message), and the cap refusal builds the payload and the filled prompt but
calls nothing. Searched: every column of every ledger row, every log record at DEBUG (message, exc_info, stack_info),
and the service's answer in the four failing scenarios (it stands in for the response body until the AI-001c route).
"""
import json
import logging
import traceback
from dataclasses import asdict
from decimal import Decimal
from uuid import uuid4

import pytest

from app.ai.application import insights
from app.ai.application.payload import build_payload, payload_sha256
from app.ai.application.prompts import production_insights_v1 as prompt
from app.ai.domain import claims as C
from app.ai.domain import usage as U
from app.ai.infrastructure.models import AiUsageEvent
from app.ai.providers.base import ProviderError
from app.ai.providers.fake import TIMEOUT, VALID, FakeProvider, valid_output
from app.core.interfaces.production_insights import production_insights
from tests.ai.ai_world import PRICED, switch_on, tenant
from tests.insights_world import build_floor, can

WEIGHT = Decimal("913.57")


class PayloadInError(FakeProvider):
    """A provider error whose message carries CANARY-EXC and the whole payload."""
    def generate(self, *, payload, **kwargs):
        self.calls += 1
        raise ProviderError(f"{self.message} {json.dumps(payload)}")


def _scenarios(exc):
    return {
        "succeeded": (lambda: FakeProvider(VALID, price=PRICED), Decimal(100), U.SUCCEEDED),
        "schema_invalid": (lambda: FakeProvider(C.SCHEMA_INVALID, price=PRICED, extra_text="CANARY-OUT free text"), Decimal(100), U.OUTPUT_REJECTED),
        "provider_error": (lambda: PayloadInError(price=PRICED, message=exc), Decimal(100), U.PROVIDER_ERROR),
        "provider_timeout": (lambda: FakeProvider(TIMEOUT, price=PRICED, message=exc), Decimal(100), U.PROVIDER_TIMEOUT),
        "cost_cap_reached": (lambda: FakeProvider(VALID, price=PRICED), Decimal(0), U.COST_CAP_REACHED),
    }


def _logged(caplog) -> str:
    parts = []
    for record in caplog.records:
        parts.append(record.getMessage())
        if record.exc_info:
            parts.append("".join(traceback.format_exception(*record.exc_info)))
        parts += [record.exc_text or "", record.stack_info or ""]
    return "\n".join(parts)


@pytest.mark.parametrize("scenario", ["succeeded", "schema_invalid", "provider_error", "provider_timeout", "cost_cap_reached"])
def test_nothing_raw_is_kept_in_the_ledger_or_the_logs(db, test_org, test_user, ai_on, monkeypatch, caplog, scenario):
    floor = build_floor(db, test_org, test_user, weight=WEIGHT)
    prompt_canary, exc_canary = f"CANARY-PROMPT-{uuid4().hex[:12]}", f"CANARY-EXC-{uuid4().hex[:12]}"
    monkeypatch.setattr(prompt, "TEMPLATE", prompt.TEMPLATE + f"\n{prompt_canary}\n")
    make, cap, status = _scenarios(exc_canary)[scenario]
    switch_on(db, test_org, test_user, cap=cap)
    payload = build_payload(production_insights().snapshot(db, test_org.id, "3m", can()).snapshot)
    distinctive = (payload["loss"]["planned_kg"], payload["orders_loss"][0]["total_loss_pct"])
    assert distinctive == ("1413.570", "8.76")  # 913.57 + 500 kg, and 80 kg lost of 913.57: present in the payload
    order_ids = {floor.heavy.id, floor.light.id}

    caplog.set_level(logging.DEBUG)
    provider = make()
    outcome = insights.generate(db, tenant(test_org, test_user), "3m", "ar", provider=provider)
    assert outcome.status == status
    assert provider.calls == (0 if status == U.COST_CAP_REACHED else 1)

    absent = [json.dumps(payload), json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
              *distinctive, prompt_canary, floor.canary, *(str(i) for i in order_ids), *(i.hex for i in order_ids)]
    if status in (U.SUCCEEDED, U.OUTPUT_REJECTED):
        absent.append(json.dumps(valid_output(payload)))
    if scenario == "schema_invalid":
        absent.append("CANARY-OUT")
    if status in (U.PROVIDER_ERROR, U.PROVIDER_TIMEOUT):
        absent += [exc_canary, "Traceback", "ProviderError", "ProviderTimeout"]

    [row] = db.query(AiUsageEvent).filter(AiUsageEvent.organization_id == test_org.id).all()
    stored = " | ".join(str(getattr(row, column.name)) for column in AiUsageEvent.__table__.columns)
    logged = _logged(caplog)
    places = {"ledger": stored, "logs": logged}
    if status != U.SUCCEEDED:
        places["answer"] = repr(outcome) + str(asdict(outcome))
        assert (outcome.output, outcome.payload, outcome.refs) == (None, None, None)
    for where, text in places.items():
        found = [canary for canary in absent if canary and canary in text]
        assert not found, (where, found)
    assert not [r for r in caplog.records if r.exc_info or r.stack_info]

    # Only the hash is kept, and it proves what was built.
    assert row.payload_sha256 == payload_sha256(payload)
    if status in (U.PROVIDER_ERROR, U.PROVIDER_TIMEOUT):
        assert f"status={status} event={row.id}" in logged  # the failure is logged, by status and ledger id only
    if status == U.SUCCEEDED:  # intended: the figures and the order numbers reach the user's own answer, in memory
        assert {ref.number for ref in outcome.refs.values()} == {floor.heavy.production_order_number, floor.light.production_order_number}
