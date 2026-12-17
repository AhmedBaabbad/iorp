import { expect, test } from "@playwright/test";
import {mockLogin} from "./fixtures/auth";
import ar from "../src/i18n/locales/ar/production.json";
import en from "../src/i18n/locales/en/production.json";

const order = {
  id: "weight-order", production_order_number: "PO-WEIGHT", product_type: "film", work_center_id: "wc",
  unit: "roll", planned_quantity: "650", status: "completed", priority: "normal",
  planned_start_date: "2026-10-01", planned_end_date: "2026-10-03", allocations: [], lines: [],
};

const weightLoss = {
  planned_weight_kg: "5735", scrap_weight_kg: "94", waste_weight_kg: "350", good_weight_kg: "6000",
  total_loss_kg: "444", remaining_weight_kg: "0", exceeds_planned_weight: true, excess_weight_kg: "709", excess_pct: "12.36",
  waste_pct: "6.10", total_loss_pct: "7.74", missing_items: [], waste_unconverted_count: 0,
  core_missing: false, default_core_weight_kg: "0.6",
  items: [["300", "10", "9.4", "2820", "94"], ["200", "8.5", "7.9", "1580", "0"], ["150", "9.5", "8.9", "1335", "0"]]
    .map(([planned_quantity, gross_unit_weight_kg, net_unit_weight_kg, planned_weight_kg, scrap_weight_kg], index) => ({
      id: `item-${index + 1}`, line_no: index + 1, unit: "roll", planned_quantity, gross_unit_weight_kg,
      core_weight_kg: "0.6", core_source: "default", net_unit_weight_kg, planned_weight_kg, scrap_weight_kg,
    })),
};

for (const locale of ["ar", "en"] as const) {
  test(`production weight loss fits the viewport in ${locale}`, async ({ page }, info) => {
    const messages = (locale === "ar" ? ar : en).results;
    const t = messages.weightLoss;
    const correction = { id: "c1", production_order_item_id: "item-1", line_no: 1, disposition: "scrap",
      quantity: "-1", unit: "roll", secondary_quantity: "-9.4", secondary_unit: "kg", counts_as_loss: true,
      entry_type: "correction", correction_reason: "Scale check", created_by_name: "Operator", created_at: "2026-10-04T12:00:00Z" };
    const result = { order, available: true, editable: true, locked: false, allocation_level: "none", items: [], totals: [],
      entries: [{ ...correction, id: "e1", quantity: "11", effective_quantity: "10", entry_type: "original", reason_code: "Trim",
        secondary_quantity: "103.4", notes: "Material check", corrections: [correction], actions: ["edit", "delete"] }],
      close_check: { ready: true, has_entries: true, missing_item_ids: [] }, actions: [], weight_loss: weightLoss, can_edit_core_weights: true,
    };
    let currentResult = result;
    await mockLogin(page);
    await page.context().addCookies([{ name: "IORP_LOCALE", value: locale, domain: "127.0.0.1", path: "/" }]);
    await page.route("**/api/v1/**", async route => {
      const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
      let data: unknown = [];
      if (path === "/auth/me") data = {
        id: "u1", organization_id: "org", organization_code: "TEST", organization_name: "UI test",
        organization_timezone: "UTC", full_name: "Browser tester", email: "tester@example.test", status: "active",
        is_organization_root: false, roles: [], permissions: ["production:production_orders:read", "production:results:read", "production:results:update"],
        preferred_locale: locale, effective_locale: locale,
        organization: { id: "org", name: "UI test", code: "TEST", has_logo: false, default_locale: locale },
      };
      else if (path === "/production/production-orders/weight-order") data = order;
      else if (path === "/production/production-orders/weight-order/result") data = currentResult;
      else if (path.endsWith("/result/core-weights")) {
        expect(route.request().postDataJSON().items).toEqual(weightLoss.items.map(item => ({ item_id: item.id, core_weight_kg: "0.5" })));
        data = result;
      }
      else if (path.includes("/notifications")) data = { items: [], total: 0, pages: 1, unread_count: 0, ack_required_count: 0, unread: 0, latest: [], pending_ack: [] };
      else if (path.includes("/signatures")) data = { items: [], signatures: [], requirements: [] };
      await route.fulfill({ json: data });
    });
    await page.goto("/production-orders/weight-order#result");
    await page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
    const panel = page.getByRole("region", { name: t.title });
    const barName = (used: string, excess: string) => t.bar.replace("{planned}", locale === "ar" ? "5,735 كجم" : "5,735 kg")
      .replace("{used}", used).replace("{excess}", excess);
    const suffix = locale === "ar" ? " كجم" : " kg";
    const bar = panel.getByRole("img", { name: barName(`6,444${suffix}`, `709${suffix}`) });
    await expect(bar).toBeVisible();
    await expect(panel.getByText(t.totalLossPct, { exact: true })).toBeVisible();
    await expect(panel.getByText("7.74%", { exact: true })).toBeVisible();
    const weightTable = panel.getByRole("table", { name: t.items });
    await expect(weightTable.getByRole("row")).toHaveCount(4);
    expect(await weightTable.evaluate(element => element.scrollWidth <= element.parentElement!.clientWidth + 1)).toBe(true);
    await expect(panel.getByRole("columnheader", { name: t.core, exact: true })).toBeVisible();
    await expect(panel.getByText(t.excess, { exact: true })).toBeVisible();
    await expect(panel.getByText(t.excessHint)).toBeVisible();
    await expect(panel.getByText(t.planMarker.replace("{kg}", `5,735${suffix}`))).toBeVisible();
    await expect(panel.getByRole("list", { name: t.legend }).getByRole("listitem")).toHaveCount(4);
    await expect(bar.locator("defs pattern")).toHaveCount(1);
    await expect(bar.locator('rect[fill^="url("]')).toHaveCount(1);
    await expect(panel.getByText(t.remaining, { exact: true })).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    await panel.screenshot({ path: info.outputPath(`weight-loss-over-${locale}.png`) });
    await panel.getByRole("button", { name: t.editCore }).click();
    const dialog = page.getByRole("dialog", { name: t.editCore });
    await dialog.getByRole("checkbox", { name: t.applyAll }).check();
    const inputs = dialog.getByRole("textbox");
    await inputs.first().fill("0.5");
    await expect(inputs.last()).toHaveValue("0.5");
    await dialog.screenshot({ path: info.outputPath(`core-editor-${locale}.png`) });
    await dialog.locator('button[type="submit"]').click();
    await expect(dialog).toHaveCount(0);
    const entries = page.getByRole("table", { name: messages.entriesLabel });
    await expect(entries.getByText("Scale check")).toBeVisible();
    const menu = entries.getByRole("button", { name: messages.entryMenu.replace("{line}", "1") });
    await menu.focus();
    await menu.press("ArrowDown");
    await expect(page.getByRole("menuitem", { name: messages.actions.edit })).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("menu")).toHaveCount(0);
    await expect(menu).toBeFocused();
    expect(await entries.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    await entries.screenshot({ path: info.outputPath(`result-entries-${locale}.png`) });

    currentResult = { ...result, weight_loss: { ...weightLoss, good_weight_kg: "5000", scrap_weight_kg: "54.5",
      total_loss_kg: "404.5", total_loss_pct: "7.05", remaining_weight_kg: "330.5", exceeds_planned_weight: false,
      excess_weight_kg: "0", excess_pct: "0",
      items: weightLoss.items.map(item => item.line_no === 1 ? { ...item, scrap_weight_kg: "54.5" } : item),
    } };
    await page.reload();
    const underBar = panel.getByRole("img", { name: barName(`5,404.5${suffix}`, `0${suffix}`) });
    await expect(underBar).toBeVisible();
    await expect(panel.getByText(t.remaining, { exact: true })).toBeVisible();
    await expect(panel.getByText(t.excess, { exact: true })).toHaveCount(0);
    await expect(underBar.locator('rect[fill^="url("]')).toHaveCount(0);
    await expect.poll(async () => (await underBar.locator('[data-segment="scrap"]').boundingBox())?.width ?? 0).toBeGreaterThanOrEqual(3.9);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
    await panel.screenshot({ path: info.outputPath(`weight-loss-under-${locale}.png`) });
  });
}
