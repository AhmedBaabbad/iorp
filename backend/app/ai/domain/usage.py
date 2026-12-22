"""The usage ledger's statuses and their response codes (AI-001 spec §6.1). Pure: no imports from other modules.

One rule: the error code of a response is "ai_" + the status. `pending` and `reservation_expired` are internal: a
reservation in flight, and one a later reservation settled because its request died or answered too late.
"""

FEATURE = "production_insights"

SUCCEEDED = "succeeded"
DISABLED = "disabled"
FORBIDDEN = "forbidden"
RATE_LIMITED = "rate_limited"
COST_CAP_REACHED = "cost_cap_reached"
PROVIDER_TIMEOUT = "provider_timeout"
PROVIDER_ERROR = "provider_error"
OUTPUT_REJECTED = "output_rejected"
PENDING = "pending"
RESERVATION_EXPIRED = "reservation_expired"

USAGE_STATUSES = (SUCCEEDED, DISABLED, FORBIDDEN, RATE_LIMITED, COST_CAP_REACHED, PROVIDER_TIMEOUT, PROVIDER_ERROR,
                  OUTPUT_REJECTED, PENDING, RESERVATION_EXPIRED)

# The HTTP status each final status answers with (§6.1); the internal ones have none.
HTTP_CODES: dict[str, int] = {
    SUCCEEDED: 200, DISABLED: 404, FORBIDDEN: 403, RATE_LIMITED: 429, COST_CAP_REACHED: 429,
    PROVIDER_TIMEOUT: 504, PROVIDER_ERROR: 502, OUTPUT_REJECTED: 422,
}

CLAIMS_PASSED = "passed"
CLAIMS_FAILED = "failed"

LANGUAGES = ("ar", "en")
RATE_LIMIT_SCOPE = "ai_production_insights"
RATE_LIMIT_PER_HOUR = 10  # per user (spec §7.2, a design decision)
STALE_GRACE_SECONDS = 60  # a pending row older than the timeout + this is settled as reservation_expired (§6.3)


def error_code(status: str) -> str | None:
    return None if status == SUCCEEDED else f"ai_{status}"
