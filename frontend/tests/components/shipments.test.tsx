// SHIP-001, SHIP-004: shipments — a delivery note for a registered or named customer, its transport, items and lifecycle;
// delivery outcomes (in part, not received, sent again) and returns against a delivery note.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadMessages } from "@/i18n/messages";
import { ApiClientError } from "@/lib/api-client";
import type { Shipment, ShipmentReturn } from "@/features/shipments/types";

const api = vi.hoisted(() => ({ apiClient: vi.fn() }));
const nav = vi.hoisted(() => ({ push: vi.fn() }));
const perms = vi.hoisted(() => ({ granted: new Set<string>() }));
// The organization's products (SHIP-PR1b): none by default, so a line's product is typed as text.
const catalog = vi.hoisted(() => ({ products: [] as unknown[] }));
vi.mock("@/features/masterdata/api", async importOriginal => ({ ...(await importOriginal<object>()), getProducts: () => Promise.resolve(catalog.products) }));
vi.mock("@/lib/api-client", async importOriginal => ({ ...(await importOriginal<object>()), apiClient: api.apiClient }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: nav.push, replace: vi.fn() }), usePathname: () => "/", useSearchParams: () => new URLSearchParams() }));
vi.mock("@/features/auth/permission-hooks", () => ({ usePermission: (code: string) => perms.granted.has(code),
  useHasAnyPermission: (codes: string[]) => codes.some(code => perms.granted.has(code)) }));
vi.mock("@/hooks/useFormatter", () => ({ useFormatter: () => ({ date: (v: string) => v, dateTime: (v: string) => v, number: (v: string) => v, quantity: (v: string, u?: string) => formatQuantity(v, u, "en") }) }));
vi.mock("@/components/layout/page-frame", () => ({ PageFrame: ({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) => <main><h1>{title}</h1>{action}{children}</main> }));

import { ReturnDetail } from "@/features/shipments/components/ReturnDetail";
import { ReturnForm } from "@/features/shipments/components/ReturnForm";
import { ReturnsList } from "@/features/shipments/components/ReturnsList";
import { ShipmentDetail } from "@/features/shipments/components/ShipmentDetail";
import { ShipmentForm } from "@/features/shipments/components/ShipmentForm";
import { OrderShippingBox } from "@/features/shipments/components/OrderShippingBox";
import { ShippingPoliciesPage } from "@/features/shipments/components/ShippingPoliciesPage";
import { formatQuantity } from "@/lib/formatters";
import { S } from "@/lib/shipping-permissions";
import { lineNet, grossKg } from "@/features/shipments/weights";
import { refreshCatalog } from "@/features/masterdata";

let en: Record<string, unknown>;
let ar: Record<string, unknown>;
beforeAll(async () => { await refreshCatalog(); en = await loadMessages("en") as Record<string, unknown>; ar = await loadMessages("ar") as Record<string, unknown>; });
beforeEach(() => { window.history.replaceState(null,"","/"); api.apiClient.mockReset(); nav.push.mockReset(); perms.granted = new Set(Object.values(S)); });
afterEach(cleanup);
const ui = (node: ReactNode, locale: "en" | "ar" = "en") =>
  render(<NextIntlClientProvider locale={locale} messages={locale === "en" ? en : ar} timeZone="UTC">{node}</NextIntlClientProvider>);
const sent = (path: string, method: string) => api.apiClient.mock.calls.find(([p, o]) => p === path && o?.method === method)?.[1]?.body;

function shipment(over: Partial<Shipment> = {}): Shipment {
  return { id: "s1", shipment_no: "DN-2026-0001", status: "draft", delivery_method: "factory_delivery", shipment_date: "2026-10-04", customer_id: "c1",
    customer_name: "UCIC Company", customer_reference: "UCIC-PO-77", consignee_name: null, consignee_phone: "+966551234567", consignee_email: null,
    notify_consignee: false, delivery_address: null, delivery_city: "Riyadh", location_url: null, driver_name: null, driver_phone: null, driver_id_no: null,
    vehicle_plate: null, vehicle_type: null, carrier_name: null, tracking_no: null, notes: null, dispatched_at: null, delivered_at: null,
    quantities: [{ unit: "roll", quantity: "120.000" }], weight_total_kg: "1200.000", actions: ["edit", "ready", "cancel"], created_at: "", ready_at: null,
    received_by_name: null, delivery_notes: null, cancel_reason: null,
    missing_details: ["driver_name", "vehicle_plate"], created_by_name: "Ahmed", dispatched_by_name: null, delivered_recorded_by_name: null,
    history: [{ action: "created", from_status: null, to_status: "draft", reason: null, actor_name: "Ahmed", at: "2026-10-04T08:00:00Z" }], updated_at: "",
    lines: [{ id: "l1", line_no: 1, description: "PP Strap black", width_mm: "5.000", thickness_mm: "0.350", quantity: "120.000", unit: "roll",
      weight: "1.200", weight_unit: "ton", production_order_no: null, delivered_quantity: null }],
    attempt: 1, open_returns: 0, close_reason: null, failed_at: null, gate_weight_kg: null, received_weight_kg: null, weight_check: null,
    returns: [], line_returns: {}, attachments: [], ...over };
}

const shippingPolicy = {require_sales_order: true, over_tolerance_pct: "5", under_tolerance_pct: "5", over_action: "warn", allow_quick_order: true};
const orderFulfilment = {id: "so", number: "ORD-2026-001", shipments: [{id: "s1", number: "DN-2026-0001", batch: 2}],
  items: [{id: "order-line", line_no: 1, product_type: "strap", spec_json: null, unit: "kg",
    ordered: "100.00", shipped: "10.125", planned: "0", remaining: "89.875", status: "open"}]};

describe("shipment sales order fulfilment", () => {
  it("picks an order item, locks product and unit, and submits an optional tolerance override", async () => {
    api.apiClient.mockImplementation(async (path: string, options?: {method?: string}) => {
      if (path.endsWith("/policies")) return shippingPolicy;
      if (path.includes("/lookups/customers")) return [{id: "c1", customer_code: "C1", name: "Customer"}];
      if (path.includes("/lookups/sales-orders")) return [orderFulfilment];
      if (options?.method === "POST" && path === "/shipping/shipments") return shipment();
      return [];
    });
    ui(<ShipmentForm />);
    fireEvent.focus(screen.getByRole("combobox", {name: "Customer"}));
    fireEvent.click(await screen.findByRole("option", {name: /Customer/}));
    fireEvent.click(screen.getByRole("button", {name: "Add from sales order"}));
    const picker = within(await screen.findByRole("dialog"));
    fireEvent.focus(picker.getByRole("combobox", {name: "Sales order"}));
    fireEvent.click(await picker.findByRole("option", {name: "ORD-2026-001"}));
    fireEvent.click(picker.getByRole("checkbox", {name: /ORD-2026-001/}));
    fireEvent.click(picker.getByRole("button", {name: "Add selected items"}));
    expect((screen.getByRole("textbox", {name: "Quantity"}) as HTMLInputElement).value).toBe("89.875");
    expect((screen.getByRole("textbox", {name: "Product"}) as HTMLInputElement).disabled).toBe(true);
    expect((screen.getByRole("combobox", {name: "Unit"}) as HTMLInputElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Quantity", {exact: true}), {target: {value: "100.001"}});
    fireEvent.click(await screen.findByRole("checkbox", {name: "Authorize excess quantity"}));
    fireEvent.change(screen.getByLabelText("Reason", {exact: true}), {target: {value: "Customer approval"}});
    fireEvent.click(screen.getByRole("button", {name: "Save draft"}));
    await waitFor(() => expect(sent("/shipping/shipments", "POST")?.lines[0]).toMatchObject({
      order_item_id: "order-line", quantity: "100.001", unit: "kg", override_reason: "Customer approval",
    }));
  });

  it("marks a selected imprecise quick-order item inline and disables creation", async () => {
    perms.granted.add("commercial:orders:create");
    perms.granted.add("commercial:orders:confirm");
    const base = shipment();
    api.apiClient.mockImplementation(async (path: string) => path.endsWith("/policies") ? shippingPolicy
      : path.endsWith("/s1") ? shipment({lines: [{...base.lines[0], product_type: "strap", quantity: "1.125", unit: "kg"}]}) : []);
    ui(<ShipmentForm shipmentId="s1" />);
    fireEvent.click(await screen.findByRole("button", {name: "Create quick sales order"}));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.click(dialog.getByRole("checkbox"));
    expect(dialog.getByRole("alert").textContent).toMatch(/at most two decimal places/);
    expect((dialog.getByRole("button", {name: "Create quick sales order"}) as HTMLButtonElement).disabled).toBe(true);
  });

  it("edits shipping policies and shows per-item balances and shipment batches", async () => {
    api.apiClient.mockImplementation(async (path: string, options?: {method?: string; body?: unknown}) => {
      if (path.endsWith("/policies")) return options?.body ?? shippingPolicy;
      if (path.endsWith("/fulfilment")) return orderFulfilment;
      return [];
    });
    ui(<><ShippingPoliciesPage /><OrderShippingBox orderId="so" /></>);
    fireEvent.change(await screen.findByLabelText("Over tolerance (%)"), {target: {value: "7.25"}});
    fireEvent.click(screen.getByRole("button", {name: "Save policies"}));
    await waitFor(() => expect(sent("/shipping/policies", "PUT")).toMatchObject({over_tolerance_pct: "7.25"}));
    const table = await screen.findByRole("table");
    const row = within(table).getAllByRole("row")[1];
    expect(row.textContent).toMatch(/10\.125/);
    expect(row.textContent).toMatch(/89\.875/);
    expect(within(row).getByText("Open")).toBeTruthy();
    expect(screen.getByRole("link", {name: "DN-2026-0001"}).getAttribute("href")).toBe("/shipments/s1");
    expect(screen.getByText(/Batch 2 of ORD-2026-001/)).toBeTruthy();
    expect(screen.getByRole("button", {name: "Close short"})).toBeTruthy();
  });
});

describe("shipment form", () => {
  it("fills a saved contact's fields and keeps them editable for this shipment; a saved driver stays bound",async()=>{
    perms.granted.add("shipping:directory:read");
    const contact={id:"contact",name:"Stored receiver",phone:"+966551234567",email:"receiver@example.com",notes:"Receives 7 am to 3 pm",active:true};
    const driver={id:"driver",name:"Stored driver",phone:"+966557654321",identity_no:"ID-1",affiliation:"external",active:true};
    api.apiClient.mockImplementation((path:string)=>Promise.resolve(path.includes("/lookups/customers")
      ?[{id:"c1",name:"Customer",customer_code:"C1"}]:path.includes("/customers/c1/contacts")?[contact]
      :path.includes("/drivers/options")?[{id:driver.id,name:driver.name,affiliation:driver.affiliation}]
      :path.includes("/drivers?")?{items:[driver],pages:1}:[]));
    ui(<ShipmentForm/>);
    fireEvent.focus(screen.getByRole("combobox",{name:"Customer"}));
    fireEvent.click(await screen.findByRole("option",{name:/Customer.*C1/}));
    fireEvent.focus(screen.getByRole("combobox",{name:"Saved contact"}));
    fireEvent.click(await screen.findByRole("option",{name:/Stored receiver/}));
    const name=screen.getByLabelText("Recipient") as HTMLInputElement, phone=screen.getByLabelText("Recipient phone") as HTMLInputElement;
    expect(name.value).toBe("Stored receiver");
    expect(phone.readOnly).toBe(false);
    expect(screen.getByText("Saved notes: Receives 7 am to 3 pm")).toBeTruthy();
    fireEvent.change(phone,{target:{value:"+966500000009"}});
    expect(screen.getByText(/Edited for this shipment only/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button",{name:"Restore saved"}));
    expect(phone.value).toBe("+966551234567");
    fireEvent.click(screen.getByRole("button",{name:"Unlink saved record — Saved contact"}));
    expect(name.value).toBe("Stored receiver");  // unlinking keeps what is typed
    expect((screen.getByRole("combobox",{name:"Saved contact"}) as HTMLInputElement).value).toBe("");
    fireEvent.focus(screen.getByRole("combobox",{name:"Saved driver"}));
    fireEvent.click(await screen.findByRole("option",{name:/Stored driver/}));
    expect((screen.getByLabelText("Driver") as HTMLInputElement).value).toBe("Stored driver");
    expect((screen.getByLabelText("Driver phone") as HTMLInputElement).readOnly).toBe(true);
    fireEvent.click(screen.getByRole("button",{name:"Enter manually for this transaction — Saved driver"}));
    expect((screen.getByLabelText("Driver") as HTMLInputElement).readOnly).toBe(false);
  });

  it("adds a new delivery site from the form, under the customer, and chooses it",async()=>{
    const created={id:"new-site",name:"North warehouse",address:"Road 9",country:"sa",city:"",location_url:null,active:true,notes:"Gate 2"};
    api.apiClient.mockImplementation((path:string,options?:{method?:string})=>Promise.resolve(
      options?.method==="POST"&&path.endsWith("/customers/c1/sites")?created
        :path.includes("/customers/c1/sites")?(api.apiClient.mock.calls.some(([p,o])=>p.endsWith("/customers/c1/sites")&&o?.method==="POST")?[created]:[])
        :path.includes("/lookups/customers")?[{id:"c1",name:"Customer",customer_code:"C1",country:"sa"}]:[]));
    ui(<ShipmentForm/>);
    fireEvent.focus(screen.getByRole("combobox",{name:"Customer"}));
    fireEvent.click(await screen.findByRole("option",{name:/Customer.*C1/}));
    expect(screen.getByText(/Before ready: choose the city/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Delivery address"),{target:{value:"Road 9"}});
    fireEvent.click(screen.getByRole("button",{name:"+ New site"}));
    const dialog=await screen.findByRole("dialog");
    expect((within(dialog).getByLabelText("Address *") as HTMLInputElement).value).toBe("Road 9");  // what was typed is offered
    fireEvent.change(within(dialog).getByLabelText("Name *"),{target:{value:"North warehouse"}});
    await act(async()=>{fireEvent.click(within(dialog).getByRole("button",{name:"Save and select"}));});
    expect(sent("/shipping/directory/customers/c1/sites","POST")).toMatchObject({name:"North warehouse",address:"Road 9",country:"sa"});
    await waitFor(()=>expect((screen.getByRole("combobox",{name:"Saved delivery site"}) as HTMLInputElement).value).toBe("North warehouse"));
    expect(screen.getByText("Saved notes: Gate 2")).toBeTruthy();
  });

  it("selects active defaults and keeps the chosen contact when a site changes or clears", async () => {
    const contacts = [
      { id: "default-contact", name: "Default receiver", is_default: true, active: true },
      { id: "manual-contact", name: "Chosen receiver", active: true },
      { id: "site-contact", name: "Site receiver", active: true },
      { id: "inactive", name: "Inactive default", is_default: true, active: false },
    ];
    const sites = [
      { id: "default-site", name: "Default site", address: "Default road address", city: "ae_other", city_other: "Custom city", country: "ae", location_url: "https://maps.example.test/default", is_default: true, active: true, contact_id: "site-contact" },
      { id: "other-site", name: "Other site", address: "Other road", active: true, contact_id: "site-contact" },
    ];
    api.apiClient.mockImplementation((path: string, options?: { method?: string }) => Promise.resolve(
      options?.method === "POST" ? shipment() : path.includes("/customers/c1/contacts") ? contacts
        : path.includes("/customers/c1/sites") ? sites : path.includes("/lookups/customers")
          ? [{ id: "c1", name: "Customer", customer_code: "C1" }] : []));
    ui(<ShipmentForm />);
    fireEvent.focus(screen.getByRole("combobox",{name:"Customer"}));
    fireEvent.click(await screen.findByRole("option",{name:/Customer.*C1/}));
    const contact = await screen.findByRole("combobox",{name:"Saved contact"}) as HTMLInputElement;
    const site = screen.getByRole("combobox",{name:"Saved delivery site"}) as HTMLInputElement;
    await waitFor(()=>expect(contact.value).toBe("Default receiver"));
    expect(site.value).toBe("Default site");
    expect((screen.getByLabelText("Delivery address") as HTMLTextAreaElement).value).toBe("Default road address");
    expect((screen.getByLabelText("City") as HTMLInputElement).value).toBe("Custom city");
    expect((screen.getByLabelText("Location link") as HTMLInputElement).value).toBe("https://maps.example.test/default");
    fireEvent.focus(contact);fireEvent.click(await screen.findByRole("option",{name:"Chosen receiver"}));
    fireEvent.focus(site);fireEvent.click(await screen.findByRole("option",{name:"Other site"}));
    expect(contact.value).toBe("Chosen receiver");
    fireEvent.click(screen.getByRole("button",{name:"Unlink saved record — Saved delivery site"}));
    expect(contact.value).toBe("Chosen receiver");
    expect((screen.getByLabelText("Delivery address") as HTMLTextAreaElement).value).toBe("Other road");  // the destination stays as typed
  });

  it("keeps recipient details unbound when the selected site's contact is unavailable",async()=>{
    const site={id:"site",name:"Delivery site",address:"Site road",active:true,contact_id:"inactive-contact"};
    api.apiClient.mockImplementation((path:string,options?:{method?:string})=>Promise.resolve(
      options?.method==="POST"?shipment():path.includes("/customers/c1/contacts")?[]
        :path.includes("/customers/c1/sites")?[site]:path.includes("/lookups/customers")
          ?[{id:"c1",name:"Customer",customer_code:"C1"}]:[]));
    ui(<ShipmentForm/>);
    fireEvent.focus(screen.getByRole("combobox",{name:"Customer"}));
    fireEvent.click(await screen.findByRole("option",{name:/Customer.*C1/}));
    fireEvent.change(screen.getByLabelText("Recipient"),{target:{value:"Manual receiver"}});
    fireEvent.change(screen.getByLabelText("Recipient phone"),{target:{value:"+966551234567"}});
    fireEvent.change(screen.getByLabelText("Recipient email"),{target:{value:"receiver@example.com"}});
    fireEvent.focus(screen.getByRole("combobox",{name:"Saved delivery site"}));
    fireEvent.click(await screen.findByRole("option",{name:"Delivery site"}));
    expect((screen.getByLabelText("Recipient") as HTMLInputElement).value).toBe("Manual receiver");
    expect((screen.getByLabelText("Recipient phone") as HTMLInputElement).value).toBe("+966551234567");
    expect((screen.getByLabelText("Recipient email") as HTMLInputElement).value).toBe("receiver@example.com");
    expect((screen.getByLabelText("Recipient") as HTMLInputElement).readOnly).toBe(false);
    expect((screen.getByRole("combobox",{name:"Saved contact"}) as HTMLInputElement).value).toBe("");
    fireEvent.change(await screen.findByRole("textbox", { name: "Product" }),{target:{value:"Strap"}});
    fireEvent.change(screen.getByLabelText("Quantity"),{target:{value:"1"}});
    fireEvent.change(screen.getByLabelText("Net weight per unit"),{target:{value:"2.5"}});
    await act(async()=>{fireEvent.click(screen.getByRole("button",{name:"Save draft"}));});
    expect(sent("/shipping/shipments","POST")).toMatchObject({customer_contact_id:null,delivery_site_id:"site",consignee_name:"Manual receiver"});
  });

  it("creates a delivery note for an unregistered, named customer with its transport and items", async () => {
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(o?.method === "POST" ? shipment() : []));
    ui(<ShipmentForm />);
    fireEvent.click(screen.getByLabelText("Unregistered customer"));
    fireEvent.change(screen.getByLabelText("Customer name"), { target: { value: "Walk-in buyer" } });
    fireEvent.change(screen.getByLabelText("Delivery method"), { target: { value: "pickup" } });
    fireEvent.change(screen.getByLabelText("Collected by"), { target: { value: "Fahad" } });
    fireEvent.change(screen.getByLabelText("Vehicle plate"), { target: { value: "أ ب ج 1234" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "Product" }), { target: { value: "PP Strap 15 mm" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "40" } });
    fireEvent.change(screen.getByLabelText("Net weight per unit"), { target: { value: "6.5" } });
    expect(screen.getByLabelText("Total net weight").textContent).toContain("260 kg");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save draft" })); });
    expect(sent("/shipping/shipments", "POST")).toMatchObject({ customer_id: null, customer_name: "Walk-in buyer", delivery_method: "pickup",
      driver_name: "Fahad", vehicle_plate: "أ ب ج 1234", notify_consignee: false,
      lines: [{ product_type: "PP Strap 15 mm", quantity: "40", unit: "roll", unit_net_weight: "6.5", weight_unit: "kg" }] });
    expect(nav.push).toHaveBeenCalledWith("/shipments/s1");
  });

  it("chooses a registered customer and shows the contacts it brings", async () => {
    api.apiClient.mockResolvedValue([{ id: "c1", customer_code: "C-1", name: "UCIC Company", phone: "0551234567", email: "orders@ucic.example", city: "Riyadh" }]);
    ui(<ShipmentForm />, "ar");
    fireEvent.focus(screen.getByRole("combobox",{name:"العميل"}));
    fireEvent.click(await screen.findByRole("option",{name:/UCIC Company.*C-1/}));
    expect(await screen.findByText(/0551234567 · orders@ucic.example/)).toBeTruthy();
    const save = screen.getByRole("button", { name: "حفظ المسودة" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);  // an item is still needed
    fireEvent.change(await screen.findByRole("textbox", { name: "المنتج" }), { target: { value: "PP Strap 5 mm" } });
    fireEvent.change(screen.getByLabelText("الكمية"), { target: { value: "120" } });
    fireEvent.change(screen.getByLabelText("الوزن الصافي للوحدة"), { target: { value: "10" } });
    expect(save.disabled).toBe(false);
  });
});

describe("shipment net and gross weights", () => {
  it("matches server half-even rounding at the stored three-decimal precision", () => {
    const base = { unit: "roll", weight_unit: "kg", unit_net_weight: "0.5" };
    expect(lineNet({ ...base, quantity: "1.001" })?.value).toBe(.5);
    expect(lineNet({ ...base, quantity: "1.003" })?.value).toBe(.502);
    expect(grossKg("0.5", "g")).toBe(0);
    expect(grossKg("1.5", "g")).toBe(.002);
  });
  it("previews two line nets, converts gross tons, and sends only per-unit input", async () => {
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(o?.method === "POST" ? shipment() : []));
    ui(<ShipmentForm />);
    fireEvent.click(screen.getByLabelText("Unregistered customer"));
    fireEvent.change(screen.getByLabelText("Customer name"), { target: { value: "Synthetic Customer" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "Product" }), { target: { value: "Synthetic band A" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText("Net weight per unit"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "Add item" }));
    fireEvent.change((await screen.findAllByRole("textbox", { name: "Product" }))[1], { target: { value: "Synthetic band B" } });
    fireEvent.change(screen.getAllByLabelText("Quantity")[1], { target: { value: "50" } });
    fireEvent.change(screen.getAllByLabelText("Net weight per unit")[1], { target: { value: "12" } });
    expect(screen.getByLabelText("Total net weight").textContent).toContain("1500 kg");
    fireEvent.change(screen.getByLabelText("Gross weight"), { target: { value: "1.6" } });
    fireEvent.change(screen.getByLabelText("Gross weight unit"), { target: { value: "ton" } });
    expect(screen.getByLabelText("Packaging and remainder").textContent).toContain("100");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save draft" })); });
    const body = sent("/shipping/shipments", "POST");
    expect(body).toMatchObject({ gross_weight: "1.6", gross_weight_unit: "ton", lines: [{ unit_net_weight: "9" }, { unit_net_weight: "12" }] });
    expect(body.lines.every((line: object) => !("weight" in line))).toBe(true);
  });

  it("hides per-unit weight for weighed quantities and rejects gross below net in the form", async () => {
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(o?.method === "POST" ? shipment() : []));
    ui(<ShipmentForm />);
    fireEvent.click(screen.getByLabelText("Unregistered customer"));
    fireEvent.change(screen.getByLabelText("Customer name"), { target: { value: "Synthetic Customer" } });
    fireEvent.change(await screen.findByRole("textbox", { name: "Product" }), { target: { value: "Synthetic weighed goods" } });
    fireEvent.change(screen.getByLabelText("Unit", { selector: "select" }), { target: { value: "kg" } });
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "900" } });
    expect(screen.queryByLabelText("Net weight per unit")).toBeNull();
    expect(screen.getByLabelText("Total net weight").textContent).toContain("900 kg");
    fireEvent.change(screen.getByLabelText("Gross weight"), { target: { value: "800" } });
    expect(screen.getAllByText("Needed to save").length).toBeGreaterThan(0);
    expect(screen.getByRole("alert").textContent).toBe("Gross weight cannot be below total net weight.");
    expect((screen.getByRole("button", { name: "Save draft" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Gross weight"), { target: { value: "1000" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save draft" })); });
    expect("unit_net_weight" in sent("/shipping/shipments", "POST").lines[0]).toBe(false);
  });

  it("shows a legacy net read-only and sends its line ID without a client-computed weight", async () => {
    api.apiClient.mockImplementation((path: string) => Promise.resolve(path === "/shipping/shipments/s1" ? shipment() : []));
    ui(<ShipmentForm shipmentId="s1" />);
    await screen.findByText(/PP Strap black/);
    expect((screen.getByLabelText("Net weight per unit") as HTMLInputElement).value).toBe("");
    expect(screen.getByLabelText("Line net weight").textContent).toContain("1.2");
    expect(screen.getByText(/Stored legacy line net weight/)).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save" })); });
    const item = sent("/shipping/shipments/s1", "PATCH").lines[0];
    expect(item).toMatchObject({ id: "l1", unit_net_weight: null });
    expect("weight" in item).toBe(false);
  });

  it.each(["quantity", "unit"])("requires unit net after changing a legacy %s and hides its stored net", async change => {
    const x = shipment();
    x.lines[0] = { ...x.lines[0], quantity: "100", weight: "900", weight_unit: "kg", unit_net_weight: null };
    api.apiClient.mockImplementation((path: string) => Promise.resolve(path === "/shipping/shipments/s1" ? x : []));
    ui(<ShipmentForm shipmentId="s1" />);
    await screen.findByText(/PP Strap black/);
    const input = screen.getByLabelText("Net weight per unit") as HTMLInputElement;
    expect(input.required).toBe(false);
    expect(screen.getByLabelText("Line net weight").textContent).toContain("900");
    if (change === "quantity") fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "50" } });
    else fireEvent.change(screen.getByLabelText("Unit", { selector: "select" }), { target: { value: "piece" } });
    expect(input.required).toBe(true);
    expect(screen.getByLabelText("Line net weight").textContent).toBe("—");
    expect(screen.queryByText(/Stored legacy line net weight/)).toBeNull();
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(input, { target: { value: "9" } });
    expect(screen.getByLabelText("Line net weight").textContent).toContain(change === "quantity" ? "450" : "900");
    expect((screen.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("preserves fractional unit net weight on the shipment detail", async () => {
    const x = shipment({ weight_total_kg: "100" });
    x.lines[0] = { ...x.lines[0], quantity: "40", weight: "100", unit_net_weight: "2.5", weight_unit: "kg" };
    api.apiClient.mockResolvedValue(x);
    ui(<ShipmentDetail shipmentId="s1" />);
    const heading = await screen.findByRole("columnheader", { name: "Net weight per unit" });
    const table = heading.closest("table")!;
    const index = within(table).getAllByRole("columnheader").indexOf(heading);
    const row = within(table).getAllByRole("row")[1];
    expect(within(row).getAllByRole("cell")[index].textContent).toBe("2.5 kg");
  });

  it("shows unit net, line net, gross, packaging and the gross matching reference", async () => {
    const x = shipment({ weight_total_kg: "900", gross_weight_kg: "1000", packaging_weight_kg: "100",
      received_weight_kg: "990", weight_check: { reference_kg: "1000", received_kg: "990", difference_kg: "-10", difference_pct: "-1", tolerance_pct: "1", within_tolerance: true } });
    x.lines[0] = { ...x.lines[0], quantity: "100", weight: "900", unit_net_weight: "9", weight_unit: "kg" };
    api.apiClient.mockResolvedValue(x);
    ui(<ShipmentDetail shipmentId="s1" />);
    await screen.findByRole("columnheader", { name: "Net weight per unit" });
    expect(screen.getByRole("columnheader", { name: "Line net weight" })).toBeTruthy();
    expect(screen.getByText("Packaging and remainder")).toBeTruthy();
    expect(screen.getByText("Gross weight")).toBeTruthy();
    expect(screen.getByText("Reference: entered gross weight.")).toBeTruthy();
  });
});

describe("shipment detail", () => {
  it("names the missing transport details and explains the server's refusal", async () => {
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => o?.method === "POST"
      ? Promise.reject(new ApiClientError("x", 400, { detail: { code: "METHOD_DETAILS_REQUIRED", fields: "driver_name,vehicle_plate" } }))
      : Promise.resolve(shipment()));
    ui(<ShipmentDetail shipmentId="s1" />, "ar");
    expect(await screen.findByText("لتجهيز الشحنة أكمل: اسم السائق، رقم اللوحة")).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "جاهزة للتحميل" })); });
    expect(screen.getByRole("alert").textContent).toBe("أكمل بيانات النقل: اسم السائق، رقم اللوحة");
  });

  it("dispatches, then confirms delivery with the receiver's name", async () => {
    const ready = shipment({ status: "ready", driver_name: "Saleh", vehicle_plate: "1234", missing_details: [], actions: ["reopen", "dispatch", "cancel"] });
    const left = { ...ready, status: "dispatched" as const, dispatched_at: "2026-10-04T09:00:00Z", actions: ["deliver" as const] };
    const done = { ...left, status: "delivered" as const, received_by_name: "Khalid", delivered_at: "2026-10-04T12:00:00Z", actions: [] };
    api.apiClient.mockImplementation((path: string) => Promise.resolve(path.endsWith("/dispatch") ? left : path.endsWith("/deliver") ? done : ready));
    ui(<ShipmentDetail shipmentId="s1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Record dispatch" }));
    const dialog = screen.getByRole("dialog", { name: "Record the dispatch" });
    expect(within(dialog).getByText(/Saleh — 1234/)).toBeTruthy();
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Record dispatch" })); });
    fireEvent.click(await screen.findByRole("button", { name: "Confirm delivery" }));
    const deliver = screen.getByRole("dialog", { name: "Confirm delivery" });
    fireEvent.change(within(deliver).getByLabelText("Received by"), { target: { value: "Khalid" } });
    await act(async () => { fireEvent.click(within(deliver).getByRole("button", { name: "Confirm" })); });
    expect(sent("/shipping/shipments/s1/deliver", "POST")).toEqual({ received_by_name: "Khalid", delivery_notes: null, lines: [], refusal_reason: null,
      refusal_details: null, received_weight: null, received_weight_unit: "kg" });
    expect(await screen.findByText("Delivered", { selector: "span" })).toBeTruthy();
  });

  it("hides what the user may not do", async () => {
    perms.granted = new Set([S.SHIPMENTS_READ]);
    api.apiClient.mockResolvedValue(shipment({ actions: [] }));
    ui(<ShipmentDetail shipmentId="s1" />);
    await screen.findByText("DN-2026-0001");
    expect(screen.queryByRole("button", { name: "Ready for loading" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Edit" })).toBeNull();
  });
});

describe("SHIP-PR1b: product lines, a pickup's destination and a driver's vehicles", () => {
  afterEach(async () => { catalog.products = []; await act(async () => { await refreshCatalog(); }); });

  it("names a line by its product and sends the product's specification", async () => {
    catalog.products = [{ id: "p1", code: "P1", key: "pp_strap", name_ar: "شريط ربط", name_en: "PP strap", active: true, kind: "finished", default_unit: "roll",
      properties: [{ key: "width", name_ar: "العرض", name_en: "Width", kind: "number", unit: "mm", required: false, options: null },
                   { key: "color", name_ar: "اللون", name_en: "Colour", kind: "choice", unit: null, required: false,
                     options: [{ value: "black", label_ar: "أسود", label_en: "Black" }] }] }];
    await act(async () => { await refreshCatalog(); });
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(o?.method === "POST" ? shipment() : []));
    ui(<ShipmentForm />);
    fireEvent.click(screen.getByLabelText("Unregistered customer"));
    fireEvent.change(screen.getByLabelText("Customer name"), { target: { value: "Walk-in buyer" } });
    expect(screen.queryByLabelText("Description")).toBeNull();
    expect(screen.queryByLabelText("Width (mm)")).toBeNull();
    await waitFor(() => expect((screen.getByRole("combobox", { name: "Product" }) as HTMLInputElement).disabled).toBe(false));
    fireEvent.focus(screen.getByRole("combobox", { name: "Product" }));
    fireEvent.click(await screen.findByRole("option", { name: "PP strap" }));
    fireEvent.change(await screen.findByLabelText("Width (mm)"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Colour"), { target: { value: "black" } });
    fireEvent.blur(screen.getByLabelText("Colour"));
    fireEvent.change(screen.getByLabelText("Quantity"), { target: { value: "10" } });
    fireEvent.change(screen.getByLabelText("Net weight per unit"), { target: { value: "2" } });
    expect(screen.getByText(/Line 1 — PP strap/)).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save draft" })); });
    const line = sent("/shipping/shipments", "POST").lines[0];
    expect(line).toMatchObject({ product_type: "pp_strap", spec_json: { width: 5, color: "black" }, quantity: "10" });
    expect("description" in line || "width_mm" in line).toBe(false);
  });

  it("keeps the destination for a pickup, as the declared destination", () => {
    api.apiClient.mockResolvedValue([]);
    ui(<ShipmentForm />);
    fireEvent.change(screen.getByLabelText("Delivery method"), { target: { value: "pickup" } });
    expect(screen.getByRole("heading", { name: "Declared destination" })).toBeTruthy();
    expect(screen.getByLabelText("Delivery address")).toBeTruthy();
    expect(screen.getByText("Before ready: choose the destination city.")).toBeTruthy();
  });

  it("brings the driver's vehicle at once, lists his other vehicles and links another one to him", async () => {
    const vehicles = [{ id: "v1", name: "Truck", plate: "ABC 1", vehicle_type: "truck" }, { id: "v2", name: "Van", plate: "XYZ 2", vehicle_type: "van" }];
    const driver = { id: "d1", name: "Saleh", affiliation: "external", default_vehicle_id: "v2", vehicles };
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(
      o?.method === "POST" && path === "/shipping/directory/drivers/d1/vehicles/v9" ? { ...driver, vehicles: [...vehicles, { id: "v9", name: "Other", plate: "OTH 9" }] }
        : path.startsWith("/shipping/directory/drivers/options") ? [driver]
        : path.startsWith("/shipping/directory/vehicles/options") ? [...vehicles, { id: "v9", name: "Other", plate: "OTH 9", vehicle_type: null }] : []));
    ui(<ShipmentForm />);
    fireEvent.focus(screen.getByRole("combobox", { name: "Saved driver" }));
    fireEvent.click(await screen.findByRole("option", { name: /Saleh/ }));
    expect((screen.getByLabelText("Vehicle plate") as HTMLInputElement).value).toBe("XYZ 2");  // his usual vehicle, typed at once
    const own = screen.getByRole("combobox", { name: "Driver's vehicle" });
    fireEvent.focus(own);
    fireEvent.click(await screen.findByRole("option", { name: /ABC 1/ }));
    expect((screen.getByLabelText("Vehicle plate") as HTMLInputElement).value).toBe("ABC 1");
    expect(screen.queryByRole("button", { name: "Link it to this driver" })).toBeNull();
    fireEvent.focus(own);
    fireEvent.click(await screen.findByRole("option", { name: "Another vehicle…" }));
    fireEvent.focus(screen.getAllByRole("combobox", { name: "Another vehicle…" }).at(-1)!);
    fireEvent.click(await screen.findByRole("option", { name: /OTH 9/ }));
    expect((screen.getByLabelText("Vehicle plate") as HTMLInputElement).value).toBe("OTH 9");
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Link it to this driver" })); });
    expect(api.apiClient).toHaveBeenCalledWith("/shipping/directory/drivers/d1/vehicles/v9", { method: "POST" });
    expect(screen.queryByRole("button", { name: "Link it to this driver" })).toBeNull();
  });
});

describe("shipment lines", () => {
  it("has per-unit net and gross weights without packaging detail fields", async () => {
    api.apiClient.mockResolvedValue([]);
    ui(<ShipmentForm />, "ar");
    for (const label of ["المنتج", "الكمية", "الوزن الصافي للوحدة", "الوزن الإجمالي"]) expect(screen.getByLabelText(label)).toBeTruthy();
    for (const gone of ["الوزن الصافي", "عدد العبوات", "نوع العبوة", "رقم الدفعة"]) expect(screen.queryByLabelText(gone)).toBeNull();
    const unit = screen.getByLabelText("الوحدة", { selector: "select" });
    for (const name of ["لفة", "كيلوجرام (كجم)", "طن", "طبلية", "متر طولي (م.ط)", "قطعة"]) expect(within(unit).getByRole("option", { name })).toBeTruthy();
    const weight = screen.getByLabelText("وحدة الوزن", { selector: "select" }) as HTMLSelectElement;
    expect(Array.from(weight.options).map(o => o.value).filter(Boolean)).toEqual(["g", "kg", "ton", "lb", "oz"]);
    expect(weight.value).toBe("kg");
  });

  it("shows width, thickness and the weight with its unit on the detail", async () => {
    api.apiClient.mockResolvedValue(shipment());
    ui(<ShipmentDetail shipmentId="s1" />, "ar");
    expect(await screen.findByText("0.35")).toBeTruthy();
    expect(screen.getByText("1.2 طن")).toBeTruthy();
    expect(screen.getAllByText("120 لفة").length).toBeGreaterThan(0);
    expect(screen.getAllByText("1,200 كجم").length).toBeGreaterThan(0);
  });
});

const onTheRoad = (over: Partial<Shipment> = {}) => shipment({ status: "dispatched", driver_name: "Saleh", vehicle_plate: "1234", missing_details: [],
  dispatched_at: "2026-10-04T09:00:00Z", actions: ["deliver", "fail"], ...over });

describe("delivery outcomes", () => {
  it("records a partial delivery: the refused quantity and why", async () => {
    api.apiClient.mockResolvedValue(onTheRoad());
    ui(<ShipmentDetail shipmentId="s1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm delivery" }));
    const dialog = screen.getByRole("dialog", { name: "Confirm delivery" });
    fireEvent.change(within(dialog).getByLabelText("Received by"), { target: { value: "Khalid" } });
    fireEvent.change(within(dialog).getByLabelText("Received 1"), { target: { value: "100" } });
    expect(within(dialog).getByText("Refused: 1: 20 roll. It comes back under a return note.")).toBeTruthy();
    const confirm = within(dialog).getByRole("button", { name: "Confirm" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);  // the reason is required
    fireEvent.change(within(dialog).getByLabelText("Why was part refused?"), { target: { value: "quality_issue" } });
    fireEvent.change(within(dialog).getByLabelText("Weight received (customer weighbridge, optional)"), { target: { value: "1180" } });
    await act(async () => { fireEvent.click(confirm); });
    expect(sent("/shipping/shipments/s1/deliver", "POST")).toEqual({ received_by_name: "Khalid", delivery_notes: null,
      lines: [{ line_id: "l1", delivered_quantity: "100" }], refusal_reason: "quality_issue", refusal_details: null, received_weight: "1180", received_weight_unit: "kg" });
  });

  it("records a failed delivery with its reason", async () => {
    api.apiClient.mockResolvedValue(onTheRoad());
    ui(<ShipmentDetail shipmentId="s1" />, "ar");
    fireEvent.click(await screen.findByRole("button", { name: "لم تُستلم — راجعة" }));
    const dialog = screen.getByRole("dialog", { name: "لم تُستلم" });
    fireEvent.change(within(dialog).getByLabelText("السبب"), { target: { value: "site_closed" } });
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "تسجيل" })); });
    expect(sent("/shipping/shipments/s1/fail", "POST")).toEqual({ reason: "site_closed", details: null });
  });

  it("explains a returning note, then sends it again under the same number with another driver", async () => {
    const coming = onTheRoad({ status: "returned", actions: [], returns: [{ id: "r1", return_no: "RT-2026-0003", kind: "delivery", status: "approved",
      reason: "site_closed", attempt: 1, requested_at: "" }] });
    api.apiClient.mockResolvedValueOnce(coming);
    const first = ui(<ShipmentDetail shipmentId="s1" />, "ar");
    expect(await screen.findByText("لم تُستلم: البضاعة راجعة بالمرتجع RT-2026-0003. استلمها في المصنع ثم أعد إرسال الإشعار أو أغلقه.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "RT-2026-0003" }).getAttribute("href")).toBe("/shipment-returns/r1");
    first.unmount();
    const back = { ...coming, actions: ["reschedule", "close"] as Shipment["actions"], returns: [{ ...coming.returns[0], status: "received" as const }] };
    api.apiClient.mockResolvedValue(back);
    ui(<ShipmentDetail shipmentId="s1" />);
    expect(await screen.findByText(/The goods are back at the factory/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Send again" }));
    const dialog = screen.getByRole("dialog", { name: "Send the note again" });
    expect(within(dialog).getByText(/attempt 2/)).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText("Driver"), { target: { value: "Fahad" } });
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Ready for loading" })); });
    expect(sent("/shipping/shipments/s1/reschedule", "POST")).toMatchObject({ driver_name: "Fahad", vehicle_plate: "1234", delivery_method: "factory_delivery" });
  });

  it("shows the weight check and keeps the signed note", async () => {
    api.apiClient.mockResolvedValue(onTheRoad({ status: "delivered", actions: ["return"], gate_weight_kg: "1420.000", received_weight_kg: "1395.000",
      weight_check: { reference_kg: "1420.000", received_kg: "1395.000", difference_kg: "-25.000", difference_pct: "-1.76", tolerance_pct: "1.00", within_tolerance: false },
      attachments: [{ id: "a1", kind: "proof_of_delivery", file_name: "signed.pdf", content_type: "application/pdf", size_bytes: 9, uploaded_by_name: "Ahmed", uploaded_at: "" }] }));
    ui(<ShipmentDetail shipmentId="s1" />);
    expect(await screen.findByText("Outside the tolerance (1%) — check with the customer")).toBeTruthy();
    expect(screen.getByText("signed.pdf")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Register a customer return" }).getAttribute("href")).toBe("/shipment-returns/new?shipment=s1");
  });
});

function customerReturn(over: Partial<ShipmentReturn> = {}): ShipmentReturn {
  return { id: "r1", return_no: "RT-2026-0001", kind: "customer", status: "requested", shipment_id: "s1", shipment_no: "DN-2026-0001", attempt: 1,
    customer_id: "c1", customer_name: "UCIC Company", reason: "quality_defect", responsibility: "factory", customer_reference: "RMA-9", requested_at: "",
    is_late: false, received_at: null, quantities: [{ unit: "roll", quantity: "20.000" }], weight_kg: "200.000", actions: ["approve", "reject", "cancel"],
    quality_required: false, quality_status: null, quality: null,
    details: null, carrier_claim_ref: null, delivery_method: "factory_delivery", delivered_at: null, decided_at: null, decision_note: null, receipt_notes: null,
    cancel_reason: null, received_weight_kg: null, created_by_name: "Ahmed", decided_by_name: null, received_by_name: null, history: [], attachments: [],
    lines: [{ id: "rl1", shipment_line_id: "l1", line_no: 1, description: "PP Strap black", width_mm: "5.000", thickness_mm: "0.350", unit: "roll",
      weight_unit: "kg", production_order_no: "PO-2026-000014", quantity: "20.000", weight: "200.000", received_quantity: null, received_weight: null }],
    updated_at: "", ...over };
}

describe("returns", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-10-15T12:00:00Z"));
  });
  afterEach(() => { vi.useRealTimers(); });
  it("registers a customer return against a delivered note, up to what may still be returned", async () => {
    const note = shipment({ status: "delivered", actions: ["return"], delivered_at: new Date().toISOString(),
      line_returns: { l1: { returned: "0.000", returnable: "120.000" } } });
    api.apiClient.mockImplementation((path: string, o?: { method?: string }) => Promise.resolve(
      o?.method === "POST" ? customerReturn() : path === "/shipping/settings" ? { return_window_days: 30 } : note));
    ui(<ReturnForm shipmentId="s1" />);
    const quantity = await screen.findByLabelText("Quantity to return 1");
    const create = screen.getByRole("button", { name: "Register the return" }) as HTMLButtonElement;
    fireEvent.change(quantity, { target: { value: "150" } });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "quality_defect" } });
    expect(create.disabled).toBe(true);
    fireEvent.change(quantity, { target: { value: "20" } });
    await act(async () => { fireEvent.click(create); });
    expect(sent("/shipping/returns", "POST")).toEqual({ shipment_id: "s1", reason: "quality_defect", details: null, customer_reference: "UCIC-PO-77",
      carrier_claim_ref: null, lines: [{ shipment_line_id: "l1", quantity: "20", weight: null }] });
    expect(nav.push).toHaveBeenCalledWith("/shipment-returns/r1");
  });

  it("approves a late return only with a note, and receives what actually arrived", async () => {
    api.apiClient.mockResolvedValue(customerReturn({ is_late: true }));
    const first = ui(<ReturnDetail returnId="r1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const approve = screen.getByRole("dialog", { name: "Approve the return" });
    expect(within(approve).getByText("A late return: write why it is accepted.")).toBeTruthy();
    expect((within(approve).getByRole("button", { name: "Approve" }) as HTMLButtonElement).disabled).toBe(true);
    first.unmount();
    api.apiClient.mockResolvedValue(customerReturn({ status: "approved", actions: ["receive", "cancel"] }));
    ui(<ReturnDetail returnId="r1" />);
    fireEvent.click(await screen.findByRole("button", { name: "Receive at the factory" }));
    const dialog = screen.getByRole("dialog", { name: "Receive the returned goods" });
    fireEvent.change(within(dialog).getByLabelText("Received 1"), { target: { value: "18" } });
    expect((within(dialog).getByLabelText("Send to quality") as HTMLInputElement).disabled).toBe(true);  // a quality reason
    await act(async () => { fireEvent.click(within(dialog).getByRole("button", { name: "Received" })); });
    expect(sent("/shipping/returns/r1/receive", "POST")).toEqual({ notes: null, send_to_quality: true,
      lines: [{ return_line_id: "rl1", received_quantity: "18", received_weight: "200" }] });
  });

  it("lists returns with their delivery note, kind and responsibility", async () => {
    api.apiClient.mockResolvedValue([customerReturn({ kind: "delivery", reason: "customer_refused", responsibility: "customer", status: "approved" })]);
    ui(<ReturnsList />, "ar");
    expect(await screen.findByRole("link", { name: "RT-2026-0001" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "DN-2026-0001" }).getAttribute("href")).toBe("/shipments/s1");
    for (const text of ["مرتجع قبل الاستلام", "رفض العميل الاستلام", "العميل", "معتمد — بانتظار الاستلام"]) expect(screen.getAllByText(text).length).toBeGreaterThan(0);
  });
});
