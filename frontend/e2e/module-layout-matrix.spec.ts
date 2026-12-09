import {mockLogin} from "./fixtures/auth";
import { test, expect, type Page } from "@playwright/test";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { P } from "../src/lib/production-permissions";
import { Q } from "../src/lib/quality-permissions";
import { S } from "../src/lib/shipping-permissions";
import { PR } from "../src/lib/procurement-permissions";
import { MD } from "../src/lib/masterdata-permissions";

// Every module's list and "new" screens, in Arabic and English, on a desktop and a phone: nothing spills past the page,
// the header and toolbar controls never sit on each other, and a dropdown list opens fully inside the viewport and
// clear of the sidebar. Data is mocked empty; the trip detail and its print menu are covered by layout-overlap.spec.ts.

const ROUTES = [
  "/dashboard", "/commercial-dashboard", "/customers", "/customers/new", "/quotes", "/quotes/new", "/commercial-orders",
  "/commercial-orders/new", "/samples", "/samples/new", "/follow-ups", "/customer-interactions", "/complaints", "/complaints/new",
  "/customer-reports", "/production", "/production/demands", "/production/demands/new", "/production/planning", "/production-orders",
  "/production-orders/new", "/production-results", "/downtime-events", "/downtime-events/new", "/waste-records", "/waste-records/new",
  "/work-centers", "/shifts", "/shift-rosters", "/workforce", "/workforce/new", "/production-reports", "/quality-dashboard",
  "/quality-checks", "/quality-checks/new", "/quality-incoming", "/quality-returns", "/quality-rejections", "/quality-rejections/new",
  "/quality-specifications", "/quality-test-parameters", "/quality-certificates", "/non-conformance-reports",
  "/non-conformance-reports/new", "/corrective-actions", "/quality-reports", "/procurement-dashboard", "/suppliers", "/suppliers/new",
  "/materials", "/purchase-orders", "/purchase-orders/new", "/goods-receipts", "/goods-receipts/new", "/shipping-dashboard",
  "/shipments", "/shipments/new", "/shipping/trips", "/shipment-returns", "/shipping-directory", "/shipping/policies",
  "/master-data/products", "/master-data/lists", "/master-data/settings", "/admin/users", "/admin/roles", "/admin/permissions",
  "/admin/delegations", "/admin/announcements", "/admin/audit-log", "/admin/activity-log", "/admin/security-log", "/admin/sessions",
  "/admin/organization", "/admin/profile", "/notifications",
];

/** Every permission code the screens mention, so each page renders as for a full administrator. */
function allPermissions(): string[] {
  const codes = new Set<string>();
  const collect = (value: unknown) => { if (typeof value === "string") codes.add(value); else if (value && typeof value === "object") Object.values(value).forEach(collect); };
  [P, Q, S, PR, MD].forEach(collect);
  const walk = (dir: string) => readdirSync(dir).forEach(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (/\.(ts|tsx)$/.test(name)) for (const match of readFileSync(path, "utf-8").matchAll(/["'`]([a-z_]+:[a-z_]+:[a-z_]+)["'`]/g)) codes.add(match[1]);
  });
  walk(resolve(process.cwd(), "src"));
  return [...codes];
}
const PERMISSIONS = allPermissions();

async function fixture(page: Page, locale: "ar" | "en") {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: true,
      roles: ["organization_admin"], permissions: PERMISSIONS, preferred_locale: locale, effective_locale: locale,
      organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: locale } };
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    else if (path.endsWith("/dashboard")) result = { module: "x", period: "3m", start: "2026-09-01", end: "2026-12-01", cards: [], series: [], breakdowns: [], rankings: [], attention: [], attention_total: 0 };
    else if (url.searchParams.has("page") || /\/(trips|shipments|returns|audit-log|activity-log|security-log)$/.test(path)) result = { items: [], total: 0, pages: 1, page: 1, page_size: 20 };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}

/** Header, toolbar and tab controls of the page: none outside the viewport, none on top of another. */
async function controlsFit(page: Page) {
  return page.evaluate(() => {
    const main = document.querySelector("main") ?? document.body;
    const controls = Array.from(main.querySelectorAll("header button, header a, [role=tab], form[role=search] *, [role=toolbar] button"))
      .filter(el => !el.closest("[role=dialog],table,[role=listbox],[role=menu]"));
    const boxes = controls.map(el => ({ el, r: el.getBoundingClientRect() })).filter(({ r }) => r.width > 1 && r.height > 1);
    const issues: string[] = [];
    boxes.forEach(({ el, r }, i) => {
      if (r.left < -1 || r.right > innerWidth + 1) issues.push(`outside: ${el.textContent?.trim().slice(0, 30)}`);
      boxes.slice(i + 1).forEach(({ el: other, r: o }) => {
        if (el.contains(other) || other.contains(el)) return;
        const overlapX = Math.min(r.right, o.right) - Math.max(r.left, o.left), overlapY = Math.min(r.bottom, o.bottom) - Math.max(r.top, o.top);
        if (overlapX > 2 && overlapY > 2) issues.push(`overlap: ${el.textContent?.trim().slice(0, 30)} / ${other.textContent?.trim().slice(0, 30)}`);
      });
    });
    return issues;
  });
}

for (const locale of ["ar", "en"] as const) {
  for (const route of ROUTES) {
    test(`${route} fits the viewport without overlap in ${locale}`, async ({ page, isMobile }) => {
      test.setTimeout(90_000);
      await fixture(page, locale);
      await page.goto(route);
      await expect(page.locator("main").first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      const width = page.viewportSize()!.width, height = page.viewportSize()!.height;
      expect(await page.evaluate(() => document.documentElement.scrollWidth), "page spills sideways").toBeLessThanOrEqual(width + 1);
      expect(await controlsFit(page)).toEqual([]);
      const combobox = page.locator("main [role=combobox]:not([disabled])").first();
      if (await combobox.count() && await combobox.isVisible()) {
        if (isMobile) await combobox.tap(); else await combobox.click();
        const list = page.getByRole("listbox");
        if (await list.count()) {
          const box = (await list.first().boundingBox())!;
          expect(box.x).toBeGreaterThanOrEqual(-1);
          expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
          expect(box.y + box.height).toBeLessThanOrEqual(height + 1);
          if (!isMobile) {
            const sidebar = await page.locator(".iorp-sidebar").boundingBox();
            if (sidebar) expect(box.x >= sidebar.x + sidebar.width - 1 || box.x + box.width <= sidebar.x + 1, "list under the sidebar").toBe(true);
          }
          await page.keyboard.press("Escape");
        }
      }
      if (process.env.LAYOUT_SCREENS) await page.screenshot({ path: resolve(process.cwd(), `../output/layout-screens/matrix${route.replaceAll("/", "_")}-${locale}-${isMobile ? "mobile" : "desktop"}.png`) });
    });
  }
}
