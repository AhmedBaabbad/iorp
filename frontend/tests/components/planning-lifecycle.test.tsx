import {changeControl} from "./record-test-helpers";
// PROD-PLAN-003 planning UI: queue views, progress, allocation history, release and cancel.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import type { ReactNode } from "react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadMessages } from "@/i18n/messages";
import type { Demand, DemandItemAllocation } from "@/features/production-demands/api";
import type { ProductionOrderData } from "@/features/production-orders/types";

const api = vi.hoisted(() => ({ apiClient: vi.fn() }));
const nav = vi.hoisted(() => ({ replace: vi.fn(), search: "" }));
const perms = vi.hoisted(() => ({ granted: new Set<string>() }));

vi.mock("@/lib/api-client", async importOriginal => ({ ...(await importOriginal<object>()), apiClient: api.apiClient }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: nav.replace, push: vi.fn() }),
  usePathname: () => "/production/planning",
  useSearchParams: () => new URLSearchParams(nav.search),
}));
vi.mock("@/features/auth/permission-hooks", () => ({ usePermission: (code: string) => perms.granted.has(code) }));
vi.mock("@/components/layout/page-frame", () => ({ PageFrame: ({ title, children }: { title: string; children: ReactNode }) => <main><h1>{title}</h1>{children}</main> }));
vi.mock("@/features/work-centers", () => ({ getWorkCenters: () => Promise.resolve([]) }));

import { DemandList } from "@/features/production-demands/list";
import { DemandAllocations } from "@/features/production-demands/demand-allocations";
import { OrderAllocations } from "@/features/production-orders/components/OrderAllocations";

let messages: Record<string, unknown>;
let arabic: Record<string, unknown>;
beforeAll(async () => { messages = await loadMessages("en") as Record<string, unknown>; arabic = await loadMessages("ar") as Record<string, unknown>; });
beforeAll(() => {  // jsdom has no <dialog> methods; the allocation panel uses them
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
});
beforeEach(() => {
  api.apiClient.mockReset(); nav.replace.mockReset(); nav.search = "";
  perms.granted = new Set(["production:planning:read", "production:demands:read", "production:planning:release_allocation", "production:production_orders:cancel"]);
});
afterEach(cleanup);

function ui(node: ReactNode) {
  return render(<NextIntlClientProvider locale="en" messages={messages} timeZone="UTC">{node}</NextIntlClientProvider>);
}
function arabicUi(node: ReactNode) {
  return render(<NextIntlClientProvider locale="ar" messages={arabic} timeZone="UTC">{node}</NextIntlClientProvider>);
}

function allocation(overrides: Partial<DemandItemAllocation> = {}): DemandItemAllocation {
  return { id: "a1", production_order_id: "po1", production_order_number: "PO-2026-000001", production_order_status: "draft", allocated_quantity: "600.000",
           status: "active", created_at: "2026-09-26T10:00:00Z", released_at: null, release_reason: null, ...overrides };
}

function demand(overrides: Partial<Demand> = {}, item: Partial<Demand["items"][number]> = {}): Demand {
  return {
    id: "d1", demand_number: "PD-2026-000001", customer: { id: "c1", code: "C-1", name: "Acme Films" }, quote: null,
    request_date: "2026-09-20", requested_delivery_date: "2099-01-01", priority: "normal", status: "partially_planned", planning_sequence: null,
    notes: null, item_count: 1, total_quantity: "1000.000", quantities_by_unit: { kg: "1000.000" }, created_by: null,
    created_at: "2026-09-20T10:00:00Z", updated_at: "2026-09-20T10:00:00Z", total_required: "1000.000", total_allocated: "600.000",
    total_active_allocated: "600.000", total_released_allocated: "0", total_remaining: "400.000", allocation_percentage: "60", spec_summary: { width_mm: 12 },
    items: [{ id: "i1", line_no: 1, product_type: "film", target_spec_json: { width_mm: 12 }, required_quantity: "1000.000", unit: "kg", notes: null,
              allocated_quantity: "600.000", active_allocated_quantity: "600.000", released_allocated_quantity: "0", remaining_quantity: "400.000",
              planning_state: "partially_planned", allocations: [allocation()], ...item }],
    ...overrides,
  };
}

const page = (items: Demand[]) => ({ items, total: items.length, page: 1, page_size: 20 });
const planningCalls = () => api.apiClient.mock.calls.map(([path]) => String(path)).filter(path => path.startsWith("/production/planning/demands"));
const viewOf = (path: string) => new URLSearchParams(path.split("?")[1]).get("view");
const statusesOf = (path: string) => new URLSearchParams(path.split("?")[1]).getAll("statuses");

// The product catalogue (master data) is the only source of specification names.
const PRODUCTS = [
  { id: "p1", code: "P-001", key: "film", name_ar: "فيلم", name_en: "Film", active: true, properties: [
    { key: "thickness_mm", name_ar: "سماكة الشريط", name_en: "Strap thickness", kind: "number", unit: "mm" },
    { key: "color", name_ar: "اللون", name_en: "Color", kind: "choice", options: [{ value: "black", label_ar: "أسود", label_en: "Black" }] }] },
  { id: "p2", code: "P-002", key: "strap", name_ar: "شريط", name_en: "Strap", active: true, properties: [
    { key: "core_size", name_ar: "قطر الكور", name_en: "Core size", kind: "text" }] },
];

function routeApi(queue: (view: string | null, statuses: string[]) => Demand[]) {
  api.apiClient.mockImplementation((path: string) => {
    if (path.startsWith("/production/planning/demands")) return Promise.resolve(page(queue(viewOf(path), statusesOf(path))));
    if (path.startsWith("/production/demand-lookups/customers")) return Promise.resolve([]);
    if (path.startsWith("/masterdata/products")) return Promise.resolve(PRODUCTS);
    return Promise.resolve({});
  });
}

describe("planning queue", () => {
  it("formats a thickness interval in a planning column named by the product template",async()=>{
    routeApi(()=>[demand({spec_summary:{thickness_mm:{min:.7,max:.75}}})]);
    arabicUi(<DemandList planning/>);
    await screen.findByText('PD-2026-000001');
    expect(await screen.findByRole("columnheader",{name:"سماكة الشريط (مم)"})).toBeTruthy();
    expect(screen.getAllByText('0.70 – 0.75')).toHaveLength(1);
    expect(screen.queryByText('[object Object]')).toBeNull();
    expect(screen.queryByText(/thickness_mm/)).toBeNull();
  });
  it("names a value outside the product template by the catalogue, and a choice by its label, never by its key",async()=>{
    routeApi(()=>[demand({spec_summary:{thickness_mm:0.5,color:"black",core_size:"76"}})]);
    arabicUi(<DemandList planning/>);
    await screen.findByText('PD-2026-000001');
    expect(await screen.findByRole("columnheader",{name:"اللون"})).toBeTruthy();
    expect(screen.getByText("أسود")).toBeTruthy();
    expect(screen.getByRole("columnheader",{name:"مواصفات أخرى"})).toBeTruthy();
    expect(screen.getByText("قطر الكور")).toBeTruthy();
    expect(screen.queryByText(/black|core_size|color/)).toBeNull();
  });
  it("prints the planned and remaining unit in the screen's language",async()=>{
    routeApi(()=>[demand({items:[{...demand().items[0],unit:"roll"}]})]);
    arabicUi(<DemandList planning/>);
    await screen.findByText('PD-2026-000001');
    expect(screen.queryByText(/roll/)).toBeNull();
    expect(screen.getAllByText(/لفة/).length).toBeGreaterThan(0);
  });
  it("requests the active view by default so completed planning is hidden", async () => {
    const planned = demand({ id: "d2", demand_number: "PD-PLANNED", status: "planned", total_remaining: "0" });
    routeApi(view => (view === "active" ? [demand()] : [demand(), planned]));
    ui(<DemandList planning />);
    expect(await screen.findByText("PD-2026-000001")).toBeTruthy();
    expect(viewOf(planningCalls()[0])).toBe("active");
    expect(statusesOf(planningCalls()[0])).toEqual(["ready_for_planning", "partially_planned"]);
    expect(screen.queryByText("PD-PLANNED")).toBeNull();
  });

  it("shows partial progress and the remaining quantity", async () => {
    routeApi(() => [demand()]);
    ui(<DemandList planning />);
    expect(await screen.findByText("600 / 1000 kg planned")).toBeTruthy();
    expect(screen.getByText("400 kg remaining")).toBeTruthy();
    expect(Number(screen.getByRole("progressbar", { name: "Planning progress, line 1" }).getAttribute("value"))).toBe(60);
  });

  it("shows the chosen statuses from the server and offers allocation only for the queue", async () => {
    const planned = demand({ id: "d2", demand_number: "PD-PLANNED", status: "planned", total_remaining: "0" }, { remaining_quantity: "0", active_allocated_quantity: "1000" });
    routeApi((view, statuses) => (view === "active" ? [demand()] : [demand(), planned].filter(d => !statuses.length || statuses.includes(d.status))));
    perms.granted.add("production:planning:allocate"); perms.granted.add("production:production_orders:create");
    ui(<DemandList planning />);
    // The queue row and the allocation panel both name the demand.
    expect((await screen.findAllByText("Select demand items to allocate")).length).toBeGreaterThan(0);

    // Show fully planned demands as well: no longer the queue proper, so no allocation panel.
    const statuses = screen.getByRole("combobox", {name: "Statuses shown"});
    fireEvent.click(statuses);
    fireEvent.click(screen.getByRole("option", {name: "Planned"}));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(await screen.findByText("PD-PLANNED")).toBeTruthy();
    const last = planningCalls().at(-1)!;
    expect(viewOf(last)).toBe("all");
    expect(statusesOf(last)).toEqual(["ready_for_planning", "partially_planned", "planned"]);
    expect(nav.replace).toHaveBeenLastCalledWith("/production/planning?statuses=ready_for_planning%2Cpartially_planned%2Cplanned", { scroll: false });
    expect(screen.queryAllByText("Select demand items to allocate")).toHaveLength(0);

    fireEvent.click(statuses);
    fireEvent.click(screen.getByRole("option", {name: "Default"}));
    await waitFor(() => expect(viewOf(planningCalls().at(-1)!)).toBe("active"));
    expect(nav.replace).toHaveBeenLastCalledWith("/production/planning", { scroll: false });
  });

  it("opens links from the former tabs on the matching statuses", async () => {
    nav.search = "view=planned";
    routeApi(() => []);
    ui(<DemandList planning />);
    await waitFor(() => expect(planningCalls().length).toBeGreaterThan(0));
    expect(viewOf(planningCalls()[0])).toBe("all");
    expect(statusesOf(planningCalls()[0])).toEqual(["planned"]);
    expect(await screen.findByText(/No demands/)).toBeTruthy();
  });
});

describe("demand planning / allocations", () => {
  it("keeps returned quantities in their original unit after an item unit changes",()=>{
    ui(<DemandAllocations demand={demand({released_quantities_by_unit:{kg:"400.000"},total_released_allocated:"400.000"},
      {unit:"roll",released_quantities_by_unit:{kg:"400.000"},allocations:[allocation({status:"released",unit:"kg",allocated_quantity:"400.000"})]})}/>);
    expect(within(screen.getByLabelText("Planning summary")).getByText("400.000 kg")).toBeTruthy();
  });
  it("keeps released allocation history visible with its reason", () => {
    const released = allocation({ id: "a2", production_order_id: "po2", production_order_number: "PO-2026-000002", production_order_status: "cancelled",
                                  allocated_quantity: "400.000", status: "released", released_at: "2026-09-26T12:00:00Z", release_reason: "Customer withdrew" });
    ui(<DemandAllocations demand={demand({ total_released_allocated: "400.000" }, { allocations: [allocation(), released], released_allocated_quantity: "400.000" })} />);
    const history = screen.getByRole("table", { name: "Allocation history" });
    const rows = within(history).getAllByRole("row");
    expect(within(rows[1]).getByText("Active")).toBeTruthy();
    expect(within(rows[2]).getByText("Returned to planning")).toBeTruthy();
    expect(within(rows[2]).getByText("Customer withdrew")).toBeTruthy();
    expect(within(rows[1]).getByRole("button", { name: "Return to planning" })).toBeTruthy();
    expect(within(rows[2]).queryByRole("button", { name: "Return to planning" })).toBeNull();
    const summary = screen.getByLabelText("Planning summary");
    const releasedCell = within(summary).getByText("Returned to planning").nextElementSibling;
    expect(releasedCell?.textContent).toBe("400.000 kg");
  });

  it("releases with a reason and shows the updated remaining quantity", async () => {
    api.apiClient.mockResolvedValue({});
    const onChanged = vi.fn();
    const view = ui(<DemandAllocations demand={demand()} onChanged={onChanged} />);
    fireEvent.click(screen.getByRole("button", { name: "Return to planning" }));
    const dialog = screen.getByRole("dialog", { name: "Return allocation from PO-2026-000001 to planning" });
    const confirm = within(dialog).getByRole("button", { name: "Return to planning" });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    changeControl(within(dialog).getByLabelText("Reason"), { target: { value: "  Wrong line  " } });
    await act(async () => { fireEvent.click(confirm); });
    expect(api.apiClient).toHaveBeenCalledWith("/production/allocations/a1/release", { method: "POST", body: { reason: "Wrong line" } });
    expect(onChanged).toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Quantity returned to planning");

    const after = demand({ status: "ready_for_planning", total_active_allocated: "0", total_released_allocated: "600.000", total_remaining: "1000.000", allocation_percentage: "0" },
      { active_allocated_quantity: "0", released_allocated_quantity: "600.000", remaining_quantity: "1000.000", allocations: [allocation({ status: "released", released_at: "2026-09-26T12:00:00Z", release_reason: "Wrong line" })] });
    view.rerender(<NextIntlClientProvider locale="en" messages={messages} timeZone="UTC"><DemandAllocations demand={after} onChanged={onChanged} /></NextIntlClientProvider>);
    expect(screen.getByText(/Remaining quantity: 1000 kg/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Return to planning" })).toBeNull();
  });

  it("offers release while the order is in progress, not once it is completed", () => {
    // PROD-QUALITY-FIX-001: allocations follow the order's open/locked state, not whether execution started.
    ui(<DemandAllocations demand={demand({}, { allocations: [allocation({ production_order_status: "in_progress" })] })} />);
    expect(screen.getByRole("button", { name: "Return to planning" })).toBeTruthy();
    cleanup();
    ui(<DemandAllocations demand={demand({}, { allocations: [allocation({ production_order_status: "completed" })] })} />);
    expect(screen.queryByRole("button", { name: "Return to planning" })).toBeNull();
  });

  it("shows the server reason when a release is refused", async () => {
    const { ApiClientError } = await import("@/lib/api-client");
    api.apiClient.mockRejectedValue(new ApiClientError("conflict", 409, { detail: { code: "LAST_ACTIVE_ALLOCATION" } }));
    ui(<DemandAllocations demand={demand()} />);
    fireEvent.click(screen.getByRole("button", { name: "Return to planning" }));
    changeControl(screen.getByLabelText("Reason"), { target: { value: "x" } });
    await act(async () => { fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Return to planning" })); });
    expect(screen.getByRole("alert").textContent).toContain("last active allocation");
  });
});

describe("production order allocation sources", () => {
  function order(overrides: Partial<ProductionOrderData> = {}): ProductionOrderData {
    return {
      id: "po1", organization_id: "o1", production_order_number: "PO-2026-000001", work_center_id: "wc1", product_type: "film",
      planned_quantity: "600.000", unit: "kg", priority: "normal", status: "draft", planned_start_date: "2026-10-01", planned_end_date: "2026-10-02",
      created_by_user_id: "u1", created_at: "2026-09-26T10:00:00Z", updated_at: "2026-09-26T10:00:00Z", target_spec_json: null, notes: null,
      active_allocated_quantity: "600.000",
      allocations: [{ id: "a1", production_demand_id: "d1", production_demand_item_id: "i1", demand_number: "PD-2026-000001", customer_name: "Acme Films",
                      demand_item_line_no: 1, allocated_quantity: "600.000", unit: "kg", status: "active", allocated_at: "2026-09-26T10:00:00Z", released_at: null, release_reason: null }],
      ...overrides,
    };
  }

  it("keeps released sources visible after the order is cancelled", () => {
    const cancelled = order({ status: "cancelled", active_allocated_quantity: "0",
      allocations: [{ ...order().allocations[0], status: "released", released_at: "2026-09-26T12:00:00Z", release_reason: "Customer withdrew" }] });
    ui(<OrderAllocations order={cancelled} />);
    expect(screen.getByText("Returned to planning")).toBeTruthy();
    expect(screen.getByText("Customer withdrew")).toBeTruthy();
    expect(screen.getByRole("link", { name: "PD-2026-000001" })).toBeTruthy();
    // Cancelling is a status action now (OrderStatusPanel), not part of this section.
    expect(screen.queryByRole("button")).toBeNull();
  });
});
