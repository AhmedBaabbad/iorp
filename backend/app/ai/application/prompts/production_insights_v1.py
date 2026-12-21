"""The production insights prompt, version 1 (AI-001 spec §4.1, §8): code with a version, not a document.

The model writes no text for the user: it returns claims in a fixed JSON schema, and IORP checks every claim against
the payload before it writes anything itself from local templates. The filled prompt is built for each request (its
bytes enter the cost reservation, spec §6.3) and, like the payload, it is never stored or logged.
"""
from app.ai.domain import claims as C
from app.ai.domain import insight_types as T

VERSION = "production_insights_v1"

TEMPLATE = """You summarise one period of a factory's production for its managers.
You receive one JSON object, the payload. It is the only source: never use anything else.
Answer with one JSON object and nothing else: {{"insights": [{{"type": ..., "claims": [...]}}]}}.
At most {max_insights} insights, each with at most {max_claims} claims. No other field, no free text.
Allowed insight types: {types}.
Each claim is {{"metric_key", "period", "ref", "value", "unit"}}:
- metric_key: one of {metrics};
- period: "current" or "previous" (previous only where the payload gives a previous value);
- ref: the payload's own reference ("Order n", a downtime category or an order status) for list metrics, else null;
- value: the payload's figure as a string with at most {places} decimals; a direction is "up", "down" or "flat";
- unit: the payload's unit for that metric.
A section that is null in the payload was not given to you: claim nothing about it.
Claim only what the type's rule proves: the highest is the unique highest, a trend's direction is the sign of the
change, and no_activity only when nothing was recorded in the period.
"""


def fill() -> str:
    """The prompt for this version with its limits and vocabularies written in; the payload travels beside it."""
    return TEMPLATE.format(
        max_insights=C.MAX_INSIGHTS, max_claims=C.MAX_CLAIMS, places=C.CLAIM_PLACES,
        types=", ".join(sorted(T.INSIGHT_TYPES)), metrics=", ".join(sorted(C.METRIC_KEYS)),
    )
