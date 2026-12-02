"use client";
import {RecordCombobox} from "@/components/ui/RecordCombobox";
import { useCustomerNames } from "@/features/customers/use-customer-names";
import {useUnitLabel} from "@/components/UnitLabel";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Dialog } from "@/components/ui/Dialog";
import { formatDateTime } from "@/lib/formatters";
import type { Locale } from "@/i18n/config";
import { usePermission } from "@/features/auth/permission-hooks";
import { demandsApi } from "@/features/production-demands/api";
import { ArrangementTable, type ArrangedLine } from "@/features/production-demands/arrangement-table";
import { lifecycleErrorCode } from "@/features/production-demands/planning-lifecycle";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import { addOrderAllocation, changeAllocationQuantity, completeAllocation, getEligibleDemandItems, type EligibleDemandItem } from "../api/production-orders-api";
import type { ProductionOrderData } from "../types";
import s from "@/features/production-demands/demands.module.css";
import { P } from "@/lib/production-permissions";
import {ExtendEndFields,scheduleOverdue,schedulingError,useOrderExtension} from "./OrderReschedule";

type Allocation = ProductionOrderData["allocations"][number];
const QUANTITY = /^\d+(\.\d{1,3})?$/;

// Order lines grouped by specification; an open order's allocations (draft, released, in progress, on hold) can be changed here.
export function OrderLines({ order, onChanged }: { order: ProductionOrderData; onChanged?: () => void }) {
  const unitText = useUnitLabel();
  const t = useTranslations("production.allocation");
  const d = useTranslations("production.demands");
  const canAllocate = usePermission(P.PLANNING_ALLOCATE);
  const canRelease = usePermission(P.PLANNING_RELEASE_ALLOCATION);
  const canComplete = usePermission(P.ORDERS_MANAGE_ITEMS);
  const locale = useLocale() as Locale;
  const canReschedule=usePermission(P.ORDERS_UPDATE),scheduleText=useTranslations("production.productionOrders.reschedule");
  const extension=useOrderExtension(order,()=>onChanged?.());
  // The server says whether allocations are open; adding/changing and releasing each need their own permission.
  const open = Boolean(order.allocation_open);
  const editing = open && canAllocate;
  const releasing_allowed = open && canRelease;
  const completing_allowed = open && canComplete;
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [releasing, setReleasing] = useState<Allocation | null>(null);
  const [completing, setCompleting] = useState<Allocation | null>(null);
  const [candidates, setCandidates] = useState<EligibleDemandItem[]>([]);
  const customerName = useCustomerNames([...order.allocations.map(a => a.customer_id), ...candidates.map(row => row.customer_id)]);
  const [search, setSearch] = useState("");
  const [searching, setSearching] = useState(false);
  const [addItem, setAddItem] = useState("");
  const [addQuantity, setAddQuantity] = useState("");

  const byId = useMemo(() => new Map(order.allocations.map(a => [a.id, a])), [order.allocations]);
  // Open items stay on top; an item confirmed complete moves, for good, to the completed items below.
  const arranged = (done: boolean): ArrangedLine[] => (order.lines ?? []).map(line => ({
    key: line.id, line_no: line.line_no, target_spec_json: line.target_spec_json, planned_quantity: line.planned_quantity, unit: line.unit,
    allocations: line.allocation_ids.map(id => byId.get(id)).filter((a): a is Allocation => Boolean(a) && Boolean(a!.completed_at) === done).map(a => ({
      key: a.id, customer_id: a.customer_id, customer_name: a.customer_name, demand_number: a.demand_number, demand_item_line_no: a.demand_item_line_no, allocated_quantity: a.allocated_quantity, status: a.status,
      addedAfterStart: Boolean(a.added_after_start), completed: a.completed_at ? t("completedOn", { date: formatDateTime(a.completed_at, locale) }) : undefined })),
  })).filter(line => line.allocations.length > 0 || (!done && !order.lines?.find(source => source.id === line.key)?.allocation_ids.length));
  const lines = arranged(false), completedLines = arranged(true);
  const completedCount = completedLines.reduce((sum, line) => sum + line.allocations.length, 0);

  // Demand items that could join this order (same product and unit, quantity left, not in it yet): the server searches
  // every demand and answers the first matches, so a demand far down the queue is found by its number or customer.
  useEffect(() => {
    if (!editing) return;
    let active = true;
    setSearching(true);
    const timer = setTimeout(() => {
      getEligibleDemandItems(order.id, search.trim()).then(found => { if (active) setCandidates(found); })
        .catch(() => { if (active) setCandidates([]); }).finally(() => { if (active) setSearching(false); });
    }, search ? 250 : 0);
    return () => { active = false; clearTimeout(timer); };
  }, [editing, order.id, order.allocations, search]);
  const options = candidates.map(item => ({ id: item.production_demand_item_id, remaining: item.remaining_quantity,
    label: `${customerName(item.customer_id, item.customer_name)} · ${item.demand_number} · ${d("lineNo")} ${item.line_no} — ${t("remaining")}: ${item.remaining_quantity} ${unitText(item.unit)}` }));
  const chosen = useMemo(() => options.find(o => o.id === addItem), [options, addItem]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError(null);
    try { await action(); setDrafts({}); onChanged?.(); return true; }
    catch (e) { setError(e); return false; }
    finally { setBusy(false); }
  }
  async function add(event: FormEvent) {
    event.preventDefault();
    if (!addItem || !QUANTITY.test(addQuantity)) return;
    if (await run(async()=>{await extension.beforeAttach();return addOrderAllocation(order.id, addItem, addQuantity);} )) { setAddItem(""); setAddQuantity(""); }
  }

  if (!lines.length && !completedLines.length && !editing) return null;
  const hint = !editing ? t("arrangementHint") : order.editable ? t("orderLinesEditHint") : t("orderLinesStartedHint");
  return <section className={s.panel}><h2>{t("orderLines")}</h2>
    <p className={s.muted}>{hint}</p>
    {Boolean(error) && <p role="alert" className={s.error}>{schedulingError(error,scheduleText,()=>{const code=lifecycleErrorCode(error);return t(`errors.${t.has(`errors.${code}`)?code:"request_failed"}`);})}</p>}
    <ArrangementTable lines={lines} caption={t("orderLines")}
      quantityCell={editing ? (a, line) => a.status === "released" ? `${a.allocated_quantity} ${unitText(line.unit)}` : (() => {
        const value = drafts[a.key] ?? a.allocated_quantity;
        const changed = value !== a.allocated_quantity;
        return <span className={s.actions}>
          <input aria-label={`${t("quantity")} ${a.demand_number} ${a.demand_item_line_no}`} type="number" min="0.001" step="0.001" value={value} disabled={busy}
            onChange={e => setDrafts(old => ({ ...old, [a.key]: e.target.value }))} /> {unitText(line.unit)}
          {changed && <button type="button" className={`${s.button} ${s.primary}`} disabled={busy || !QUANTITY.test(value) || Number(value) <= 0}
            onClick={() => run(() => changeAllocationQuantity(a.key, value))}>{t("saveQuantity")}</button>}
        </span>;
      })() : undefined}
      actionsCell={releasing_allowed || completing_allowed ? a => a.status === "released" ? null : <span className={s.actions}>
        {completing_allowed && <button type="button" className={`${s.button} ${s.success}`} disabled={busy} onClick={() => setCompleting(byId.get(a.key) ?? null)}>✓ {t("complete")}</button>}
        {releasing_allowed && <button type="button" className={s.button} disabled={busy} onClick={() => setReleasing(byId.get(a.key) ?? null)}>{t("removeFromOrder")}</button>}
      </span> : undefined} />
    {completedCount > 0 && <section className={s.completedSection} aria-label={t("completedItems")}>
      <h3><span className={s.doneMark} aria-hidden="true">✓</span>{t("completedItems")} ({completedCount})</h3>
      <p className={s.muted} style={{ marginTop: 0 }}>{t("completedHint")}</p>
      <ArrangementTable lines={completedLines} caption={t("completedItems")} />
    </section>}
    {editing && <form className={s.toolbar} onSubmit={add} aria-label={t("addDemand")} style={{ marginTop: 16 }}>
      <label className={s.field}>{t("addDemand")}
        <RecordCombobox onSearch={setSearch} loading={searching} aria-label={t("addDemand")} value={addItem} disabled={busy} onChange={e => { setAddItem(e); setAddQuantity(options.find(o => o.id === e)?.remaining ?? ""); }}>
          <option value="">{searching ? t("searching") : options.length ? t("selectDemandItem") : search.trim() ? t("noMatches") : t("noCandidates")}</option>
          {/* The chosen item stays listed while another search runs. */}
          {addItem && !chosen && <option value={addItem}>{t("chosenItem")}</option>}
          {options.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
        </RecordCombobox>
      </label>
      <label className={s.field}>{t("quantity")}<input type="number" min="0.001" step="0.001" value={addQuantity} disabled={busy || !addItem} onChange={e => setAddQuantity(e.target.value)} /></label>
      {canReschedule&&scheduleOverdue(order)&&<fieldset disabled={busy} style={{border:0,padding:0,minWidth:0}}><ExtendEndFields order={order} extension={extension}/></fieldset>}
      <button className={`${s.button} ${s.primary}`} disabled={busy || !addItem || !QUANTITY.test(addQuantity) || Number(addQuantity) <= 0}>{t("addToOrder")}</button>
    </form>}
    {completing && <Dialog title={t("completeTitle")} role="alertdialog" size="sm" busy={busy} onClose={() => setCompleting(null)}
      footer={<>
        <button type="button" className={s.button} disabled={busy} onClick={() => setCompleting(null)}>{t("completeCancel")}</button>
        <button type="button" className={`${s.button} ${s.success}`} disabled={busy}
          onClick={() => void run(() => completeAllocation(completing.id)).then(() => setCompleting(null))}>✓ {t("completeConfirm")}</button>
      </>}>
      <p style={{ margin: 0, fontWeight: 600 }}>{t("completeQuestion")}</p>
      <p style={{ margin: 0 }}>{customerName(completing.customer_id, completing.customer_name)} · {completing.demand_number} · {d("lineNo")} {completing.demand_item_line_no}
        {" — "}{completing.allocated_quantity} {unitText(completing.unit)}</p>
      <p className={s.muted} style={{ margin: 0 }}>{t("completeHint")}</p>
    </Dialog>}
    {releasing && <ReasonDialog title={t("releaseTitle", { order: order.production_order_number })} description={t("releaseHint")} confirmLabel={t("release")} busy={busy}
      onClose={() => setReleasing(null)}
      onConfirm={reason => run(() => demandsApi.releaseAllocation(releasing.id, reason)).then(() => setReleasing(null))} />}
  </section>;
}
