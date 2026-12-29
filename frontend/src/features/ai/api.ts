// AI-001c: the AI routes (spec §4.3). The organization is the session's: no call names one.
import { apiClient } from "@/lib/api-client";
import { apiErrorCode } from "@/lib/api-error-handler";
import { ApiClientError } from "@/lib/api-client";
import type { Page } from "@/lib/pagination";
import type { Period } from "@/components/dashboard/types";

export type SummaryLanguage = "ar" | "en";
export const SUMMARY_LANGUAGES: SummaryLanguage[] = ["ar", "en"];

export type Reference = { ref: string; order_number: string; href: string };

export type Draft = {
  status: "draft";
  language: SummaryLanguage;
  period: Record<string, unknown>;
  text: string;
  references: Reference[];
  coverage: { sections: string[]; orders_missing_weights: number | null };
  prompt_version: string;
  contract_version: string;
  generated_at: string;
};

export type AiSettings = {
  enabled: boolean;
  monthly_cost_cap: string;
  currency: string | null;
  month: { spent: string; reserved: string };
  changed_by: string | null;
  changed_by_name: string | null;
  changed_at: string | null;
  change_reason: string | null;
  feature_enabled: boolean;
  provider: string;
};

export type SettingsChange = { enabled: boolean; monthly_cost_cap: string; change_reason: string };

export type UsageRow = {
  id: string;
  created_at: string;
  user_id: string;
  user_name: string | null;
  status: string;
  reject_reason: string | null;
  period_key: string;
  language: string;
  provider: string | null;
  model: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  reserved_cost: string | null;
  cost_actual: string | null;
  cost_provisional: string | null;
  latency_ms: number | null;
};

export function generateSummary(period: Period, language: SummaryLanguage) {
  return apiClient<Draft>("/ai/production-insights", { method: "POST", body: { period, language }, notify: false });
}

export function getAiSettings() {
  return apiClient<AiSettings>("/ai/settings");
}

export function updateAiSettings(change: SettingsChange) {
  return apiClient<AiSettings>("/ai/settings", { method: "PUT", body: change, notify: false });
}

export function getAiUsage(query: string) {
  return apiClient<Page<UsageRow>>(`/ai/usage?${query}`);
}

// The fixed codes the AI routes answer with (spec §6.1, and the two of the settings route). Each has an AR/EN message
// in ai.json; nothing else the server says is shown.
export const ERROR_CODES = [
  "ai_disabled", "ai_forbidden", "ai_rate_limited", "ai_cost_cap_reached", "ai_provider_timeout", "ai_provider_error",
  "ai_output_rejected", "ai_cap_below_commitments", "ai_settings_invalid",
] as const;

/** The message of an AI error, from the locale files: the code's own message, or a general one. */
export function aiErrorMessage(error: unknown, t: (key: string, values?: Record<string, string>) => string,
  general: (error: unknown) => string): string {
  const code = apiErrorCode(error);
  if (code && (ERROR_CODES as readonly string[]).includes(code)) {
    const details = error instanceof ApiClientError ? (error.details as { detail?: { committed?: unknown } } | null) : null;
    const committed = details?.detail?.committed;
    return t(code, { committed: typeof committed === "string" ? committed : "" });
  }
  return general(error);
}
