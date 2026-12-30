"""The deterministic `fake` provider (AI-001 spec §4.2): the only adapter in AI-001, for tests and the evaluation.

In "valid" mode it derives correct claims from the payload by a fixed rule, so they always pass claims.verify. Each
reject mode returns that same output with one deliberate fault, one per reject reason of spec §8.3; "timeout" and
"error" raise. It sends nothing anywhere and keeps the last payload it received, so an isolation test can inspect it.
`on_call`, if given, runs at the start of each call: the concurrency tests hold calls there on a barrier (spec §9.7).
"""
import json
import threading
from collections.abc import Callable
from decimal import Decimal

from app.ai.domain import claims as C
from app.ai.domain import insight_types as T
from app.ai.domain.insight_types import has_activity
from app.ai.providers.base import Price, ProviderError, ProviderResult, ProviderTimeout

VALID = "valid"
TIMEOUT = "timeout"
ERROR = "error"
MODES = frozenset({VALID, TIMEOUT, ERROR, *C.REJECT_REASONS})


_two = C.claim_value  # the checker's own rounding (ROUND_HALF_UP), so a value ending in 5 agrees


def _claim(metric_key: str, value, unit: str, period: str = "current", ref: str | None = None) -> dict:
    return {"metric_key": metric_key, "period": period, "ref": ref, "value": value, "unit": unit}


def _unique_top(rows: list[dict], field: str):
    if not rows:
        return None
    top = max(Decimal(str(r[field])) for r in rows)
    winners = [r for r in rows if Decimal(str(r[field])) == top]
    return winners[0] if len(winners) == 1 else None


def valid_output(payload: dict) -> dict:
    """Correct claims for the payload, by a fixed rule (at most MAX_INSIGHTS insights)."""
    if not has_activity(payload):
        return {"insights": [{"type": T.NO_ACTIVITY, "claims": []}]}
    insights = []
    cards, loss = payload["cards"], payload.get("loss")
    for key, unit in (("produced", payload["unit"]), ("downtime_hours", "hours")):  # a trend for each card that has both,
        card = cards.get(key)                                                       # unless both are zero (nothing to say)
        if card and card["value"] is not None and card["previous"] is not None and (Decimal(card["value"]) or Decimal(card["previous"])):
            change = Decimal(card["value"]) - Decimal(card["previous"])
            insights.append({"type": T.TREND, "claims": [
                _claim(f"cards.{key}", _two(card["value"]), unit),
                _claim(f"cards.{key}", _two(card["previous"]), unit, "previous"),
                _claim(f"cards.{key}.direction", "up" if change > 0 else "down" if change < 0 else "flat", "direction"),
            ]})
    if loss and loss["total_loss_pct"] is not None:
        summary = [_claim("loss.total_loss_pct", _two(loss["total_loss_pct"]), "pct")]
        if loss["waste_pct"] is not None:
            summary.append(_claim("loss.waste_pct", _two(loss["waste_pct"]), "pct"))
        insights.append({"type": T.LOSS_SUMMARY, "claims": summary})
    if loss and loss["orders_missing_weights"]:
        insights.append({"type": T.COVERAGE_GAP, "claims": [_claim("loss.orders_missing_weights", str(loss["orders_missing_weights"]), "count")]})
    top = _unique_top(payload.get("orders_loss") or [], "total_loss_pct")
    if top:
        insights.append({"type": T.HIGHEST_LOSS_ORDER, "claims": [
            _claim("orders_loss.total_loss_pct", _two(top["total_loss_pct"]), "pct", ref=top["ref"])]})
    stop = _unique_top(payload.get("downtime_by_category") or [], "hours")
    if stop:
        insights.append({"type": T.TOP_DOWNTIME_CATEGORY, "claims": [
            _claim("downtime_by_category.hours", _two(stop["hours"]), "hours", ref=stop["category"])]})
    completed = cards.get("completed_orders")
    if completed and completed["value"] is not None:
        insights.append({"type": T.PERIOD_VALUE, "claims": [_claim("cards.completed_orders", _two(completed["value"]), "count")]})
    return {"insights": insights[:C.MAX_INSIGHTS]}


def _find(output: dict, insight_type: str) -> dict:
    found = next((i for i in output["insights"] if i["type"] == insight_type), None)
    if found is None:
        raise ValueError(f"the payload gives no {insight_type} insight to fault")
    return found


def faulty_output(payload: dict, reason: str, *, extra_text: str = "") -> dict:
    """The valid output with one fault that claims.verify must reject with `reason`."""
    output = valid_output(payload)
    if reason == C.SCHEMA_INVALID:
        output["insights"][0]["note"] = extra_text or "free text the schema does not allow"
    elif reason == C.METRIC_SWAP:
        claim = _find(output, T.LOSS_SUMMARY)["claims"][0]
        claim["metric_key"] = "loss.waste_pct"  # the total loss value named as operational waste
    elif reason == C.UNIT_MISMATCH:
        claim = output["insights"][0]["claims"][0]
        claim["unit"] = "kg" if claim["unit"] == "pct" else "pct"
    elif reason == C.PERIOD_SWAP:
        current, previous, _ = _find(output, T.TREND)["claims"]
        current["value"] = previous["value"]  # the previous period's figure claimed for this one
    elif reason == C.REF_SWAP:
        claim = _find(output, T.HIGHEST_LOSS_ORDER)["claims"][0]
        others = [r for r in payload["orders_loss"] if r["ref"] != claim["ref"] and _two(r["total_loss_pct"]) != claim["value"]]
        if others:
            claim["value"] = _two(others[0]["total_loss_pct"])  # another order's figure under this order's reference
        else:
            claim["ref"] = "Order 99"
    elif reason == C.VALUE_MISMATCH:
        output["insights"][0]["claims"][0]["value"] = "987654.32"
    elif reason == C.DIRECTION_MISMATCH:
        direction = _find(output, T.TREND)["claims"][2]
        direction["value"] = {"up": "down", "down": "up", "flat": "up"}[direction["value"]]
    elif reason == C.UNSUPPORTED_INFERENCE:
        rows = sorted(payload["orders_loss"] or [], key=lambda r: Decimal(r["total_loss_pct"]))
        if len(rows) < 2 or rows[0]["total_loss_pct"] == rows[-1]["total_loss_pct"]:
            raise ValueError("unsupported_inference needs two orders with different losses")
        output["insights"].append({"type": T.HIGHEST_LOSS_ORDER, "claims": [  # a true figure, but not the highest
            _claim("orders_loss.total_loss_pct", _two(rows[0]["total_loss_pct"]), "pct", ref=rows[0]["ref"])]})
    elif reason == C.FORBIDDEN_SECTION:
        hidden = next((key for key, metric in C.METRICS.items() if C.section_of(payload, metric.section) is None), None)
        if hidden is None:
            raise ValueError("forbidden_section needs a section the user may not read")
        output["insights"].insert(0, {"type": T.PERIOD_VALUE, "claims": [_claim(hidden, "1", C.METRICS[hidden].unit or "kg")]})
    else:
        raise ValueError(f"unknown reject reason {reason}")
    return output


class FakeProvider:
    name = "fake"
    input_margin = 64

    def __init__(self, mode: str = VALID, *, price: Price | None = None, message: str = "fake provider failure", extra_text: str = "",
                 on_call: Callable[[], None] | None = None):
        if mode not in MODES:
            raise ValueError(f"unknown fake mode {mode}")
        self.mode, self.price, self.message, self.extra_text, self.on_call = mode, price or Price(), message, extra_text, on_call
        self.calls = 0
        self.last_payload: dict | None = None
        self._lock = threading.Lock()

    def generate(self, *, prompt_version: str, payload: dict, max_output_tokens: int, timeout_s: float) -> ProviderResult:
        with self._lock:
            self.calls += 1
            self.last_payload = payload
        if self.on_call is not None:
            self.on_call()
        if self.mode == TIMEOUT:
            raise ProviderTimeout(self.message)
        if self.mode == ERROR:
            raise ProviderError(self.message)
        output = valid_output(payload) if self.mode == VALID else faulty_output(payload, self.mode, extra_text=self.extra_text)
        sent = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        returned = json.dumps(output, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return ProviderResult(output=output, model="fake-1", input_tokens=len(sent),
                              output_tokens=min(len(returned), max_output_tokens))
