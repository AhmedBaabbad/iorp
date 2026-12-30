// AI-001c (AC-11): screenshots of the production summary, the AI settings and the usage ledger in Arabic and English.
// The API is mocked; the draft texts are what backend/app/ai/application/render.py writes for the synthetic payload of
// backend/tests/ai/test_ai_render.py (e2e/fixtures/ai-draft-texts.json). No real data.
import {mockLogin} from "./fixtures/auth";
import { expect, test, type Page } from "@playwright/test";
import { resolve } from "node:path";
import texts from "./fixtures/ai-draft-texts.json";
import ar from "../src/i18n/locales/ar/ai.json";
import en from "../src/i18n/locales/en/ai.json";

const AI = ["ai:production_insights:generate", "ai:settings:manage", "ai:usage:view"];
const READS = ["production:production_orders:read", "production:results:read", "production:downtime_events:read"];
const SCREENS = resolve(process.cwd(), "../output/ai-screens");

const usageRow = (id: string, status: string, over: Record<string, unknown> = {}) => ({ id, created_at: "2026-12-29T08:00:00Z",
  user_id: "u1", user_name: "Browser tester", status, reject_reason: null, period_key: "3m", language: "ar", provider: "fake",
  model: "fake-deterministic", input_tokens: 812, output_tokens: 240, reserved_cost: "0.000000", cost_actual: "0.000000",
  cost_provisional: null, latency_ms: 3, ...over });

async function fixture(page: Page, locale: "ar" | "en") {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: false,
      roles: ["ai_pilot"], permissions: [...AI, ...READS], preferred_locale: locale, effective_locale: locale,
      organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: locale } };
    else if (path === "/ai/production-insights") result = { status: "draft", language: locale, period: { key: "3m" }, text: texts[locale],
      references: [{ ref: "Order 1", order_number: "PO-2026-0042", href: "/production-orders/o-1" }],
      coverage: { sections: ["orders", "results", "downtime"], orders_missing_weights: 1 },
      prompt_version: "production_insights_v1", contract_version: "1", generated_at: "2026-12-29T08:00:00Z" };
    else if (path === "/ai/settings") result = { enabled: true, monthly_cost_cap: "25.000000", currency: null, month: { spent: "0.000000", reserved: "0.000000" },
      changed_by: "u1", changed_by_name: "Browser tester", changed_at: "2026-12-29T07:30:00Z", change_reason: "Pilot month",
      feature_enabled: true, provider: "fake" };
    else if (path === "/ai/usage") result = { items: [usageRow("1", "succeeded"),
      usageRow("2", "output_rejected", { reject_reason: "metric_swap", language: "en" }),
      usageRow("3", "provider_timeout", { cost_actual: null, cost_provisional: "0.000000", input_tokens: null, output_tokens: null }),
      usageRow("4", "cost_cap_reached", { reserved_cost: null, cost_actual: null, input_tokens: null, output_tokens: null, model: null })],
      total: 4, page: 1, page_size: 50, pages: 1 };
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}

for (const locale of ["ar", "en"] as const) {
  const t = locale === "ar" ? ar : en;
  test(`production summary, settings and usage in ${locale}`, async ({ page, isMobile }) => {
    const suffix = `${locale}${isMobile ? "-mobile" : ""}`;
    await fixture(page, locale);
    await page.goto("/ai/production-insights");
    await page.getByRole("button", { name: t.insights.generate }).click();
    await expect(page.getByText(t.insights.draftLabel, { exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "PO-2026-0042" })).toBeVisible();
    await page.screenshot({ path: resolve(SCREENS, `ai-insights-${suffix}.png`), fullPage: true });

    await page.goto("/ai/settings");
    await expect(page.getByText(t.settings.currencyUnset, { exact: true }).first()).toBeVisible();
    await page.screenshot({ path: resolve(SCREENS, `ai-settings-${suffix}.png`), fullPage: true });

    await page.goto("/ai/usage");
    await expect(page.getByText("ai_output_rejected")).toBeVisible();
    await page.screenshot({ path: resolve(SCREENS, `ai-usage-${suffix}.png`), fullPage: true });
  });
}
