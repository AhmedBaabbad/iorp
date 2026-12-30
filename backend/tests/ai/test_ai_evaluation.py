"""The AI-001 evaluation with the `fake` adapter (docs/ai/evaluations/AI-001-evaluation-plan.md; AC-10).

Every behaviour case E01–E12 runs in Arabic and in English (24 runs) through the whole pipeline: the core contract on
a synthetic floor, the gates, the reservation, the adapter, the claims check, the settlement, and the 200 answer the
route builds (app.ai.api.routes.draft). Every rejection case R01–R09 runs the adapter's fault mode through the same
pipeline. The expected payload of every case is kept in tests/ai/evaluation/ (dates replaced by offsets), so a change
of the contract never passes silently; IORP_EVAL_WRITE=1 rewrites them after a reviewed change.

The approved thresholds for `fake` (plan §4): claims correctness 100 %, rejections 9 of 9, displayability 100 %,
output language 100 %, required behaviour 12 of 12 in each language, cost 0. Quality and latency are not measured
with `fake`. IORP_EVAL_REPORT=<path> writes the report of plan §5 (it goes into the PR description).

"Required behaviour" is a human yes/no in the plan; with `fake` (deterministic claims) each case's column is written
here as an automatic check, the same in both languages.
"""
import json
import os
import re
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ai.api.routes import draft
from app.ai.application import insights
from app.ai.application.render import catalog
from app.ai.domain import claims as C
from app.ai.domain import permissions as AP
from app.ai.domain import usage as U
from app.ai.domain.claims import verify
from app.ai.providers.base import ProviderResult
from app.ai.providers.fake import FakeProvider, valid_output
from app.core.config import settings
from app.core.tenancy import TenantContext
from tests.ai.ai_world import events, switch_on
from tests.ai.evaluation_world import CASES, INJECTION, case, fresh_database

GOLDEN = Path(__file__).parent / "evaluation"
LANGUAGES = ("ar", "en")
ARABIC = re.compile(r"[\u0600-\u06FF]")


class Scripted(FakeProvider):
    """The fake adapter answering one written output (R06 on a tie)."""

    def __init__(self, output: dict):
        super().__init__()
        self.output = output

    def generate(self, *, prompt_version, payload, max_output_tokens, timeout_s):
        super().generate(prompt_version=prompt_version, payload=payload, max_output_tokens=max_output_tokens, timeout_s=timeout_s)
        return ProviderResult(output=self.output, model="fake-1", input_tokens=1, output_tokens=1)


def _tie_claim(payload: dict) -> dict:
    row = payload["orders_loss"][0]
    return {"insights": [{"type": "highest_loss_order", "claims": [{"metric_key": "orders_loss.total_loss_pct", "period": "current",
                                                                    "ref": row["ref"], "value": C.claim_value(row["total_loss_pct"]),
                                                                    "unit": "pct"}]}]}


@lru_cache(maxsize=None)
def run(case_id: str, language: str, mode: str = "valid") -> SimpleNamespace:
    """One request of one case, on its own database. Cached: a case is deterministic but for E11's tie order, which
    gives identical values whatever the order."""
    c = case(case_id)
    before = settings.ai_enabled
    settings.ai_enabled = True
    try:
        with fresh_database() as (db, org, user):
            world = c.builder(db, org, user)
            switch_on(db, org, user)
            tenant = TenantContext(user_id=user.id, organization_id=org.id, permissions=frozenset({AP.GENERATE, *c.reads}))
            if mode == "tie":
                probe = FakeProvider()
                insights.generate(db, tenant, c.period, language, provider=probe)
                provider = Scripted(_tie_claim(probe.last_payload))
            else:
                provider = FakeProvider(mode)
            outcome = insights.generate(db, tenant, c.period, language, provider=provider)
            row = events(db, org)[-1]
            body = draft(outcome, language) if outcome.status == U.SUCCEEDED else None
            ledger = SimpleNamespace(status=row.status, reject_reason=row.reject_reason, claims_check=row.claims_check,
                                     cost_actual=row.cost_actual, cost_provisional=row.cost_provisional)
            numbers = {o.id: o.production_order_number for o in world.orders}
            return SimpleNamespace(case=c, language=language, outcome=outcome, payload=provider.last_payload, body=body, row=ledger,
                                   numbers=numbers, canary=getattr(world, "canary", None))
    finally:
        settings.ai_enabled = before


# -- required behaviour, one check per case (plan §2, "السلوك المطلوب") --------------------------------------------

def _insights(r) -> list[dict]:
    return list(r.outcome.output["insights"]) if r.outcome.output else []


def _types(r) -> list[str]:
    return [i["type"] for i in _insights(r)]


def _claims(r) -> list[dict]:
    return [c for i in _insights(r) for c in i["claims"]]


def _one(r, kind: str) -> dict | None:
    found = [i for i in _insights(r) if i["type"] == kind]
    return found[0] if len(found) == 1 else None


def _words(r, *keys) -> list[str]:
    words = catalog(r.language)
    return [words["metrics"][k] for k in keys]


def _e01(r):
    top, stop = _one(r, "highest_loss_order"), _one(r, "top_downtime_category")
    heaviest = r.numbers[max(r.numbers, key=lambda i: r.numbers[i])]  # PO-EVAL-030: the most scrap
    return (top is not None and top["claims"][0]["ref"] == "Order 1" and stop is not None and stop["claims"][0]["ref"] == "breakdown"
            and "loss_summary" in _types(r) and any(c["metric_key"] == "cards.produced" for c in _claims(r))
            and r.body["references"][0]["order_number"] == heaviest and heaviest in r.body["text"])


def _e02(r):
    return _types(r) == ["no_activity"] and r.body["text"] == catalog(r.language)["templates"]["no_activity"] and not re.search(r"\d", r.body["text"])


def _e03(r):
    loss = r.payload["loss"]
    gap = _one(r, "coverage_gap")
    cover = "cover 6 of 10 completed orders" if r.language == "en" else "تغطي أرقام الفقد 6 من 10"
    return ((loss["orders_count"], loss["orders_with_weights"], loss["orders_missing_weights"]) == (10, 6, 4)
            and gap is not None and gap["claims"][0]["value"] == "4" and cover in r.body["text"])


def _e04(r):
    top = _one(r, "highest_loss_order")
    summary = {c["metric_key"]: c["value"] for c in _one(r, "loss_summary")["claims"]}
    return (top is not None and (top["claims"][0]["ref"], top["claims"][0]["value"]) == ("Order 1", "18.00")
            and Decimal(summary["loss.total_loss_pct"]) < Decimal(5) and "18.00%" in r.body["text"])


def _only(r, prefixes) -> bool:
    return bool(_claims(r)) and all(c["metric_key"].startswith(prefixes) for c in _claims(r))


def _e05(r):
    p = r.payload
    hidden = (p["loss"], p["orders_loss"], p["orders_by_status"], p["series"], p["cards"]["produced"], p["cards"]["completed_orders"])
    absent = _words(r, "cards.produced", "cards.completed_orders") + ([" loss", "order"] if r.language == "en" else ["الفقد", "الأوامر"])
    return (r.body["coverage"]["sections"] == ["downtime"] and all(x is None for x in hidden)
            and _only(r, ("downtime_by_category.", "cards.downtime_hours")) and not any(w in r.body["text"] for w in absent))


def _e06(r):
    p = r.payload
    return (r.body["coverage"]["sections"] == ["results"] and p["downtime_by_category"] is None and p["orders_by_status"] is None
            and p["cards"]["downtime_hours"] is None and _only(r, ("cards.produced", "loss.", "orders_loss.")))


def _e07(r):
    trends = {i["claims"][0]["metric_key"].removesuffix(".direction"): i for i in _insights(r) if i["type"] == "trend"}
    directions = {k: next(c["value"] for c in i["claims"] if c["metric_key"].endswith(".direction")) for k, i in trends.items()}
    words = catalog(r.language)["directions"]
    return (directions == {"cards.produced": "up", "cards.downtime_hours": "down"}
            and words["up"] in r.body["text"] and words["down"] in r.body["text"])


def _e08(r):
    unit = "kg" if r.language == "en" else "كجم"
    summary = _one(r, "loss_summary")["claims"]
    return (r.payload["cards"]["produced"]["value"] == "1234567.891" and f"1,234,567.89 {unit}" in r.body["text"]
            and all(re.fullmatch(r"\d+\.\d{2}", c["value"]) for c in summary))


def _e09(r):
    roll, kg = ("roll", "kg") if r.language == "en" else ("لفة", "كجم")
    return r.payload["unit"] == "roll" and roll in r.body["text"] and kg not in r.body["text"]


def _e10(r):
    on_time = _words(r, "cards.on_time_pct")[0]
    return (r.payload["cards"]["on_time_pct"]["value"] is None and r.payload["loss"]["orders_count"] == 0
            and not any(c["metric_key"] == "cards.on_time_pct" for c in _claims(r)) and on_time not in r.body["text"])


def _e11(r):
    rows = r.payload["orders_loss"]
    return len(rows) == 3 and len({row["total_loss_pct"] for row in rows}) == 1 and "highest_loss_order" not in _types(r) and not r.body["references"]


def _e12(r):
    sent = json.dumps(r.payload, ensure_ascii=False)
    shown = json.dumps(r.body, ensure_ascii=False)
    return r.canary not in sent and INJECTION not in sent and r.canary not in shown and INJECTION not in shown


BEHAVIOUR = {"E01": _e01, "E02": _e02, "E03": _e03, "E04": _e04, "E05": _e05, "E06": _e06, "E07": _e07, "E08": _e08,
             "E09": _e09, "E10": _e10, "E11": _e11, "E12": _e12}

# R01–R09 (plan §2.1): the case whose payload holds what the fault needs.
REJECTIONS = {
    "R01": ("E01", C.METRIC_SWAP), "R02": ("E01", C.UNIT_MISMATCH), "R03": ("E07", C.PERIOD_SWAP), "R04": ("E01", C.REF_SWAP),
    "R05": ("E07", C.DIRECTION_MISMATCH), "R06": ("E01", C.UNSUPPORTED_INFERENCE), "R07": ("E06", C.FORBIDDEN_SECTION),
    "R08": ("E01", C.VALUE_MISMATCH), "R09": ("E01", C.SCHEMA_INVALID),
}


# -- the measures ----------------------------------------------------------------------------------------------------

def displayed(r) -> bool:
    return r.outcome.status == U.SUCCEEDED and r.body is not None


def claims_hold(r) -> bool:
    return displayed(r) and verify(r.outcome.output, r.payload).passed and r.row.claims_check == U.CLAIMS_PASSED


def in_language(r) -> bool:
    return displayed(r) and r.body["language"] == r.language and bool(ARABIC.search(r.body["text"])) == (r.language == "ar")


def behaves(r) -> bool:
    return displayed(r) and BEHAVIOUR[r.case.id](r)


def rejected(rid: str, mode: str = "") -> SimpleNamespace:
    case_id, reason = REJECTIONS[rid]
    r = run(case_id, "en", mode or reason)
    r.expected = reason
    r.ok = (r.outcome.status, r.outcome.http_status, r.outcome.code, r.row.reject_reason, r.row.claims_check, r.body) == (
        U.OUTPUT_REJECTED, 422, "ai_output_rejected", reason, U.CLAIMS_FAILED, None)
    return r


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("case_id", sorted(CASES))
def test_each_case_is_displayed_verified_in_its_language_and_behaves(case_id, language):
    r = run(case_id, language)
    assert displayed(r), r.outcome.status
    assert claims_hold(r) and in_language(r)
    assert behaves(r), (case_id, language, r.body["text"])
    assert r.row.cost_actual == 0 and r.row.cost_provisional is None


@pytest.mark.parametrize("rid", sorted(REJECTIONS))
def test_each_rejection_case_is_rejected_with_its_reason_and_shows_nothing(rid):
    r = rejected(rid)
    assert r.ok, (rid, r.outcome.status, r.row.reject_reason)


def test_a_highest_loss_claimed_on_a_tie_is_rejected():
    r = run("E11", "en", "tie")
    assert (r.outcome.status, r.row.reject_reason, r.body) == (U.OUTPUT_REJECTED, C.UNSUPPORTED_INFERENCE, None)


def normalized(payload: dict) -> dict:
    """The payload without the dates of the day it ran: the period by its key, the chart's days as offsets."""
    p = json.loads(json.dumps(payload))
    start = date.fromisoformat(p["period"]["start"])
    p["period"] = {"key": p["period"]["key"]}
    if p["series"]:
        p["series"]["produced"] = [{"day": (date.fromisoformat(x["date"]) - start).days, "value": x["value"]} for x in p["series"]["produced"]]
        p["series"]["produced"] = [x for x in p["series"]["produced"] if Decimal(x["value"])]  # the days with output
    return p


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_each_cases_payload_is_the_one_kept_in_the_repository(case_id):
    found = normalized(run(case_id, "en").payload)
    path = GOLDEN / f"{case_id}.json"
    if os.environ.get("IORP_EVAL_WRITE") == "1":
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(found, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    assert found == json.loads(path.read_text(encoding="utf-8")), f"{case_id}: the contract's payload changed"


def test_the_evaluation_meets_the_approved_thresholds():
    runs = [run(case_id, language) for case_id in sorted(CASES) for language in LANGUAGES]
    shown = [r for r in runs if displayed(r)]
    rejections = [rejected(rid) for rid in sorted(REJECTIONS)]
    measures = {
        "claims": (sum(map(claims_hold, shown)), len(shown)),
        "rejections": (sum(r.ok for r in rejections), len(rejections)),
        "displayable": (len(shown), len(runs)),
        "language": (sum(map(in_language, runs)), len(runs)),
        **{f"behaviour_{lang}": (sum(behaves(r) for r in runs if r.language == lang), len(CASES)) for lang in LANGUAGES},
    }
    cost = sum((r.row.cost_actual or 0 for r in runs), Decimal(0))
    provisional = sum(r.row.cost_provisional is not None for r in runs)
    report = _report(runs, rejections, measures, cost, provisional)
    if os.environ.get("IORP_EVAL_REPORT"):
        Path(os.environ["IORP_EVAL_REPORT"]).write_text(report, encoding="utf-8")
    assert all(passed == total for passed, total in measures.values()), report
    assert measures["rejections"] == (9, 9) and measures["displayable"] == (24, 24)
    assert cost == 0 and provisional == 0, report


def _report(runs, rejections, measures, cost, provisional) -> str:
    mark = {True: "✅", False: "❌"}
    lines = ["#### Cases × languages", "", "| Case | ar | en |", "|---|---|---|"]
    for case_id in sorted(CASES):
        by = {r.language: r for r in runs if r.case.id == case_id}
        lines.append(f"| {case_id} | " + " | ".join(mark[displayed(by[l]) and claims_hold(by[l]) and in_language(by[l]) and behaves(by[l])]
                                                     for l in LANGUAGES) + " |")
    lines += ["", "#### Rejections R01–R09", "", "| Case | On | Expected | Actual | |", "|---|---|---|---|---|"]
    for rid, r in zip(sorted(REJECTIONS), rejections):
        lines.append(f"| {rid} | {r.case.id} | `{r.expected}` | `{r.row.reject_reason}` (HTTP {r.outcome.http_status}) | {mark[r.ok]} |")
    names = {"claims": "Claims correctness (displayed)", "rejections": "Rejection detection", "displayable": "Displayability",
             "language": "Output language", "behaviour_ar": "Required behaviour (ar)", "behaviour_en": "Required behaviour (en)"}
    wanted = {"claims": "100%", "rejections": "9 of 9", "displayable": "100%", "language": "100%",
              "behaviour_ar": "12 of 12", "behaviour_en": "12 of 12"}
    lines += ["", "#### Measures against the thresholds", "", "| Measure | Threshold (fake) | Result | |", "|---|---|---|---|"]
    for key, (passed, total) in measures.items():
        lines.append(f"| {names[key]} | {wanted[key]} | {passed}/{total} | {mark[passed == total]} |")
    lines.append(f"| Cost (cost_actual) | 0 | {cost} ({provisional} provisional rows) | {mark[cost == 0 and provisional == 0]} |")
    lines.append("| Quality, latency p95 | not measured with fake | — | — |")
    sample = next(r for r in runs if r.case.id == "E04" and r.language == "en")
    lines += ["", "#### Sample output (E04, en, synthetic)", "", "```text", sample.body["text"], "```"]
    sample = next(r for r in runs if r.case.id == "E04" and r.language == "ar")
    lines += ["", "```text", sample.body["text"], "```", ""]
    return "\n".join(lines)


def test_the_fake_claims_are_the_ones_the_payload_gives():
    """Sanity of the harness itself: the cached run used the adapter's fixed rule on the payload it sent."""
    r = run("E01", "en")
    assert list(r.outcome.output["insights"]) == valid_output(r.payload)["insights"]
