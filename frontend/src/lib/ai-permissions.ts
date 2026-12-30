// AI permission codes (AI-001 spec §7.1), mirroring backend/app/ai/domain/permissions.py.
// tests/ai-permissions.test.mjs keeps both lists identical. The server enforces every permission; the screens use
// them only to hide what a user cannot do.

export const AI = {
  GENERATE: "ai:production_insights:generate",
  SETTINGS_MANAGE: "ai:settings:manage",
  USAGE_VIEW: "ai:usage:view",
} as const;
