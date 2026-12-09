import {mockLogin} from "./fixtures/auth";
import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";
import ar from "../src/i18n/locales/ar/common.json";
import en from "../src/i18n/locales/en/common.json";

async function expectPopupBounds(page: Page, role: "menu" | "listbox", width: number, height: number, isMobile: boolean) {
  const popup = page.getByRole(role);
  await expect(popup).toBeVisible();
  const box = await popup.boundingBox();
  if (!box) throw new Error("Visible popup has no bounding box");
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.y).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
  expect(box.y + box.height).toBeLessThanOrEqual(height + 1);
  if (!isMobile) {
    const sidebar = await page.locator(".iorp-sidebar").boundingBox();
    if (!sidebar) throw new Error("Desktop sidebar has no bounding box");
    expect(box.x >= sidebar.x + sidebar.width || box.x + box.width <= sidebar.x).toBe(true);
  }
}

const note = (id: string, number: string) => ({ id, number, status: "ready", current_attempt: true, address: "Street 1", city: null,
  recipient: null, phone: null, quantities: { roll: "20" }, net_weight: "200", batches: [] });
const trip = { id: "t1", trip_no: "TR-2026-0001", mode: "factory_delivery", status: "planning", trip_date: "2026-12-08",
  customer_count: 2, note_count: 2, shared: true, has_exceptions: false, notes: null, departed_at: null, completed_at: null,
  driver_name: "Trip driver", vehicle_plate: "ABC 123", stops: [
    { id: "s1", sequence: 1, customer_name: "First customer", notes: [note("n1", "DN-2026-0001")] },
    { id: "s2", sequence: 2, customer_name: "Second customer", notes: [note("n2", "DN-2026-0002")] },
  ], quantities: { roll: "40" }, net_weight: "400", gross_weight: "420", gate_weight_kg: null, weight_check: null,
  history: [{ action: "trip.created", reason: null, at: "2026-12-08T08:00:00Z" }] };

async function fixture(page: Page, locale: "ar" | "en") {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: true,
      roles: ["organization_admin"], permissions: ["shipping:trips:read", "shipping:trips:manage", "shipping:trips:dispatch"], preferred_locale: locale,
      effective_locale: locale, organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: locale } };
    else if (path === "/shipping/trips") result = {items: [trip], total: 1, pages: 1, page: 1, page_size: 20};
    else if (path === "/shipping/trips/t1") result = trip;
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}


for (const locale of ["ar", "en"] as const) {
  for (const [width, height] of [[1440, 900], [1280, 800], [390, 844]]) {
    test(`trip list and print menu stay within the ${width}px viewport in ${locale}`, async ({page, isMobile}) => {
      test.skip(isMobile !== (width === 390), "Use the matching desktop or mobile project");
      await page.setViewportSize({width, height});
      await fixture(page, locale);
      await page.goto("/shipping/trips");
      await expect(page.getByText(trip.trip_no, {exact: true})).toBeVisible();
      const screenshots = resolve(process.cwd(), "../output/layout-screens");
      await page.screenshot({path: resolve(screenshots, `trips-list-${locale}-${width}.png`)});
      await page.getByRole("combobox").first().press("ArrowDown");
      await expectPopupBounds(page, "listbox", width, height, isMobile);
      await page.screenshot({path: resolve(screenshots, `trips-filter-${locale}-${width}.png`)});
      await page.keyboard.press("Escape");
      await page.getByText(trip.trip_no, {exact: true}).click();
      const print = page.getByRole("button", {name: (locale === "ar" ? ar : en).actions.print, exact: true});
      await print.press("ArrowDown");
      const menu = page.getByRole("menu");
      const options = menu.getByRole("menuitem");
      await expect(options.first()).toBeFocused();
      await page.keyboard.press("ArrowDown");
      await expect(options.last()).toBeFocused();
      await expectPopupBounds(page, "menu", width, height, isMobile);
      await page.screenshot({path: resolve(screenshots, `trip-print-${locale}-${width}.png`)});
      await page.keyboard.press("Escape");
      await expect(menu).toBeHidden();
      await expect(print).toBeFocused();
      const actionsFit = await print.evaluate(trigger => {
        const section = trigger.closest("section");
        const controls = Array.from(section?.querySelectorAll("button,a") ?? []);
        const boxes = controls.map(control => control.getBoundingClientRect()).filter(rect => rect.width && rect.height);
        return boxes.every((box, index) => box.left >= 0 && box.right <= innerWidth + 1 &&
          boxes.slice(index + 1).every(other => box.right <= other.left || other.right <= box.left ||
            box.bottom <= other.top || other.bottom <= box.top));
      });
      expect(actionsFit).toBe(true);
      await expect(page.getByRole("tablist").first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 1);
      await expect(page.locator("html")).toHaveAttribute("dir", locale === "ar" ? "rtl" : "ltr");
    });
  }
}
