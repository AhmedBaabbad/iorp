"use client";
import {RecordHistory} from "@/components/RecordHistory";
import { useCustomerNames } from "@/features/customers/use-customer-names";
import { formatSpecification, formatThickness } from "@/lib/spec-value";

import { DriverAffiliation } from "@/features/reference-directory/DirectorySelect";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {TransportDialog} from "./TripTransportDialog";
import {createTrip} from "../trips";
import { MapLink } from "@/components/MapLink";
import { useTranslations, useLocale } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";

import { UnitSelect } from "@/components/forms/UnitSelect";
import { FormBox, boxStyles as box } from "./FormBox";
import { PageFrame } from "@/components/layout/page-frame";
import { usePermission } from "@/features/auth/permission-hooks";
import { Dialog as OverrideDialog } from "@/components/ui/Dialog";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { S } from "@/lib/shipping-permissions";
import {
  cancelShipment, closeShipment, deliverShipment, downloadDeliveryNote, failShipment, getShipment, readyShipment, reopenShipment,
  rescheduleShipment, type DeliverBody, type RescheduleBody,
} from "../api";
import { DECIMAL, shippingErrorMessage, todayIso } from "../shipping-errors";
import { DELIVERY_REASONS, type DeliveryReason, type Shipment } from "../types";
import { Attachments } from "./Attachments";
import { ReturnStatusBadge, ShipmentStatusBadge } from "./ShipmentStatusBadge";
import { useListName, useProductName, useProducts } from "@/features/masterdata";

import { joinList } from "@/lib/utils";
function Item({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt className={s.muted}>{label}</dt><dd style={{ margin: "4px 0 0", overflowWrap: "anywhere" }}>{children}</dd></div>;
}

const LEFT = ["dispatched", "returned", "delivered", "partially_delivered", "not_delivered"];
type Dialog = "create_trip" | "deliver" | "fail" | "reschedule" | "close" | "cancel";
type LimitLine = {line_id: string; ordered: string; shipped: string; this_shipment: string; limit: string};

// One delivery note: its parties, transport and lines, the next lifecycle step, what came back, the proof of delivery,
// the PDF and the history.
export function ShipmentDetail({ shipmentId }: { shipmentId: string }) {
  const d = useTranslations("directory");
  const t = useTranslations("shipping");
  const f = useTranslations("shipping.fulfilment");
  const trips = useTranslations("shipping.trips");
  const router = useRouter();
  const canReadTrip = usePermission(S.TRIPS_READ);
  const errors = useTranslations("shipping.errors");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const units = useTranslations("common.units.units");
  const locale = useLocale();
  const cityName = useListName("city");
  const countryName = useListName("country");  // MD-002: the name, not the key
  const vehicleTypeName = useListName("vehicle_type");  // MD-003
  const productName = useProductName(), products = useProducts();
  // Units are codes from the shared catalogue, shown in the screen's language (older free text as written).
  const unit = (code: string) => (units.has(code) ? units(code) : code);
  const canAttach = usePermission(S.SHIPMENTS_DELIVER);
  const canOverride = usePermission("shipping:fulfilment:override");
  const [x, setX] = useState<Shipment | null>(null);
  const customerName = useCustomerNames([x?.customer_id]);
  const [loading, setLoading] = useState(true);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [showHistory, setShowHistory] = useState(false);  // asked for only when opened
  const [limit, setLimit] = useState<{lines: LimitLine[]}>();
  const [reasons, setReasons] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    try { setX(await getShipment(shipmentId)); } catch (e) { setError(shippingErrorMessage(e, errors)); } finally { setLoading(false); }
  }, [shipmentId, errors]);
  useEffect(() => { void load(); }, [load]);

  async function run(key: string, action: () => Promise<Shipment | void>) {
    setBusy(key); setError("");
    try { const result = await action(); if (result) setX(result); setDialog(null); setLimit(undefined); }
    catch (e) {
      const detail = (e as {details?: {detail?: {code?: string; lines?: LimitLine[]; override_allowed?: boolean}}})?.details?.detail;
      if (key === "ready" && detail?.code === "OVER_TOLERANCE" && detail.lines?.length &&
          canOverride && detail.override_allowed) {
        setLimit({lines: detail.lines});
        setReasons({});
      }
      setError(shippingErrorMessage(e, errors, field => t(`fields.${field}`)));
    } finally { setBusy(null); }
  }

  const back = <Link href="/shipments" className={s.button}>{t("backToList")}</Link>;
  if (loading) return <PageFrame title={t("detailTitle")} action={back}><p className={s.muted}>{messages("loading.default")}</p></PageFrame>;
  if (!x) return <PageFrame title={t("detailTitle")} action={back}><p role="alert" className={s.error}>{error || t("notFound")}</p></PageFrame>;
  const pickup = x.delivery_method === "pickup" || x.delivery_method === "customer_pickup";
  const transport = x.trip?.status === "planning" && x.trip.mode ? x.trip : x;
  const label = (key: string) => t(`fields.${key}`);
  const kg = (value: string | null) => (value ? fmt.quantity(value, unit("kg")) : "—");
  const numbers = (list: Shipment["returns"]) => joinList(list.map(r => r.return_no), locale);
  const coming = x.returns.filter(r => r.kind === "delivery" && r.status === "approved");
  const atDoor = x.returns.filter(r => r.kind === "delivery" && r.attempt === x.attempt);
  const received = x.status === "delivered" || x.status === "partially_delivered";
  const anyReturned = Object.values(x.line_returns).some(v => Number(v.returned) > 0);
  // SHIP-PR1b: a product line shows its product in the screen's language and its specification beyond width and
  // thickness (those have their own columns); a legacy line shows its typed description.
  const lineSpec = (l: Shipment["lines"][number]) => {
    const properties = products?.find(p => p.key === l.product_type)?.properties ?? [];
    const mm = (key: string) => key.endsWith("_mm") || properties.find(p => p.key === key)?.unit === "mm";
    const own = Object.fromEntries(Object.entries(l.spec_json ?? {}).filter(([key]) => !(["width_mm", "width", "thickness_mm", "thickness"].includes(key) && mm(key))));
    return formatSpecification(own, { properties, locale, unitLabel: unit });
  };
  const button = (action: Dialog, text: string, kind = s.primary) => x.actions.includes(action) &&
    <button type="button" className={`${s.button} ${kind}`} disabled={busy !== null} onClick={() => setDialog(action)}>{text}</button>;

  return <PageFrame title={x.shipment_no} subtitle={customerName(x.customer_id, x.customer_name)} action={back}>
    {x.status === "draft" && x.missing_details.length > 0 && <p role="status" className={s.muted}>
      {t("missingHint", { fields: joinList(x.missing_details.map(label), locale) })}</p>}
    {x.status === "cancelled" && <p role="status" className={s.error}>{t("cancelledHint", { reason: x.cancel_reason ?? "" })}</p>}
    {x.status === "returned" && <p role="status" className={s.error}>{coming.length ? t("returningHint", { numbers: numbers(coming) }) : t("backHint")}</p>}
    {x.status === "not_delivered" && <p role="status" className={s.error}>{t("notDeliveredHint", { reason: x.close_reason ?? "" })}</p>}
    {x.status === "partially_delivered" && atDoor.length > 0 && <p role="status" className={s.muted}>{t("partialHint", { numbers: numbers(atDoor) })}</p>}
    {error && <p role="alert" className={s.error}>{error}</p>}
    <div className={box.boxes}>
    <section className={`${s.panel} ${box.toolbar}`} aria-label={t("detailActions")}>
      <div className={s.actions} style={{ justifyContent: "space-between" }}>
        <span className={s.actions}>
          <ShipmentStatusBadge status={x.status} />
          <span>{f(`noteTypes.${x.note_type ?? "sale"}`)}</span>
          {x.predates_order_link && <span className={s.badge}>{f("legacy")}</span>}
          {x.batches?.map(batch => <span className={s.badge} key={batch.order_id}>{batch.batch == null
            ? trips("plannedBatch", {total: batch.total, order: batch.order_no})
            : trips("batchRank", {batch: batch.batch, total: batch.total, order: batch.order_no})}</span>)}
          {x.attempt > 1 && <span className={`${s.badge} ${s.high}`}>{t("attemptBadge", { n: String(x.attempt) })}</span>}
        </span>
        <span className={s.actions}>
          {(["ar", "en"] as const).map(lang => <button key={lang} type="button" className={s.button} disabled={busy !== null}
            onClick={() => void run(`pdf-${lang}`, () => downloadDeliveryNote(x.id, lang))}>{busy === `pdf-${lang}` ? t("preparing") : t(`download.${lang}`)}</button>)}
          {x.actions.includes("edit") && <Link href={`/shipments/${x.id}/edit`} className={s.button}>{t("actions.edit")}</Link>}
          {x.actions.includes("ready") && <button type="button" className={`${s.button} ${s.primary}`} disabled={busy !== null}
            onClick={() => void run("ready", () => readyShipment(x.id))}>{t("actions.ready")}</button>}
          {x.actions.includes("reopen") && <button type="button" className={s.button} disabled={busy !== null}
            onClick={() => void run("reopen", () => reopenShipment(x.id))}>{t("actions.reopen")}</button>}
          {button("create_trip", trips("createForNote"))}
          {button("deliver", pickup ? t("actions.collected") : t("actions.deliver"))}
          {button("fail", t("actions.fail"), s.danger)}
          {button("reschedule", t("actions.reschedule"))}
          {button("close", t("actions.close"), s.danger)}
          {x.actions.includes("return") && <Link href={`/shipment-returns/new?shipment=${x.id}`} className={s.button}>{t("actions.return")}</Link>}
          {button("cancel", t("actions.cancel"), s.danger)}
        </span>
      </div>
    </section>
    <div className={box.pair}>
      <FormBox number={1} title={t("sections.basics")}>
        <dl className={s.grid} style={{ margin: 0 }}>
          <Item label={label("date")}>{fmt.date(x.shipment_date)}</Item>
          <Item label={label("customer")}>{customerName(x.customer_id, x.customer_name)}{!x.customer_id && <div className={s.muted}>{t("namedCustomer")}</div>}</Item>
          <Item label={label("customer_reference")}><bdi>{x.customer_reference ?? "—"}</bdi></Item>
        </dl>
      </FormBox>
      <FormBox number={2} title={t("sections.recipient")}>
        <dl className={s.grid} style={{ margin: 0 }}>
          <Item label={label("consignee_name")}>{x.consignee_name ?? <><span>—</span><small className={s.muted}> {d("sameCustomer")}</small></>}</Item>
          <Item label={label("consignee_phone")}><bdi dir="ltr">{x.consignee_phone ?? "—"}</bdi>{x.notify_consignee && <div className={s.muted}>{t("willNotify")}</div>}</Item>
          <Item label={label("consignee_email")}><bdi dir="ltr">{x.consignee_email ?? "—"}</bdi></Item>
        </dl>
      </FormBox>
    </div>
    <div className={box.pair}>
      <FormBox number={3} title={t(pickup ? "sections.declaredDestination" : "sections.destination")}>
        <dl className={s.grid} style={{ margin: 0 }}>
          <Item label={d("fields.country")}>{x.delivery_country ? countryName(x.delivery_country) : "—"}</Item>
          <Item label={label("delivery_city")}>{x.delivery_city ? cityName(x.delivery_city) : "—"}</Item>
          <Item label={label("delivery_address")}>{x.delivery_address ?? "—"}<div><MapLink locationUrl={x.location_url} address={x.delivery_address} city={x.delivery_city ? cityName(x.delivery_city) : null} country={x.delivery_country ? countryName(x.delivery_country) : null} /></div></Item>
        </dl>
      </FormBox>
      <FormBox number={4} title={trips("tripTransport")}>
        <dl className={s.grid} style={{ margin: 0 }}>
          <Item label={label("method")}>{x.delivery_method ? t(`methods.${x.delivery_method}`) : trips("unassigned")}</Item>
          {x.delivery_method === "carrier" ? <>
            <Item label={label("carrier_name")}>{transport.carrier_name ?? "—"}</Item>
            <Item label={label("tracking_no")}><bdi dir="ltr">{transport.tracking_no ?? "—"}</bdi></Item>
          </> : <>
            <Item label={pickup ? label("collector_name") : label("driver_name")}>{transport.driver_name ? <>{transport.driver_name} — <DriverAffiliation value={transport.driver_affiliation}/></> : "—"}</Item>
            <Item label={label("driver_phone")}><bdi dir="ltr">{transport.driver_phone ?? "—"}</bdi></Item>
            {pickup && <Item label={label("driver_id_no")}><bdi dir="ltr">{transport.driver_id_no ?? "—"}</bdi></Item>}
            <Item label={label("vehicle_plate")}><bdi>{transport.vehicle_plate ?? "—"}</bdi></Item>
            <Item label={label("vehicle_type")}>{vehicleTypeName(transport.vehicle_type)}</Item>
          </>}
          <Item label={label("dispatched_at")}>{x.dispatched_at ? `${fmt.dateTime(x.dispatched_at)} — ${x.dispatched_by_name ?? ""}` : "—"}</Item>
          <Item label={label("received_by_name")}>{x.received_by_name ? `${x.received_by_name} — ${fmt.dateTime(x.delivered_at!)}` : "—"}</Item>
        </dl>
        {x.trip && <p>{canReadTrip ? <Link href={`/shipping/trips/${x.trip.id}`}>{x.trip.number}</Link> : x.trip.number}
          {" "}<span className={s.badge}>{x.trip.shared ? trips("shared", {count: x.trip.customer_count}) : trips("dedicatedSingleCustomer")}</span>
          {" "}{trips("stopRank", {stop: x.trip.stop, total: x.trip.stop_count})}</p>}
        {x.delivery_notes && <p style={{ whiteSpace: "pre-wrap" }}><span className={s.muted}>{label("delivery_notes")}: </span>{x.delivery_notes}</p>}
      </FormBox>
    </div>
    <FormBox number={5} title={t("sections.lines")}>
      <div className={s.tableWrap}><table className={s.table}>
        <thead><tr>
          <th>#</th><th>{t("lineFields.product")}</th>{["width_mm", "thickness_mm", "quantity"].map(c => <th key={c}>{t(`lineFields.${c}`)}</th>)}
          {received && <th>{t("lineFields.delivered_quantity")}</th>}
          {anyReturned && <th>{t("lineFields.returned_quantity")}</th>}
          <th>{t("lineFields.unit_net_weight")}</th><th>{t("lineFields.net_weight")}</th>
        </tr></thead>
        <tbody>{x.lines.map(l => { const spec = lineSpec(l); return <tr key={l.id}>
          <td>{l.line_no}</td>
          <td><strong>{l.product_type ? productName(l.product_type) : l.description}</strong>
            {spec && <div className={s.muted}><bdi>{spec}</bdi></div>}
            {l.order_no && <div className={s.muted}>{f("orderLine", {order: l.order_no, line: l.order_line_no ?? ""})}</div>}
            {l.production_order_no && <div className={s.muted}>{t("lineFields.production_order")}: <bdi dir="ltr">{l.production_order_no}</bdi></div>}</td>
          <td><bdi>{l.width_mm != null ? String(Number(l.width_mm)) : "—"}</bdi></td>
          <td><bdi dir="ltr">{l.thickness_mm != null ? formatThickness(l.thickness_mm, l.thickness_max_mm) : "—"}</bdi></td>
          <td><bdi>{fmt.quantity(l.quantity, unit(l.unit))}</bdi></td>
          {received && <td><bdi>{l.delivered_quantity !== null ? fmt.quantity(l.delivered_quantity, unit(l.unit)) : "—"}</bdi></td>}
          {anyReturned && <td><bdi>{fmt.quantity(x.line_returns[l.id]?.returned ?? "0", unit(l.unit))}</bdi></td>}
          <td><bdi dir="ltr">{l.unit_net_weight != null ? fmt.quantity(l.unit_net_weight, unit(l.weight_unit)) : "—"}</bdi></td>
          <td><bdi dir="ltr">{l.weight != null ? fmt.quantity(l.weight, unit(l.weight_unit)) : "—"}</bdi></td>
        </tr>; })}</tbody>
      </table></div>
      <div className={box.totals}>
        <div className={box.total}><span className={s.muted}>{t("lineFields.quantity")}</span><strong><bdi>{x.quantities.map(q => fmt.quantity(q.quantity, unit(q.unit))).join(" · ") || "—"}</bdi></strong></div>
        <div className={box.total}><span className={s.muted}>{t("weights.net")}</span><strong><bdi dir="ltr">{kg(x.weight_total_kg)}</bdi></strong></div>
        <div className={box.total}><span className={s.muted}>{t("weights.other")}</span><strong>{kg(x.other_weight_kg ?? null)}</strong></div>
        <div className={box.total}><span className={s.muted}>{t("weights.gross")}</span><strong><bdi dir="ltr">{kg(x.gross_weight_kg ?? null)}</bdi></strong></div>
        <div className={box.total}><span className={s.muted}>{t("weights.packaging")}</span><strong><bdi dir="ltr">{kg(x.packaging_weight_kg ?? null)}</bdi></strong></div>
      </div>
    </FormBox>
    {(x.gate_weight_kg || x.received_weight_kg || x.gross_weight_kg || (x.trip?.note_count ?? 0) > 1) && <FormBox title={t("weightCheck.title")}>
      {x.trip && x.trip.note_count > 1 && <p>{trips("weighedWithTrip", {trip: x.trip.number})}</p>}
      <p className={s.muted}>{t(x.gate_weight_kg != null ? "weightCheck.gateReference" : x.gross_weight_kg != null ? "weightCheck.grossReference" : "weightCheck.noReference")}</p>
      <dl className={s.grid} style={{ margin: 0 }}>
        <Item label={label("gate_weight")}><bdi>{kg(x.gate_weight_kg)}</bdi></Item>
        <Item label={label("received_weight")}><bdi>{kg(x.received_weight_kg)}</bdi></Item>
        {x.weight_check && <>
          <Item label={t("weightCheck.reference")}><bdi>{kg(x.weight_check.reference_kg)}</bdi></Item>
          <Item label={t("weightCheck.difference")}><bdi dir="ltr">{`${fmt.quantity(x.weight_check.difference_kg, unit("kg"))} (${Number(x.weight_check.difference_pct)}%)`}</bdi>
            <div className={x.weight_check.within_tolerance ? s.muted : s.error}>
              {t(x.weight_check.within_tolerance ? "weightCheck.within" : "weightCheck.outside", { tolerance: String(Number(x.weight_check.tolerance_pct)) })}</div></Item>
        </>}
      </dl>
    </FormBox>}
    {x.notes && <FormBox title={t("sections.notes")}><p style={{ whiteSpace: "pre-wrap" }}>{x.notes}</p></FormBox>}
    {x.returns.length > 0 && <FormBox title={t("sections.returns")}>
      <ul style={{ margin: 0, paddingInlineStart: 18, display: "grid", gap: 6 }}>{x.returns.map(r => <li key={r.id}>
        <Link href={`/shipment-returns/${r.id}`}><bdi>{r.return_no}</bdi></Link> — {t(`returns.kinds.${r.kind}`)} · {t(`returns.reasons.${r.reason}`)}
        {r.kind === "delivery" && x.attempt > 1 && <span className={s.muted}> · {t("attemptBadge", { n: String(r.attempt) })}</span>} <ReturnStatusBadge status={r.status} />
      </li>)}</ul>
    </FormBox>}
    {LEFT.includes(x.status) && <FormBox title={t("sections.attachments")}>
      <Attachments owner={{ kind: "shipment", id: x.id }} files={x.attachments} kinds={["proof_of_delivery", "document"]} canChange={canAttach}
        onChange={files => setX(old => (old ? { ...old, attachments: files } : old))} />
    </FormBox>}
    <FormBox title={d("history")}>{x.history.filter(event => event.action === "fulfilment_override" || event.action === "quick_order").map((event, index) =>
      <p key={index}>{event.action === "fulfilment_override" ? f("overrideHistory") : f("quickHistory")} · {event.reason}</p>)}
      {x.history.filter(event => ["trip_added", "trip_removed", "trip_departed"].includes(event.action)).map((event, index) =>
        <p key={index}>{t(`events.${event.action}`)} · {event.reason}</p>)}
      {showHistory ? <RecordHistory entityType="shipment" entityId={shipmentId} namespace="shipping.recordHistory"/>
      : <div><button type="button" className={s.button} onClick={() => setShowHistory(true)}>{t("showHistory")}</button></div>}</FormBox>
    </div>
    {dialog === "create_trip" && <TransportDialog shipmentId={x.id} onClose={() => setDialog(null)} onSave={async body => {
      const trip = await createTrip(body); router.push(`/shipping/trips/${trip.id}`);
    }} />}
    {limit && <OverrideDialog title={f("override")} busy={busy !== null} onClose={() => setLimit(undefined)} footer={
      <button type="button" className={s.button} disabled={busy !== null || limit.lines.some(line => !reasons[line.line_id]?.trim())}
        onClick={() => void run("ready", () => readyShipment(x.id, reasons))}>{f("override")}</button>
    }>
      {limit.lines.map(line => <label className={s.field} key={line.line_id}>
        {t("lineNo", {no: String(x.lines.find(row => row.id === line.line_id)?.line_no ?? "")})}
        <span>{f("toleranceDetails", {ordered: line.ordered, shipped: line.shipped, current: line.this_shipment, limit: line.limit})}</span>
        {f("reason")}<input maxLength={2000} value={reasons[line.line_id] ?? ""}
          onChange={event => setReasons(old => ({...old, [line.line_id]: event.target.value}))} />
      </label>)}
    </OverrideDialog>}
    {dialog === "deliver" && <DeliverDialog shipment={x} busy={busy !== null} onClose={() => setDialog(null)}
      onConfirm={body => void run("deliver", () => deliverShipment(x.id, body))} />}
    {dialog === "fail" && <FailDialog busy={busy !== null} onClose={() => setDialog(null)} onConfirm={body => void run("fail", () => failShipment(x.id, body))} />}
    {dialog === "reschedule" && <RescheduleDialog shipment={x} busy={busy !== null} onClose={() => setDialog(null)}
      onConfirm={body => void run("reschedule", () => rescheduleShipment(x.id, body))} />}
    {dialog === "close" && <ReasonDialog title={t("closeDialog.title")} description={t("closeDialog.text")} confirmLabel={t("actions.close")}
      busy={busy !== null} danger onClose={() => setDialog(null)} onConfirm={reason => void run("close", () => closeShipment(x.id, reason))} />}
    {dialog === "cancel" && <ReasonDialog title={t("cancelDialog.title")} description={t("cancelDialog.text")} confirmLabel={t("actions.cancel")}
      busy={busy !== null} danger onClose={() => setDialog(null)} onConfirm={reason => void run("cancel", () => cancelShipment(x.id, reason))} />}
  </PageFrame>;
}

function Modal({ title, busy, onClose, onSubmit, children }: { title: string; busy: boolean; onClose: () => void; onSubmit: (e: FormEvent) => void; children: ReactNode }) {
  return <div className={s.overlay} onKeyDown={e => { if (e.key === "Escape" && !busy) onClose(); }}>
    <form role="dialog" aria-modal="true" aria-label={title} className={`${s.panel} ${s.dialog}`} onSubmit={onSubmit}>
      <h2 style={{ margin: 0 }}>{title}</h2>
      {children}
    </form>
  </div>;
}

const optionalDecimal = (v: string) => !v.trim() || DECIMAL.test(v.trim());

export function DeliverDialog({ shipment, busy, onClose, onConfirm }: { shipment: Shipment; busy: boolean; onClose: () => void; onConfirm: (body: DeliverBody) => void }) {
  const t = useTranslations("shipping");
  const fmt = useFormatter();
  const units = useTranslations("common.units.units");
  const locale = useLocale();
  const unit = (code: string) => (units.has(code) ? units(code) : code);
  const pickup = shipment.delivery_method === "pickup";
  const [name, setName] = useState(pickup ? shipment.driver_name ?? "" : shipment.consignee_name ?? "");
  const [notes, setNotes] = useState("");
  const [taken, setTaken] = useState<Record<string, string>>(Object.fromEntries(shipment.lines.map(l => [l.id, String(Number(l.quantity))])));
  const [reason, setReason] = useState<DeliveryReason | "">("");
  const [details, setDetails] = useState("");
  const [weight, setWeight] = useState("");
  const [weightUnit, setWeightUnit] = useState("kg");
  const title = pickup ? t("deliverDialog.pickupTitle") : t("deliverDialog.title");
  const valid = shipment.lines.every(l => DECIMAL.test((taken[l.id] ?? "").trim()) && Number(taken[l.id]) <= Number(l.quantity));
  const short = shipment.lines.filter(l => valid && Number(taken[l.id]) < Number(l.quantity));
  const ok = Boolean(name.trim()) && valid && (!short.length || Boolean(reason)) && optionalDecimal(weight);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ok || busy) return;
    onConfirm({ received_by_name: name.trim(), delivery_notes: notes.trim() || null,
      lines: short.map(l => ({ line_id: l.id, delivered_quantity: taken[l.id].trim() })),
      refusal_reason: short.length ? (reason as DeliveryReason) : null, refusal_details: short.length ? details.trim() || null : null,
      received_weight: weight.trim() || null, received_weight_unit: weightUnit });
  }
  return <Modal title={title} busy={busy} onClose={onClose} onSubmit={submit}>
    <p className={s.muted} style={{ margin: 0 }}>{t("deliverDialog.text")}</p>
    <label className={s.field}>{t("fields.received_by_name")}<input required autoFocus maxLength={200} value={name} disabled={busy} onChange={e => setName(e.target.value)} /></label>
    {!pickup && <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className={s.muted}>{t("deliverDialog.lines")}</legend>
      {shipment.lines.map(l => <label key={l.id} className={s.field}>{`${l.line_no}. ${l.description}`}
        <span className={s.actions}><input inputMode="decimal" dir="ltr" style={{ maxWidth: 120 }} value={taken[l.id]} disabled={busy}
          aria-label={`${t("lineFields.delivered_quantity")} ${l.line_no}`} onChange={e => setTaken(old => ({ ...old, [l.id]: e.target.value }))} />
          <span className={s.muted}>{t("deliverDialog.of", { quantity: fmt.quantity(l.quantity, unit(l.unit)) })}</span></span>
      </label>)}
    </fieldset>}
    {short.length > 0 && <>
      <p role="status" className={s.error} style={{ margin: 0 }}>{t("deliverDialog.partial", {
        items: joinList(short.map(l => `${l.line_no}: ${fmt.quantity(String(Number(l.quantity) - Number(taken[l.id])), unit(l.unit))}`), locale) })}</p>
      <label className={s.field}>{t("deliverDialog.refusalReason")}
        <select required value={reason} disabled={busy} onChange={e => setReason(e.target.value as DeliveryReason)}>
          <option value="">—</option>{DELIVERY_REASONS.map(r => <option key={r} value={r}>{t(`returns.reasons.${r}`)}</option>)}
        </select></label>
      <label className={s.field}>{t("deliverDialog.refusalDetails")}<textarea maxLength={2000} value={details} disabled={busy} onChange={e => setDetails(e.target.value)} /></label>
    </>}
    <div className={s.grid}>
      <label className={s.field}>{t("deliverDialog.receivedWeight")}<input inputMode="decimal" dir="ltr" value={weight} disabled={busy} onChange={e => setWeight(e.target.value)} /></label>
      <label className={s.field}>{t("dispatchDialog.weightUnit")}
        <UnitSelect value={weightUnit} onChange={v => setWeightUnit(v || "kg")} groups={["weight"]} ariaLabel={t("dispatchDialog.weightUnit")} /></label>
    </div>
    <label className={s.field}>{t("fields.delivery_notes")}<textarea maxLength={2000} value={notes} disabled={busy} onChange={e => setNotes(e.target.value)} /></label>
    <div className={s.actions}>
      <button type="button" className={s.button} disabled={busy} onClick={onClose}>{t("cancel")}</button>
      <button type="submit" className={`${s.button} ${s.primary}`} disabled={busy || !ok}>{t("deliverDialog.confirm")}</button>
    </div>
  </Modal>;
}

export function FailDialog({ busy, onClose, onConfirm }: { busy: boolean; onClose: () => void; onConfirm: (body: { reason: DeliveryReason; details: string | null }) => void }) {
  const t = useTranslations("shipping");
  const [reason, setReason] = useState<DeliveryReason | "">("");
  const [details, setDetails] = useState("");
  const ok = Boolean(reason) && (reason !== "other" || Boolean(details.trim()));
  return <Modal title={t("failDialog.title")} busy={busy} onClose={onClose}
    onSubmit={e => { e.preventDefault(); if (ok && !busy) onConfirm({ reason: reason as DeliveryReason, details: details.trim() || null }); }}>
    <p className={s.muted} style={{ margin: 0 }}>{t("failDialog.text")}</p>
    <label className={s.field}>{t("failDialog.reason")}
      <select required autoFocus value={reason} disabled={busy} onChange={e => setReason(e.target.value as DeliveryReason)}>
        <option value="">—</option>{DELIVERY_REASONS.map(r => <option key={r} value={r}>{t(`returns.reasons.${r}`)}</option>)}
      </select></label>
    <label className={s.field}>{t("failDialog.details")}<textarea maxLength={2000} required={reason === "other"} value={details} disabled={busy} onChange={e => setDetails(e.target.value)} /></label>
    <div className={s.actions}>
      <button type="button" className={s.button} disabled={busy} onClick={onClose}>{t("cancel")}</button>
      <button type="submit" className={`${s.button} ${s.danger}`} disabled={busy || !ok}>{t("failDialog.confirm")}</button>
    </div>
  </Modal>;
}

function RescheduleDialog({ shipment, busy, onClose, onConfirm }: { shipment: Shipment; busy: boolean; onClose: () => void; onConfirm: (body: RescheduleBody) => void }) {
  const t = useTranslations("shipping");
  const [date, setDate] = useState(todayIso());
  return <Modal title={t("rescheduleDialog.title")} busy={busy} onClose={onClose} onSubmit={event => {
    event.preventDefault();
    if (date && !busy) onConfirm({shipment_date: date});
  }}>
    <p>{t("rescheduleDialog.text", {n: String(shipment.attempt + 1)})}</p>
    <label className={s.field}>{t("fields.date")}<input type="date" required value={date} disabled={busy} onChange={event => setDate(event.target.value)} /></label>
    <div className={s.actions}>
      <button type="button" className={s.button} disabled={busy} onClick={onClose}>{t("cancel")}</button>
      <button type="submit" className={s.button} disabled={busy || !date}>{t("rescheduleDialog.confirm")}</button>
    </div>
  </Modal>;
}
