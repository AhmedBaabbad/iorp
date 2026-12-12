import {mockLogin} from "./fixtures/auth";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { resolve } from "node:path";
import directoryAr from "../src/i18n/locales/ar/directory.json";
import directoryEn from "../src/i18n/locales/en/directory.json";
import shippingAr from "../src/i18n/locales/ar/shipping.json";
import shippingEn from "../src/i18n/locales/en/shipping.json";
import commonAr from "../src/i18n/locales/ar/common.json";
import commonEn from "../src/i18n/locales/en/common.json";

const base = "/shipping/directory";
const employee = {id: "employee", name: "Employee driver", phone: "+966551112233", email: "driver@example.test"};
const external = {id: "external", name: "Saved external", affiliation: "external", phone: "+966552223344", identity_no: "EXT-22",
  active: true, version: 1, license_expiry: "2000-01-01", vehicles: []};
const internal = {...external, id: "internal", name: employee.name, affiliation: "internal", phone: employee.phone, identity_no: null};
const screenshotDir = resolve(process.cwd(), "../output/driver-screens");

async function fixture(page: Page, locale: "ar" | "en") {
  await mockLogin(page);
  await page.context().addCookies([{name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/"}]);
  await page.route("**/api/v1/**", async route => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api/v1", "");
    let data: unknown = [];
    if (path === "/auth/me") data = {
      id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
      organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active",
      is_organization_root: true, roles: ["organization_admin"], preferred_locale: locale, effective_locale: locale,
      permissions: ["shipping:directory:read", "shipping:directory:write", "shipping:trips:read", "shipping:trips:manage",
        "shipping:shipments:create", "workforce:members:read"],
      organization: {id: "org", name: "UI test", code: "TEST", has_logo: false, default_locale: locale},
    };
    else if (path === base + "/drivers") data = {items: [external], total: 1, page: 1, pages: 1, page_size: 20};
    else if (path === base + "/workers") data = [employee];
    else if (path === base + "/drivers/options") data = [external, internal].filter(row =>
      row.id === url.searchParams.get("selected_id") || !url.searchParams.has("affiliation") ||
      row.affiliation === url.searchParams.get("affiliation"));
    else if (path === "/shipping/trips") data = {items: [], total: 0, page: 1, pages: 1, page_size: 20};
    else if (path.includes("/notifications")) data = {unread: 0, latest: [], pending_ack: [], items: []};
    await route.fulfill({json: data});
  });
}

async function checkLayout(dialog: Locator, page: Page) {
  expect(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
  expect(await dialog.getByRole("region").evaluateAll(regions => {
    const bounds = regions.map(node => node.getBoundingClientRect());
    return bounds.every((a, index) => bounds.slice(index + 1).every(b =>
      a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top));
  })).toBe(true);
}

for (const locale of ["ar", "en"] as const) {
  const d = locale === "ar" ? directoryAr : directoryEn;
  const s = locale === "ar" ? shippingAr : shippingEn;
  const common = locale === "ar" ? commonAr : commonEn;

  test(`driver directory boxes and trip driver picker in ${locale}`, async ({page}, info) => {
    await fixture(page, locale);
    const file = (name: string) => resolve(screenshotDir, `${name}-${locale}-${info.project.name}.png`);
    await page.goto("/shipping-directory");
    await page.getByRole("button", {name: d.add, exact: true}).click();
    const dialog = page.getByRole("dialog");
    const capture = (name: string) => dialog.screenshot({path: file(name), style: "nextjs-portal { visibility: hidden; }"});
    await expect(dialog).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("dir", locale === "ar" ? "rtl" : "ltr");
    await expect(dialog.getByRole("region")).toHaveCount(5);
    await capture("external-driver");
    await dialog.getByRole("checkbox", {name: `${common.optionalDate.set}: ${d.fields.license_expiry}`}).check();
    const date = dialog.locator('input[type="date"]');
    await expect(date).toHaveAttribute("dir", "ltr");
    await expect(date).toHaveAttribute("lang", "en-GB");
    await checkLayout(dialog, page);
    await capture("license-date");
    await dialog.getByText(d.driverVehicles, {exact: true}).scrollIntoViewIfNeeded();
    await capture("vehicles-box");

    await dialog.getByRole("combobox", {name: d.driverAffiliation}).click();
    await page.getByRole("option", {name: d.internal, exact: true}).click();
    await dialog.getByRole("combobox", {name: d.employee}).click();
    await page.getByRole("option", {name: /Employee driver/}).click();
    await expect(dialog.getByText(d.driver.missingId)).toBeVisible();
    await expect(dialog.getByRole("link", {name: d.driver.openEmployee})).toHaveAttribute("href", "/workforce/employee");
    await checkLayout(dialog, page);
    await dialog.getByText(d.driver.missingId).scrollIntoViewIfNeeded();
    await capture("internal-driver");
    await dialog.getByRole("button", {name: d.cancel, exact: true}).click();

    await page.goto("/shipping/trips");
    const filtered = page.waitForResponse(response => new URL(response.url()).pathname.endsWith("/drivers/options") &&
      new URL(response.url()).searchParams.get("affiliation") === "external");
    await page.getByRole("button", {name: s.trips.create, exact: true}).click();
    const affiliation = dialog.getByRole("combobox", {name: d.driverAffiliation});
    await expect(affiliation).toHaveCount(1);
    await dialog.getByRole("combobox", {name: d.savedDriver}).click();
    await filtered;
    await page.getByRole("option", {name: /Saved external/}).click();
    await expect(dialog.getByText(external.phone, {exact: true})).toBeVisible();
    await expect(dialog.getByText(external.identity_no, {exact: true})).toBeVisible();
    await expect(dialog.getByText(d.licenseExpired)).toBeVisible();
    await checkLayout(dialog, page);
    await dialog.getByText(d.licenseExpired).scrollIntoViewIfNeeded();
    await capture("trip-driver");
    // "New driver" from the trip opens the very same form as the directory (same five boxes, external only).
    await dialog.getByRole("button", {name: d.addDriver}).click();
    const quick = page.getByRole("dialog", {name: d.newDriver});
    await expect(quick.getByRole("region")).toHaveCount(5);
    await expect(quick.getByRole("textbox", {name: d.driverAffiliation})).toHaveValue(d.external);
    await checkLayout(quick, page);
    await quick.screenshot({path: file("trip-new-driver"), style: "nextjs-portal { visibility: hidden; }"});
    await quick.getByRole("button", {name: d.cancel, exact: true}).click();
    await affiliation.click();
    await page.getByRole("option", {name: d.internal, exact: true}).click();
    await expect(dialog.getByText(d.driver.internalDirectoryHint)).toBeVisible();
    await expect(dialog.getByText(external.identity_no, {exact: true})).toHaveCount(0);
  });
}
