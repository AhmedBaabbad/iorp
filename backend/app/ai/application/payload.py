"""The payload: the snapshot as plain JSON, the only thing a provider receives (AI-001 spec §2 step 4).

It is built from the snapshot alone; the refs table that maps "Order n" back to real orders never enters it.
Decimals keep their exact digits as strings and dates are ISO strings, so the payload hashes the same every time.
"""
import hashlib
import json
from dataclasses import asdict
from datetime import date
from decimal import Decimal

from app.core.interfaces.production_insights import ProductionInsightsSnapshot


def _plain(value):
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return value


def build_payload(snapshot: ProductionInsightsSnapshot) -> dict:
    return _plain(asdict(snapshot))


def canonical_json(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def payload_sha256(payload: dict) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
