import {mockLogin} from "./fixtures/auth";
import { test, expect, type Page } from "@playwright/test";

// UI-UNIFIED: one trip page — header with one primary action and the print menu, summary cards, tabs, and a dialog whose
// dropdown closes on a choice — on desktop and touch, with nothing wider than the screen.
const note = (id: string, number: string) => ({ id, number, status: "ready", current_attempt: true, address: "Street 1", city: null,
  recipient: null, phone: null, quantities: { roll: "20" }, net_weight: "200", batches: [] });
const trip = { id: "t1", trip_no: "TR-2026-0001", mode: "factory_delivery", status: "planning", trip_date: "2026-12-08",
  customer_count: 2, note_count: 2, shared: true, has_exceptions: false, notes: null, departed_at: null, completed_at: null,
  driver_name: "Trip driver", vehicle_plate: "ABC 123", stops: [
    { id: "s1", sequence: 1, customer_name: "First customer", notes: [note("n1", "DN-2026-0001")] },
    { id: "s2", sequence: 2, customer_name: "Second customer", notes: [note("n2", "DN-2026-0002")] },
  ], quantities: { roll: "40" }, net_weight: "400", gross_weight: "420", gate_weight_kg: null, weight_check: null,
  history: [{ action: "trip.created", reason: null, at: "2026-12-08T08:00:00Z" }] };

async function fixture(page: Page) {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: "en", domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: true,
      roles: ["organization_admin"], permissions: ["shipping:trips:read", "shipping:trips:manage", "shipping:trips:dispatch"], preferred_locale: "en",
      effective_locale: "en", organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: "en" } };
    else if (path === "/shipping/trips/t1") result = trip;
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}

test("a trip shows one primary action, its stops in a tab and a print menu without overflowing", async ({ page, isMobile }, info) => {
  await fixture(page);
  await page.goto("/shipping/trips/t1");
  await expect(page.getByRole("heading", { name: "TR-2026-0001" })).toBeVisible();
  await expect(page.getByRole("link", { name: "DN-2026-0002" })).toBeVisible();
  await page.screenshot({ path: info.outputPath("trip-detail.png"), fullPage: true });
  await page.getByRole("button", { name: "Print" }).click();
  await expect(page.getByRole("menuitem").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("menuitem")).toHaveCount(0);
  await page.getByRole("button", { name: "Edit trip" }).click();
  const dialog = page.getByRole("dialog");
  const box = dialog.getByRole("combobox", { name: "Transport" });
  if (isMobile) await box.tap(); else await box.click();
  await page.getByRole("option", { name: "Carrier" }).click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(box).toHaveValue("Carrier");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("listbox")).toHaveCount(0);  // focus coming back must not reopen a list
  await page.getByRole("tab", { name: "History" }).click();
  await expect(page.getByText("Trip created")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});
