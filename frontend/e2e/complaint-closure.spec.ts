import {mockLogin} from "./fixtures/auth";
import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import ar from "../src/i18n/locales/ar/commercial.json";
import en from "../src/i18n/locales/en/commercial.json";

// The "closure requirements" box of a complaint referred to Quality: it waits for the report, or the referral is withdrawn.
const met = ["finding", "investigation", "resolution", "implementation_evidence", "customer_response"].map(key => ({ key, met: true }));
const complaint = { id: "c1", number: "CC-2026-0004", title: "Thin strap", statement: "Strap thinner than agreed", customer_id: "k1",
  customer_name: "Customer", customer_name_ar: "عميل الاختبار", customer_name_en: "Test customer", contact: null, channel: "email",
  category: "quality", priority: "high", status: "processing", version: 6, department: "quality", owner_name: "Owner", owner_user_id: "u1",
  received_date: "2026-12-01", due_date: "2026-12-20", response_due_date: null, external_reference: null, finding: "verified",
  investigation: "Measured 0.55", containment: null, resolution: "Replace", implementation_evidence: "Replaced", customer_response: "Accepted",
  overdue: false, actions: ["request_close", "investigate", "resolve", "unrefer_quality", "link", "attach", "communicate"], items: [], events: [], attachments: [],
  links: [{ kind: "ncr", label: "NCR-2026-0012", href: "/non-conformance-reports/n1", record_id: "n1" }],
  closure_requirements: [...met,
    { key: "ncr_closed", met: false, record_id: "n1", report_number: "NCR-2026-0012", href: "/non-conformance-reports/n1" }] };

async function fixture(page: Page, locale: "ar" | "en") {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: true,
      roles: ["organization_admin"], permissions: ["commercial:complaints:read", "commercial:complaints:update", "quality:ncr_reports:read"], preferred_locale: locale, effective_locale: locale,
      organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: locale } };
    else if (path === "/commercial/complaints/c1") result = complaint;
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    else if (path.includes("history")) result = { items: [], total: 0, pages: 1, page: 1, page_size: 20 };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}

for (const locale of ["ar", "en"] as const) {
  test(`closure requirements wait for the quality report in ${locale}`, async ({ page }, info) => {
    const c = (locale === "ar" ? ar : en).complaints;
    await fixture(page, locale);
    await page.goto("/complaints/c1");
    const box = page.getByRole("region", { name: c.closure.title });
    await expect(box).toBeVisible();
    await expect(box.getByRole("link", { name: c.closure.openReport.replace("{number}", "NCR-2026-0012") })).toBeVisible();
    await expect(page.getByRole("button", { name: c.operations.request_close })).toHaveCount(0);
    await expect(box.getByRole("button", { name: c.operations.unrefer_quality })).toBeVisible();
    await expect(page.getByText(c.closure.waiting.ncr_closed.replace("{number}", "NCR-2026-0012"))).toBeVisible();
    const width = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(width).toBeLessThanOrEqual(1);
    await box.screenshot({ path: resolve(process.cwd(), `../output/complaint-screens/closure-${locale}-${info.project.name}.png`) });
  });
}
