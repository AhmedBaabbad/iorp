import type { Department } from "./departments";

/** Group existing server indicators; permissions and calculation stay on the server. */
export const DEPARTMENT_GROUPS: Partial<Record<Department, { key: string; keys: string[] }[]>> = {
  quality: [
    { key: "performance", keys: ["checks_closed", "acceptance_rate", "defects", "certificates"] },
    { key: "decisions", keys: ["open_checks", "pending_rejections"] },
    { key: "corrective", keys: ["ncrs_opened", "open_ncrs", "overdue_actions"] },
  ],
  shipping: [
    { key: "performance", keys: ["dispatched", "delivered", "delivery_rate", "shipped_weight"] },
    { key: "movement", keys: ["ready", "in_transit"] },
    { key: "exceptions", keys: ["failed", "returns"] },
  ],
};

export function indicatorTone(key: string, fallback: string) {
  if (["defects", "pending_rejections", "overdue_actions", "failed", "returns"].includes(key)) return "var(--danger)";
  if (["open_checks", "open_ncrs", "ready", "in_transit"].includes(key)) return "var(--warning)";
  return fallback;
}
