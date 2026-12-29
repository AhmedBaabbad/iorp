"""The text a user reads, written by IORP from local templates (AI-001 spec §2 step 8, §8.4).

The model never writes text that is shown. After every claim has been verified against the payload (claims.verify),
each insight is written in the request's language from its type's template in locales/<language>/insights.json, with
the verified values formatted locally. Every "Order n" becomes the real order number from the refs table, and its link
joins `references`. The text is plain: one line per insight, no HTML and no Markdown; the screen shows it as text.

Every value shown is the payload's own, looked up by the verified claim's (metric_key, period, ref) — never the text
of the claim — and a direction is the sign of the payload's change. Numbers are written with Western digits and ","
grouping in both languages, as everywhere else in IORP: two decimals (the claims' precision), counts whole. Units print their short symbol (app.core.units.SYMBOLS); downtime categories
print their label from the shared enum catalog.
"""
import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from app.ai.domain import claims as C
from app.ai.domain import insight_types as T
from app.core.enum_i18n import enum_label
from app.core.interfaces.production_insights import OrderRef
from app.core.units import SYMBOLS

LANGUAGES = ("ar", "en")
ORDER_HREF = "/production-orders/{id}"


@dataclass(frozen=True)
class Reference:
    ref: str
    order_number: str
    href: str


@dataclass(frozen=True)
class Rendered:
    text: str
    references: tuple[Reference, ...]


@lru_cache(maxsize=len(LANGUAGES))
def catalog(language: str) -> dict:
    if language not in LANGUAGES:
        raise ValueError(f"unsupported language {language}")
    path = Path(__file__).parent / "locales" / language / "insights.json"
    return json.loads(path.read_text(encoding="utf-8"))


def number(value: str | Decimal, *, whole: bool = False) -> str:
    """A payload value with "," grouping: two decimals, rounded half up like the claims check; a count whole."""
    value = C.round_half_up(value, 0 if whole else C.CLAIM_PLACES)
    return f"{value:,f}"


class _Writer:
    def __init__(self, payload: dict, refs: dict[str, OrderRef], language: str):
        self.payload, self.refs, self.language = payload, refs, language
        self.words = catalog(language)
        self.references: dict[str, Reference] = {}
        self.values = C.index(payload)

    def value(self, claim: dict) -> Decimal:
        """The payload's value the claim was verified against (never the claim's own text)."""
        found = self.values.get((claim["metric_key"], claim["period"], claim["ref"]))
        if found is None:  # claims.verify passes only claims found here
            raise ValueError("a verified claim has no value in the payload")
        return found[0]

    def direction(self, claim: dict) -> str:
        """The sign of the payload's change for a trend's card (the claim's direction was checked against it)."""
        card = C.section_of(self.payload, C.METRICS[C.DIRECTION_KEYS[claim["metric_key"]]].section)
        change = Decimal(str(card["value"])) - Decimal(str(card["previous"]))
        return "up" if change > 0 else "down" if change < 0 else "flat"

    def measure(self, claim: dict) -> str:
        unit, units, value = claim["unit"], self.words["units"], self.value(claim)
        if unit == "count":
            return units["count"].format(value=number(value, whole=True))
        if unit in ("pct", "hours"):
            return units[unit].format(value=number(value))
        symbol = SYMBOLS[unit][0 if self.language == "ar" else 1]
        return units["quantity"].format(value=number(value), symbol=symbol)

    def order(self, ref: str) -> str:
        """The real order number for "Order n", and its link in the references (in the order first named)."""
        found = self.refs.get(ref)
        if found is None:  # claims.verify only passes refs of the payload, and the contract maps every one
            raise ValueError("a verified reference has no order in the refs table")
        self.references.setdefault(ref, Reference(ref, found.number, ORDER_HREF.format(id=found.id)))
        return found.number

    def line(self, insight: dict) -> str:
        kind, claims, t = insight["type"], insight["claims"], self.words["templates"]
        if kind == T.NO_ACTIVITY:
            return t[kind]
        if kind == T.PERIOD_VALUE:
            claim = claims[0]
            return t[kind].format(metric=self.words["metrics"][claim["metric_key"]], value=self.measure(claim))
        if kind == T.TREND:
            by = {(c["metric_key"].endswith(".direction"), c["period"]): c for c in claims}
            current, previous, direction = by[(False, "current")], by[(False, "previous")], by[(True, "current")]
            return t[kind].format(metric=self.words["metrics"][current["metric_key"]], current=self.measure(current),
                                  previous=self.measure(previous), direction=self.words["directions"][self.direction(direction)])
        if kind == T.HIGHEST_LOSS_ORDER:
            claim = claims[0]
            return t[kind].format(order=self.order(claim["ref"]), value=self.measure(claim))
        if kind == T.TOP_DOWNTIME_CATEGORY:
            claim = claims[0]
            category = enum_label("production", "downtimeEventCategory", claim["ref"], self.language)
            return t[kind].format(category=category, value=self.measure(claim))
        if kind == T.LOSS_SUMMARY:
            by = {c["metric_key"]: c for c in claims}
            total = self.measure(by["loss.total_loss_pct"])
            if "loss.waste_pct" in by:
                text = t["loss_summary_waste"].format(total=total, waste=self.measure(by["loss.waste_pct"]))
            else:
                text = t["loss_summary"].format(total=total)
            loss = self.payload["loss"]
            if loss["orders_missing_weights"]:  # mandatory with this type (spec §8.2)
                text += " " + t["loss_coverage"].format(
                    with_weights=number(loss["orders_with_weights"], whole=True), orders=number(loss["orders_count"], whole=True),
                    missing=number(loss["orders_missing_weights"], whole=True))
            return text
        if kind == T.COVERAGE_GAP:
            return t[kind].format(value=self.measure(claims[0]))
        raise ValueError(f"no template for insight type {kind}")


def render(insights, payload: dict, refs: dict[str, OrderRef], language: str) -> Rendered:
    """Plain text, one line per verified insight, in `language`; and the orders it names, with their links."""
    writer = _Writer(payload, refs, language)
    lines = [writer.line(insight) for insight in insights]
    return Rendered("\n".join(lines), tuple(writer.references.values()))
