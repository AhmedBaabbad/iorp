// AI-001c (AC-11): the production summary, the AI settings and the usage ledger, in Arabic and English. The draft is
// marked as one, its text is plain text (markup in it stays text), every refusal code shows its own message, the
// currency reads «غير محددة» while none is configured, and each page and link needs its own ai:* permission.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { readFileSync, readdirSync } from "node:fs";
import type { ReactNode } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import enAi from "@/i18n/locales/en/ai.json";
import { loadMessages } from "@/i18n/messages";
import { ApiClientError } from "@/lib/api-client";

const api = vi.hoisted(() => ({ apiClient: vi.fn() }));
const auth = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock("@/lib/api-client", async importOriginal => ({ ...(await importOriginal<object>()), apiClient: api.apiClient }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/ai",
  useSearchParams: () => new URLSearchParams() }));
vi.mock("@/hooks/useFormatter", () => ({ useFormatter: () => ({ dateTime: (v: string) => `at ${v}`, number: (v: string) => String(v) }) }));
vi.mock("@/components/layout/page-frame", () => ({ PageFrame: ({ title, children }: { title: string; children: ReactNode }) =>
  <main><h1>{title}</h1>{children}</main> }));
vi.mock("@/features/auth/permission-hooks", () => ({
  usePermission: (code: string) => auth.permissions.includes(code),
  useHasAnyPermission: (codes: string[]) => codes.some((c) => auth.permissions.includes(c)),
}));

import { AiSettingsPage } from "@/features/ai/AiSettingsPage";
import { AiUsageList } from "@/features/ai/AiUsageList";
import { formatAmount } from "@/features/ai/amount";
import { ERROR_CODES } from "@/features/ai/api";
import { ProductionInsightsPage } from "@/features/ai/ProductionInsightsPage";
import { PermissionGate } from "@/features/auth/permission-gate";
import { AI } from "@/lib/ai-permissions";

type Locale = "ar" | "en";
const messages: Record<Locale, Record<string, unknown>> = { ar: {}, en: {} };
beforeAll(async () => { for (const l of ["ar", "en"] as const) messages[l] = await loadMessages(l) as Record<string, unknown>; });
beforeEach(() => { api.apiClient.mockReset(); auth.permissions = []; });
afterEach(cleanup);
const ui = (node: ReactNode, locale: Locale = "en") =>
  render(<NextIntlClientProvider locale={locale} messages={messages[locale]} timeZone="UTC">{node}</NextIntlClientProvider>);
const ai = (locale: Locale) => messages[locale].ai as typeof enAi;

const draft = (language: Locale, text: string) => ({
  status: "draft", language, period: { key: "3m" }, text,
  references: [{ ref: "Order 1", order_number: "PO-2026-0042", href: "/production-orders/o-1" }],
  coverage: { sections: ["orders", "results"], orders_missing_weights: 2 },
  prompt_version: "production_insights_v1", contract_version: "1", generated_at: "2026-12-29T08:00:00Z",
});

describe("production summary", () => {
  it.each(["ar", "en"] as const)("asks for the chosen period and language and shows a marked, plain-text draft (%s)", async (locale) => {
    const text = "Order PO-2026-0042 had the highest loss.\n<b>not bold</b> <script>alert(1)</script> **not markdown**";
    api.apiClient.mockResolvedValue(draft("en", text));
    const { container } = ui(<ProductionInsightsPage />, locale);
    fireEvent.click(screen.getByRole("button", { name: ai(locale).insights.languages.en }));
    const kit = (messages[locale].dashboard as { kit: { periods: Record<string, string> } }).kit;
    fireEvent.click(screen.getByRole("button", { name: kit.periods["6m"] }));
    fireEvent.click(screen.getByRole("button", { name: ai(locale).insights.generate }));
    expect(await screen.findByText(ai(locale).insights.draftLabel)).toBeTruthy();
    expect(api.apiClient).toHaveBeenCalledWith("/ai/production-insights", expect.objectContaining({ method: "POST", body: { period: "6m", language: "en" } }));
    const body = screen.getByTestId("ai-draft-text");
    expect(body.getAttribute("lang")).toBe("en");
    expect(body.querySelectorAll("p")).toHaveLength(2);
    expect(body.textContent).toContain("<b>not bold</b> <script>alert(1)</script> **not markdown**");
    expect(container.querySelector("b, script, strong")).toBeNull();
    const link = screen.getByRole("link", { name: "PO-2026-0042" });
    expect(link.getAttribute("href")).toBe("/production-orders/o-1");
    expect(screen.getByText(ai(locale).insights.coverage)).toBeTruthy();
    expect(screen.getByText(ai(locale).insights.sections.results)).toBeTruthy();
  });

  describe("a response is shown only under the choice it was asked for (Codex B-01 on PR #62)", () => {
    // A deferred response: the test decides when the server answers.
    const deferred = () => { let answer!: (v: unknown) => void; const promise = new Promise((r) => { answer = r; }); return { promise, answer }; };
    const kit = () => (messages.en.dashboard as { kit: { periods: Record<string, string> } }).kit;
    const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
    const generate = () => press(ai("en").insights.generate);
    const settle = async (d: ReturnType<typeof deferred>, text: string) => { await act(async () => { d.answer(draft("en", text)); await d.promise; }); };

    it("a period changed while the request runs drops its response", async () => {
      const first = deferred();
      api.apiClient.mockReturnValueOnce(first.promise);
      ui(<ProductionInsightsPage />, "en");
      generate();
      press(kit().periods["6m"]);
      expect(screen.getByRole("button", { name: kit().periods["6m"] }).getAttribute("aria-pressed")).toBe("true");
      await settle(first, "Three months.");
      expect(screen.queryByTestId("ai-draft-text")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByText(ai("en").insights.empty)).toBeTruthy();
      expect((screen.getByRole("button", { name: ai("en").insights.generate }) as HTMLButtonElement).disabled).toBe(false);
    });

    it("a language changed while the request runs drops its response", async () => {
      const first = deferred();
      api.apiClient.mockReturnValueOnce(first.promise);
      ui(<ProductionInsightsPage />, "en");
      generate();
      press(ai("en").insights.languages.ar);
      await settle(first, "In English.");
      expect(screen.queryByTestId("ai-draft-text")).toBeNull();
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByText(ai("en").insights.empty)).toBeTruthy();
    });

    it("a choice changed after the draft arrived hides that draft", async () => {
      api.apiClient.mockResolvedValueOnce(draft("en", "Three months."));
      ui(<ProductionInsightsPage />, "en");
      generate();
      expect((await screen.findByTestId("ai-draft-text")).textContent).toBe("Three months.");
      press(kit().periods["6m"]);
      expect(screen.queryByTestId("ai-draft-text")).toBeNull();
      expect(screen.getByText(ai("en").insights.empty)).toBeTruthy();
    });

    it("of two requests in a row, only the second shows, even when the first answers last", async () => {
      const first = deferred(), second = deferred();
      api.apiClient.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
      ui(<ProductionInsightsPage />, "en");
      generate();
      press(kit().periods["6m"]);
      press(kit().periods["3m"]);
      generate();
      expect(api.apiClient).toHaveBeenCalledTimes(2);
      await settle(second, "The second answer.");
      await settle(first, "The first answer.");
      expect(screen.getByTestId("ai-draft-text").textContent).toBe("The second answer.");
    });
  });

  it("the Arabic draft label reads as required", async () => {
    expect(ai("ar").insights.draftLabel).toBe("مسودة مولدة آليًا – أرقامها متحقق منها");
  });

  it.each(["ar", "en"] as const)("every refusal code shows its own message, and nothing the server said (%s)", async (locale) => {
    for (const code of ["ai_disabled", "ai_forbidden", "ai_rate_limited", "ai_cost_cap_reached", "ai_provider_timeout",
                        "ai_provider_error", "ai_output_rejected"]) {
      api.apiClient.mockRejectedValueOnce(new ApiClientError("internal detail", 422, { detail: { code } }));
      ui(<ProductionInsightsPage />, locale);
      fireEvent.click(screen.getByRole("button", { name: ai(locale).insights.generate }));
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toBe(ai(locale).errors[code as keyof typeof enAi.errors]);
      expect(alert.textContent).not.toContain("internal detail");
      cleanup();
    }
  });
});

const settings = (over: Record<string, unknown> = {}) => ({
  enabled: false, monthly_cost_cap: "5", currency: null, month: { spent: "1.5", reserved: "0" },
  changed_by: null, changed_by_name: null, changed_at: null, change_reason: null, feature_enabled: true, provider: "fake", ...over,
});

describe("AI settings", () => {
  it("shows «العملة غير محددة» while no currency is configured, and the currency once it is", async () => {
    api.apiClient.mockResolvedValue(settings());
    ui(<AiSettingsPage />, "ar");
    expect((await screen.findAllByText("العملة غير محددة")).length).toBeGreaterThan(0);
    cleanup();
    api.apiClient.mockResolvedValue(settings({ currency: "SAR" }));
    ui(<AiSettingsPage />, "en");
    expect(await screen.findByText("5 SAR")).toBeTruthy();
    expect(screen.queryByText("Currency not set")).toBeNull();
  });

  it("needs a reason, then sends the switch, the cap and the reason", async () => {
    api.apiClient.mockResolvedValueOnce(settings());
    ui(<AiSettingsPage />);
    const save = await screen.findByRole("button", { name: "Save" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(ai("en").settings.enabled));
    fireEvent.change(screen.getByLabelText(new RegExp(ai("en").settings.cap)), { target: { value: "12.5" } });
    fireEvent.change(screen.getByLabelText(new RegExp(ai("en").settings.reason)), { target: { value: "  Pilot month  " } });
    expect(save.disabled).toBe(false);
    api.apiClient.mockResolvedValueOnce(settings({ enabled: true, monthly_cost_cap: "12.5", changed_at: "2026-12-29T09:00:00Z",
      changed_by_name: "Ahmed", change_reason: "Pilot month" }));
    fireEvent.click(save);
    expect(await screen.findByRole("status")).toBeTruthy();
    expect(api.apiClient).toHaveBeenLastCalledWith("/ai/settings", expect.objectContaining({ method: "PUT",
      body: { enabled: true, monthly_cost_cap: "12.5", change_reason: "Pilot month" } }));
    expect(screen.getByText("Pilot month")).toBeTruthy();
  });

  it.each(["ar", "en"] as const)("a cap below this month's commitments, or an invalid change, shows its own message (%s)", async (locale) => {
    for (const [detail, expected] of [
      [{ code: "ai_cap_below_commitments", committed: "1.5" }, ai(locale).errors.ai_cap_below_commitments.replace("{committed}", "1.5")],
      [{ code: "ai_settings_invalid" }, ai(locale).errors.ai_settings_invalid],
    ] as const) {
      api.apiClient.mockResolvedValueOnce(settings());
      ui(<AiSettingsPage />, locale);
      fireEvent.change(await screen.findByLabelText(new RegExp(ai(locale).settings.reason)), { target: { value: "x" } });
      api.apiClient.mockRejectedValueOnce(new ApiClientError("raw", 422, { detail }));
      fireEvent.click(screen.getByRole("button", { name: ai(locale).settings.save }));
      expect((await screen.findByRole("alert")).textContent).toBe(expected);
      cleanup();
    }
  });
});

describe("AI amounts keep their six decimal places (Codex N-01 on PR #62)", () => {
  it.each(["ar", "en"] as const)("formats small, zero and large amounts with the real formatter (%s)", (locale) => {
    expect(formatAmount("0.000499", locale)).toBe("0.000499");
    expect(formatAmount("0.000001", locale)).toBe("0.000001");
    expect(formatAmount("0", locale)).toBe("0");
    expect(formatAmount("0.000000", locale)).toBe("0");
    expect(formatAmount("1234567.5", locale)).toBe("1,234,567.5");
  });

  it.each(["ar", "en"] as const)("the settings page shows a small cap and the month's amounts in full (%s)", async (locale) => {
    api.apiClient.mockResolvedValue(settings({ monthly_cost_cap: "0.000499", month: { spent: "0", reserved: "1234567.5" } }));
    ui(<AiSettingsPage />, locale);
    expect(await screen.findByText("0.000499")).toBeTruthy();
    expect(screen.getByText("0")).toBeTruthy();
    expect(screen.getByText("1,234,567.5")).toBeTruthy();
    expect(screen.getAllByText(ai(locale).settings.currencyUnset).length).toBeGreaterThan(0);
  });

  it("the usage page shows a small cost in full", async () => {
    api.apiClient.mockResolvedValue({ items: [{ id: "1", created_at: "2026-12-29T08:00:00Z", user_id: "u1", user_name: "Ahmed",
      status: "succeeded", reject_reason: null, period_key: "3m", language: "en", provider: "fake", model: "fake", input_tokens: 1,
      output_tokens: 1, reserved_cost: "0.0005", cost_actual: "0.000499", cost_provisional: null, latency_ms: 1 }],
      total: 1, page: 1, page_size: 50, pages: 1 });
    ui(<AiUsageList />, "en");
    expect(await screen.findByText("0.000499")).toBeTruthy();
  });
});

describe("AI usage", () => {
  it.each(["ar", "en"] as const)("lists each request with its status, code, reason and cost, page by page (%s)", async (locale) => {
    const row = (id: string, status: string, over: Record<string, unknown> = {}) => ({ id, created_at: "2026-12-29T08:00:00Z",
      user_id: "u1", user_name: "Ahmed", status, reject_reason: null, period_key: "3m", language: "ar", provider: "fake", model: "fake",
      input_tokens: 10, output_tokens: 5, reserved_cost: "0.5", cost_actual: "0.25", cost_provisional: null, latency_ms: 4, ...over });
    api.apiClient.mockResolvedValue({ items: [
      row("1", "succeeded"),
      row("2", "output_rejected", { reject_reason: "metric_swap" }),
      row("3", "provider_timeout", { cost_actual: null, cost_provisional: "0.5" }),
    ], total: 3, page: 1, page_size: 50, pages: 1 });
    ui(<AiUsageList />, locale);
    const t = ai(locale).usage;
    expect(await screen.findByText(t.statuses.output_rejected)).toBeTruthy();
    expect(api.apiClient).toHaveBeenCalledWith("/ai/usage?page=1&page_size=50");
    expect(screen.getByText("ai_output_rejected")).toBeTruthy();
    expect(screen.getByText(t.reasons.metric_swap)).toBeTruthy();
    expect(screen.getByText(`0.5 (${t.provisional})`)).toBeTruthy();
    expect(screen.getAllByText("0.25")).toHaveLength(2);  // the two confirmed costs
  });

  it("shows the §6.1 code for each of the ten statuses, and none for reservation_expired after a provider failure (B-02)", async () => {
    const statuses = ["succeeded", "disabled", "forbidden", "rate_limited", "cost_cap_reached", "provider_timeout",
      "provider_error", "output_rejected", "pending", "reservation_expired"];
    api.apiClient.mockResolvedValue({ items: statuses.map((status, i) => ({ id: String(i), created_at: "2026-12-29T08:00:00Z",
      user_id: "u1", user_name: "Ahmed", status, reject_reason: null, period_key: "3m", language: "en", provider: "fake",
      model: "fake", input_tokens: null, output_tokens: null, reserved_cost: "0.5", cost_actual: null, cost_provisional: "0.5",
      latency_ms: null })), total: 10, page: 1, page_size: 50, pages: 1 });
    ui(<AiUsageList />, "en");
    const t = ai("en").usage;
    await screen.findByText(t.statuses.reservation_expired);
    const codes = screen.getAllByRole("row").slice(1).map((r) => r.querySelectorAll("td")[3].textContent);
    expect(codes).toEqual(["—", "ai_disabled", "ai_forbidden", "ai_rate_limited", "ai_cost_cap_reached", "ai_provider_timeout",
      "ai_provider_error", "ai_output_rejected", "—", "—"]);
  });
});

describe("permissions", () => {
  it("each page shows only with its own ai:* permission", () => {
    for (const [code, page] of [[AI.GENERATE, <ProductionInsightsPage key="g" />], [AI.SETTINGS_MANAGE, <AiSettingsPage key="s" />],
                                [AI.USAGE_VIEW, <AiUsageList key="u" />]] as const) {
      api.apiClient.mockReturnValue(new Promise(() => {}));
      auth.permissions = Object.values(AI).filter((c) => c !== code);
      ui(<PermissionGate code={code}>{page}</PermissionGate>);
      expect(screen.getByRole("alert").textContent).toContain((messages.en.common as { states: { forbidden: string } }).states.forbidden);
      expect(screen.queryByRole("heading", { level: 1 })).toBeNull();
      cleanup();
      auth.permissions = [code];
      ui(<PermissionGate code={code}>{page}</PermissionGate>);
      expect(screen.getByRole("heading", { level: 1 })).toBeTruthy();
      cleanup();
    }
  });

  it("the sidebar links and the routes name the matching permission, and no AI screen sets HTML", () => {
    const frame = readFileSync("src/components/layout/page-frame.tsx", "utf8");
    expect(frame).toContain('{ href: "/ai/production-insights", labelKey: "links.aiProductionInsights", permission: AI.GENERATE }');
    expect(frame).toContain('{ href: "/ai/settings", labelKey: "links.aiSettings", permission: AI.SETTINGS_MANAGE }');
    expect(frame).toContain('{ href: "/ai/usage", labelKey: "links.aiUsage", permission: AI.USAGE_VIEW }');
    expect(readFileSync("src/app/ai/production-insights/page.tsx", "utf8")).toContain("code={AI.GENERATE}");
    expect(readFileSync("src/app/ai/settings/page.tsx", "utf8")).toContain("code={AI.SETTINGS_MANAGE}");
    expect(readFileSync("src/app/ai/usage/page.tsx", "utf8")).toContain("code={AI.USAGE_VIEW}");
    for (const file of readdirSync("src/features/ai")) {
      expect(readFileSync(`src/features/ai/${file}`, "utf8")).not.toMatch(/dangerouslySetInnerHTML|innerHTML/);
    }
  });

  it("every AI error code has a message in both languages", async () => {
    for (const locale of ["ar", "en"] as const) {
      for (const code of ERROR_CODES) expect(ai(locale).errors[code], `${locale} ${code}`).toBeTruthy();
    }
  });
});
