// AI-001c: the error code a usage-ledger status answered with (spec §6.1). The ledger keeps the status, not the code,
// so the code is derived by the spec's one rule: "ai_" + the status, for the seven refusal statuses only.
// `succeeded` answers no error code. `pending` and `reservation_expired` are internal states with no code of their own:
// a row a later reservation settled as stale (reservation_expired) may still have answered its request, for example
// with ai_provider_timeout when the provider failed after the expiry (Codex B-02 on PR #59), and that answer is not
// kept, so the column shows none. tests/ai-usage-codes.test.mjs checks this list against backend/app/ai/domain/usage.py.
export const AI_REFUSAL_STATUSES = ["disabled", "forbidden", "rate_limited", "cost_cap_reached", "provider_timeout",
  "provider_error", "output_rejected"] as const;

const REFUSALS: ReadonlySet<string> = new Set(AI_REFUSAL_STATUSES);

export function usageCode(status: string): string | null {
  return REFUSALS.has(status) ? `ai_${status}` : null;
}
