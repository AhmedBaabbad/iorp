import {mockLogin} from "./fixtures/auth";
import { test, expect, type Page } from "@playwright/test";

// A searchable dropdown must close as soon as a value is picked, and show that value, on desktop and touch alike.
async function fixture(page: Page) {
  await mockLogin(page);
  await page.context().addCookies([{ name: "IORP_LOCALE", value: "en", domain: "127.0.0.1", path: "/" }]);
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    let result: unknown = [];
    if (path === "/auth/me") result = { id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active", is_organization_root: true,
      roles: ["organization_admin"], permissions: ["shipping:trips:read", "shipping:trips:manage",
        "procurement:purchase_orders:read", "procurement:purchase_orders:create", "procurement:suppliers:read",
        "quality:quality_checks:read", "commercial:samples:read", "commercial:samples:create", "commercial:samples:start",
        "production:downtime_events:read", "commercial:customers:read"], preferred_locale: "en", effective_locale: "en",
      organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, logo_url: null, default_locale: "en" } };
    else if (new URL(route.request().url()).searchParams.has("page") || path === "/shipping/trips") {
      result = { items: [], total: 0, pages: 1, page: 1, page_size: 20 };
    }
    else if (path.includes("/notifications")) result = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(result) });
  });
}

test("picking a dropdown value closes the list and shows the value", async ({ page, isMobile }) => {
  await fixture(page);
  await page.goto("/shipping/trips");
  const box = page.getByRole("combobox", { name: "Status" });
  if (isMobile) await box.tap(); else await box.click();
  const option = page.getByRole("option", { name: "Left the factory" });
  if (isMobile) await option.tap(); else await option.click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(box).toHaveValue("Left the factory");
});

test("picking a dropdown value inside a dialog closes the list and shows the value", async ({ page, isMobile }) => {
  await fixture(page);
  await page.goto("/shipping/trips");
  await page.getByRole("button", { name: "Create trip" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("listbox")).toHaveCount(0);
  const box = dialog.getByRole("combobox", { name: "Transport" });
  if (isMobile) await box.tap(); else await box.click();
  const option = page.getByRole("option", { name: "Carrier" });
  if (isMobile) await option.tap(); else await option.click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await expect(box).toHaveValue("Carrier");
  await dialog.getByRole("button", {name: "Cancel", exact: true}).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("listbox")).toHaveCount(0);
});

for (const [module, url, control] of [
  ["procurement form", "/purchase-orders/new", "Currency"],
  ["procurement filter", "/purchase-orders", "Status"],
  ["quality filter", "/quality-checks", "Status"],
  ["sample lifecycle form", "/samples/new", "Status"],
  ["downtime filter", "/downtime-events", "Status"],
  ["customer filter", "/customers", "Status"],
] as const) {
  test(`${module} closes after selection and keeps the translated label`, async ({page, isMobile}) => {
    await fixture(page);
    await page.goto(url);
    const box = page.getByRole("combobox", {name: control, exact: true}).first();
    if (isMobile) await box.tap(); else await box.click();
    const list = page.getByRole("listbox");
    const option = list.getByRole("option").and(list.locator('[aria-selected="false"]:not([aria-disabled="true"]):not([id$="-"])')).first();
    const name = await option.locator("span").first().innerText();
    if (isMobile) await option.tap(); else await option.click();
    await expect(list).toHaveCount(0);
    await expect(box).toHaveValue(name);
    await box.focus();
    await expect(list).toHaveCount(0);
  });
}
