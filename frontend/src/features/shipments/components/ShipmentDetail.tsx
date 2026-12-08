"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
/** One delivery note (UI-UNIFIED): header with ONE primary action (the next step), secondary actions, a print menu and
 *  the destructive actions last; status notices; summary cards; then tabs — details and transport, lines and weights,
 *  returns and documents, history. Its dialogs use the shared Dialog and DialogFooter. */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations, useLocale } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { RecordHistory } from "@/components/RecordHistory";
import { MapLink } from "@/components/MapLink";
import { UnitSelect } from "@/components/forms/UnitSelect";
import { Dialog } from "@/components/ui/Dialog";
import { Tabs } from "@/components/ui/Tabs";
import { Detail, Details, DialogFooter, Notice, RecordHeader, StatusBadge, SummaryCards, Timeline, buttonClass,
  type RecordAction } from "@/components/ui/RecordLayout";
import { PageFrame } from "@/components/layout/page-frame";
import { useCustomerNames } from "@/features/customers/use-customer-names";
import { DriverAffiliation } from "@/features/reference-directory/DirectorySelect";
import { usePermission } from "@/features/auth/permission-hooks";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import { useListName, useProductName, useProducts } from "@/features/masterdata";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { S } from "@/lib/shipping-permissions";
import { formatSpecification, formatThickness } from "@/lib/spec-value";
import { joinList } from "@/lib/utils";
import {
  cancelShipment, closeShipment, deliverShipment, downloadDeliveryNote, failShipment, getShipment, readyShipment, reopenShipment,
  rescheduleShipment, type DeliverBody, type RescheduleBody,
} from "../api";
import { DECIMAL, shippingErrorMessage, todayIso } from "../shipping-errors";
import { createTrip } from "../trips";
import { DELIVERY_REASONS, type DeliveryReason, type Shipment } from "../types";
import { Attachments } from "./Attachments";
import { ReturnStatusBadge, ShipmentStatusBadge } from "./ShipmentStatusBadge";
import { TransportDialog } from "./TripTransportDialog";

const LEFT = ["dispatched", "returned", "delivered", "partially_delivered", "not_delivered"];
type DialogKind = "create_trip" | "deliver" | "fail" | "reschedule" | "close" | "cancel";
type LimitLine = {line_id: string; ordered: string; shipped: string; this_shipment: string; limit: string};

function useUnitLabel() {
  const units = useTranslations("common.units.units");
  // Units are codes from the shared catalogue, shown in the screen's language (older free text as written).
  return (code: string) => (units.has(code) ? units(code) : code);
}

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
  const locale = useLocale();
  const cityName = useListName("city");
  const countryName = useListName("country");  // MD-002: the name, not the key
  const vehicleTypeName = useListName("vehicle_type");  // MD-003
  const productName = useProductName(), products = useProducts();
  const unit = useUnitLabel();
  const canAttach = usePermission(S.SHIPMENTS_DELIVER);
  const canOverride = usePermission("shipping:fulfilment:override");
  const [x, setX] = useState<Shipment | null>(null);
  const customerName = useCustomerNames([x?.customer_id]);
  const [loading, setLoading] = useState(true);
  const [dialog, setDialog] = useState<DialogKind | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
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
      if (key === "ready" && detail?.code === "OVER_TOLERANCE" && detail.lines?.length && canOverride && detail.override_allowed) {
        setLimit({lines: detail.lines});
        setReasons({});
      }
      setError(shippingErrorMessage(e, errors, field => t(`fields.${field}`)));
    } finally { setBusy(null); }
  }

  const back = <Link href="/shipments" className={buttonClass()}>{t("backToList")}</Link>;
  if (loading) return <PageFrame section="Shipping" title={t("detailTitle")} action={back}><p className={s.muted}>{messages("loading.default")}</p></PageFrame>;
  if (!x) return <PageFrame section="Shipping" title={t("detailTitle")} action={back}><Notice tone="danger" role="alert">{error || t("notFound")}</Notice></PageFrame>;

  const pickup = x.delivery_method === "pickup" || x.delivery_method === "customer_pickup";
  const transport = x.trip?.status === "planning" && x.trip.mode ? x.trip : x;
  const label = (key: string) => t(`fields.${key}`);
  const kg = (value: string | null | undefined) => (value ? fmt.quantity(value, unit("kg")) : "—");
  const numbers = (list: Shipment["returns"]) => joinList(list.map(r => r.return_no), locale);
  const coming = x.returns.filter(r => r.kind === "delivery" && r.status === "approved");
  const atDoor = x.returns.filter(r => r.kind === "delivery" && r.attempt === x.attempt);
  const received = x.status === "delivered" || x.status === "partially_delivered";
  const anyReturned = Object.values(x.line_returns).some(v => Number(v.returned) > 0);
  const has = (action: string) => (x.actions as string[]).includes(action);
  const isBusy = busy !== null;
  // SHIP-PR1b: a product line shows its product in the screen's language and its specification beyond width and
  // thickness (those have their own columns); a legacy line shows its typed description.
  const lineSpec = (l: Shipment["lines"][number]) => {
    const properties = products?.find(p => p.key === l.product_type)?.properties ?? [];
    const mm = (key: string) => key.endsWith("_mm") || properties.find(p => p.key === key)?.unit === "mm";
    const own = Object.fromEntries(Object.entries(l.spec_json ?? {}).filter(([key]) => !(["width_mm", "width", "thickness_mm", "thickness"].includes(key) && mm(key))));
    return formatSpecification(own, { properties, locale, unitLabel: unit });
  };
  const open = (kind: DialogKind) => () => setDialog(kind);

  // The next step is the one primary action; everything else is secondary or (destructive) last.
  const steps: RecordAction[] = [
    ...(has("ready") ? [{key: "ready", label: t("actions.ready"), onClick: () => void run("ready", () => readyShipment(x.id))}] : []),
    ...(has("create_trip") ? [{key: "create_trip", label: trips("createForNote"), onClick: open("create_trip")}] : []),
    ...(has("deliver") ? [{key: "deliver", label: pickup ? t("actions.collected") : t("actions.deliver"), onClick: open("deliver")}] : []),
    ...(has("reschedule") ? [{key: "reschedule", label: t("actions.reschedule"), onClick: open("reschedule")}] : []),
  ].map(action => ({...action, disabled: isBusy}));
  const [primary = null, ...laterSteps] = steps;
  const secondary: RecordAction[] = [
    ...laterSteps,
    ...(has("edit") ? [{key: "edit", label: t("actions.edit"), href: `/shipments/${x.id}/edit`}] : []),
    ...(has("reopen") ? [{key: "reopen", label: t("actions.reopen"), disabled: isBusy, onClick: () => void run("reopen", () => reopenShipment(x.id))}] : []),
    ...(has("return") ? [{key: "return", label: t("actions.return"), href: `/shipment-returns/new?shipment=${x.id}`}] : []),
  ];
  const print: RecordAction[] = (["ar", "en"] as const).map(lang => ({key: lang, disabled: isBusy,
    label: busy === `pdf-${lang}` ? t("preparing") : t(`download.${lang}`), onClick: () => void run(`pdf-${lang}`, () => downloadDeliveryNote(x.id, lang))}));
  const danger: RecordAction[] = (["fail", "close", "cancel"] as const).filter(has)
    .map(kind => ({key: kind, label: t(`actions.${kind}`), onClick: open(kind), disabled: isBusy}));

  const detailsTab = <>
    <Details>
      <Detail label={label("date")}>{fmt.date(x.shipment_date)}</Detail>
      <Detail label={label("customer")}>{customerName(x.customer_id, x.customer_name)}{!x.customer_id && <div className={s.muted}>{t("namedCustomer")}</div>}</Detail>
      <Detail label={label("customer_reference")}><bdi>{x.customer_reference ?? "—"}</bdi></Detail>
      <Detail label={label("consignee_name")}>{x.consignee_name ?? <>— <small className={s.muted}>{d("sameCustomer")}</small></>}</Detail>
      <Detail label={label("consignee_phone")}><bdi dir="ltr">{x.consignee_phone ?? "—"}</bdi>{x.notify_consignee && <div className={s.muted}>{t("willNotify")}</div>}</Detail>
      <Detail label={label("consignee_email")}><bdi dir="ltr">{x.consignee_email ?? "—"}</bdi></Detail>
    </Details>
    <h3>{t(pickup ? "sections.declaredDestination" : "sections.destination")}</h3>
    <Details>
      <Detail label={d("fields.country")}>{x.delivery_country ? countryName(x.delivery_country) : "—"}</Detail>
      <Detail label={label("delivery_city")}>{x.delivery_city ? cityName(x.delivery_city) : "—"}</Detail>
      <Detail label={label("delivery_address")}>{x.delivery_address ?? "—"}<div><MapLink locationUrl={x.location_url} address={x.delivery_address}
        city={x.delivery_city ? cityName(x.delivery_city) : null} country={x.delivery_country ? countryName(x.delivery_country) : null} /></div></Detail>
    </Details>
    <h3>{trips("tripTransport")}</h3>
    {x.trip && <p>{canReadTrip ? <Link href={`/shipping/trips/${x.trip.id}`}><bdi dir="ltr">{x.trip.number}</bdi></Link> : <bdi dir="ltr">{x.trip.number}</bdi>}
      {" "}<StatusBadge tone={x.trip.shared ? "warning" : "neutral"}>{x.trip.shared ? trips("shared", {count: x.trip.customer_count}) : trips("dedicatedSingleCustomer")}</StatusBadge>
      {" "}{trips("stopRank", {stop: x.trip.stop, total: x.trip.stop_count})}</p>}
    <Details>
      <Detail label={label("method")}>{x.delivery_method ? t(`methods.${x.delivery_method}`) : trips("unassigned")}</Detail>
      {x.delivery_method === "carrier" ? <>
        <Detail label={label("carrier_name")}>{transport.carrier_name ?? "—"}</Detail>
        <Detail label={label("tracking_no")}><bdi dir="ltr">{transport.tracking_no ?? "—"}</bdi></Detail>
      </> : <>
        <Detail label={pickup ? label("collector_name") : label("driver_name")}>{transport.driver_name
          ? <>{transport.driver_name} — <DriverAffiliation value={transport.driver_affiliation}/></> : "—"}</Detail>
        <Detail label={label("driver_phone")}><bdi dir="ltr">{transport.driver_phone ?? "—"}</bdi></Detail>
        {pickup && <Detail label={label("driver_id_no")}><bdi dir="ltr">{transport.driver_id_no ?? "—"}</bdi></Detail>}
        <Detail label={label("vehicle_plate")}><bdi>{transport.vehicle_plate ?? "—"}</bdi></Detail>
        <Detail label={label("vehicle_type")}>{vehicleTypeName(transport.vehicle_type)}</Detail>
      </>}
      <Detail label={label("dispatched_at")}>{x.dispatched_at ? `${fmt.dateTime(x.dispatched_at)} — ${x.dispatched_by_name ?? ""}` : "—"}</Detail>
      <Detail label={label("received_by_name")}>{x.received_by_name ? `${x.received_by_name} — ${x.delivered_at ? fmt.dateTime(x.delivered_at) : ""}` : "—"}</Detail>
    </Details>
    {x.delivery_notes && <p style={{ whiteSpace: "pre-wrap" }}><span className={s.muted}>{label("delivery_notes")}: </span>{x.delivery_notes}</p>}
    {x.notes && <><h3>{t("sections.notes")}</h3><p style={{ whiteSpace: "pre-wrap" }}>{x.notes}</p></>}
  </>;

  const linesTab = <>
    <div className={s.tableWrap}><table className={s.table} aria-label={t("sections.lines")}>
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
    <Details>
      <Detail label={t("weights.packaging")}><bdi dir="ltr">{kg(x.packaging_weight_kg)}</bdi></Detail>
      <Detail label={t("weights.other")}><bdi dir="ltr">{kg(x.other_weight_kg)}</bdi></Detail>
    </Details>
    {(x.gate_weight_kg || x.received_weight_kg || x.gross_weight_kg || (x.trip?.note_count ?? 0) > 1) && <>
      <h3>{t("weightCheck.title")}</h3>
      {x.trip && x.trip.note_count > 1 && <p>{trips("weighedWithTrip", {trip: x.trip.number})}</p>}
      <p className={s.muted}>{t(x.gate_weight_kg != null ? "weightCheck.gateReference" : x.gross_weight_kg != null ? "weightCheck.grossReference" : "weightCheck.noReference")}</p>
      <Details>
        <Detail label={label("gate_weight")}><bdi dir="ltr">{kg(x.gate_weight_kg)}</bdi></Detail>
        <Detail label={label("received_weight")}><bdi dir="ltr">{kg(x.received_weight_kg)}</bdi></Detail>
        {x.weight_check && <>
          <Detail label={t("weightCheck.reference")}><bdi dir="ltr">{kg(x.weight_check.reference_kg)}</bdi></Detail>
          <Detail label={t("weightCheck.difference")}><bdi dir="ltr">{`${fmt.quantity(x.weight_check.difference_kg, unit("kg"))} (${Number(x.weight_check.difference_pct)}%)`}</bdi>
            <div className={x.weight_check.within_tolerance ? s.muted : s.error}>
              {t(x.weight_check.within_tolerance ? "weightCheck.within" : "weightCheck.outside", { tolerance: String(Number(x.weight_check.tolerance_pct)) })}</div></Detail>
        </>}
      </Details>
    </>}
  </>;

  const returnsTab = <>
    {x.returns.length === 0 ? <p className={s.muted}>{t("noReturns")}</p> : <div className={s.tableWrap}><table className={s.table} aria-label={t("sections.returns")}>
      <tbody>{x.returns.map(r => <tr key={r.id}>
        <td><Link href={`/shipment-returns/${r.id}`}><bdi dir="ltr">{r.return_no}</bdi></Link></td>
        <td>{t(`returns.kinds.${r.kind}`)}{r.kind === "delivery" && x.attempt > 1 && <div className={s.muted}>{t("attemptBadge", { n: String(r.attempt) })}</div>}</td>
        <td>{t(`returns.reasons.${r.reason}`)}</td>
        <td><ReturnStatusBadge status={r.status} /></td>
      </tr>)}</tbody>
    </table></div>}
    {LEFT.includes(x.status) && <>
      <h3>{t("sections.attachments")}</h3>
      <Attachments owner={{ kind: "shipment", id: x.id }} files={x.attachments} kinds={["proof_of_delivery", "document"]} canChange={canAttach}
        onChange={files => setX(old => (old ? { ...old, attachments: files } : old))} />
    </>}
  </>;

  const highlights = x.history.filter(event => ["fulfilment_override", "quick_order", "trip_added", "trip_removed", "trip_departed"].includes(event.action));
  const historyTab = <>
    {highlights.length > 0 && <Timeline items={highlights.map((event, index) => ({key: String(index),
      title: event.action === "fulfilment_override" ? f("overrideHistory") : event.action === "quick_order" ? f("quickHistory") : t(`events.${event.action}`),
      text: event.reason ?? undefined}))} />}
    <RecordHistory entityType="shipment" entityId={shipmentId} namespace="shipping.recordHistory"/>
  </>;

  return <PageFrame section="Shipping" title={x.shipment_no} subtitle={customerName(x.customer_id, x.customer_name)} action={back}>
    {x.status === "draft" && x.missing_details.length > 0 && <Notice tone="warning">
      {t("missingHint", { fields: joinList(x.missing_details.map(label), locale) })}</Notice>}
    {x.status === "cancelled" && <Notice tone="danger">{t("cancelledHint", { reason: x.cancel_reason ?? "" })}</Notice>}
    {x.status === "returned" && <Notice tone="danger">{coming.length ? t("returningHint", { numbers: numbers(coming) }) : t("backHint")}</Notice>}
    {x.status === "not_delivered" && <Notice tone="danger">{t("notDeliveredHint", { reason: x.close_reason ?? "" })}</Notice>}
    {x.status === "partially_delivered" && atDoor.length > 0 && <Notice tone="warning">{t("partialHint", { numbers: numbers(atDoor) })}</Notice>}
    {error && !limit && <Notice tone="danger" role="alert">{error}</Notice>}
    <RecordHeader label={t("detailActions")} primary={primary} secondary={secondary} print={print} danger={danger} badges={<>
      <ShipmentStatusBadge status={x.status} />
      <StatusBadge>{f(`noteTypes.${x.note_type ?? "sale"}`)}</StatusBadge>
      {x.predates_order_link && <StatusBadge tone="muted">{f("legacy")}</StatusBadge>}
      {x.batches?.map(batch => <StatusBadge key={batch.order_id}>{batch.batch == null
        ? trips("plannedBatch", {total: batch.total, order: batch.order_no})
        : trips("batchRank", {batch: batch.batch, total: batch.total, order: batch.order_no})}</StatusBadge>)}
      {x.attempt > 1 && <StatusBadge tone="warning">{t("attemptBadge", { n: String(x.attempt) })}</StatusBadge>}
    </>} />
    <SummaryCards items={[
      {key: "date", label: label("date"), value: fmt.date(x.shipment_date)},
      {key: "quantity", label: t("lineFields.quantity"), value: <bdi>{x.quantities.map(q => fmt.quantity(q.quantity, unit(q.unit))).join(" · ") || "—"}</bdi>},
      {key: "net", label: t("weights.net"), value: <bdi dir="ltr">{kg(x.weight_total_kg)}</bdi>},
      {key: "gross", label: t("weights.gross"), value: <bdi dir="ltr">{kg(x.gross_weight_kg)}</bdi>},
      {key: "trip", label: trips("trip"), value: x.trip ? <bdi dir="ltr">{x.trip.number}</bdi> : trips("unassigned")},
      ...(x.weight_check ? [{key: "check", label: t("weightCheck.difference"), danger: !x.weight_check.within_tolerance,
        value: <bdi dir="ltr">{`${Number(x.weight_check.difference_pct)}%`}</bdi>}] : []),
    ]} />
    <Tabs label={t("detailTitle")} items={[
      {id: "details", label: t("tabs.details"), content: detailsTab},
      {id: "lines", label: t("tabs.lines"), content: linesTab},
      {id: "returns", label: t("tabs.returns"), content: returnsTab},
      {id: "history", label: t("tabs.history"), content: historyTab, lazy: true},
    ]} />
    {dialog === "create_trip" && <TransportDialog shipmentId={x.id} onClose={() => setDialog(null)} onSave={async body => {
      const trip = await createTrip(body); router.push(`/shipping/trips/${trip.id}`);
    }} />}
    {limit && <Dialog title={f("override")} busy={isBusy} onClose={() => setLimit(undefined)}
      onSubmit={event => { event.preventDefault(); void run("ready", () => readyShipment(x.id, reasons)); }}
      footer={<DialogFooter submitLabel={f("override")} onCancel={() => setLimit(undefined)} busy={isBusy}
        disabled={limit.lines.some(line => !reasons[line.line_id]?.trim())} />}>
      {error && <Notice tone="danger" role="alert">{error}</Notice>}
      {limit.lines.map(line => <label className={s.field} key={line.line_id}>
        {t("lineNo", {no: String(x.lines.find(row => row.id === line.line_id)?.line_no ?? "")})}
        <span>{f("toleranceDetails", {ordered: line.ordered, shipped: line.shipped, current: line.this_shipment, limit: line.limit})}</span>
        {f("reason")}<input maxLength={2000} value={reasons[line.line_id] ?? ""}
          onChange={event => setReasons(old => ({...old, [line.line_id]: event.target.value}))} />
      </label>)}
    </Dialog>}
    {dialog === "deliver" && <DeliverDialog shipment={x} busy={isBusy} onClose={() => setDialog(null)}
      onConfirm={body => void run("deliver", () => deliverShipment(x.id, body))} />}
    {dialog === "fail" && <FailDialog busy={isBusy} onClose={() => setDialog(null)} onConfirm={body => void run("fail", () => failShipment(x.id, body))} />}
    {dialog === "reschedule" && <RescheduleDialog shipment={x} busy={isBusy} onClose={() => setDialog(null)}
      onConfirm={body => void run("reschedule", () => rescheduleShipment(x.id, body))} />}
    {dialog === "close" && <ReasonDialog title={t("closeDialog.title")} description={t("closeDialog.text")} confirmLabel={t("actions.close")}
      busy={isBusy} danger onClose={() => setDialog(null)} onConfirm={reason => void run("close", () => closeShipment(x.id, reason))} />}
    {dialog === "cancel" && <ReasonDialog title={t("cancelDialog.title")} description={t("cancelDialog.text")} confirmLabel={t("actions.cancel")}
      busy={isBusy} danger onClose={() => setDialog(null)} onConfirm={reason => void run("cancel", () => cancelShipment(x.id, reason))} />}
  </PageFrame>;
}

const optionalDecimal = (v: string) => !v.trim() || DECIMAL.test(v.trim());

export function DeliverDialog({ shipment, busy, onClose, onConfirm }: { shipment: Shipment; busy: boolean; onClose: () => void; onConfirm: (body: DeliverBody) => void }) {
  const t = useTranslations("shipping");
  const fmt = useFormatter();
  const locale = useLocale();
  const unit = useUnitLabel();
  const productName = useProductName();
  const pickup = shipment.delivery_method === "pickup" || shipment.delivery_method === "customer_pickup";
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
  // A product line is named by its product (its description is empty); a legacy line by its typed description.
  const lineName = (l: Shipment["lines"][number]) => (l.product_type ? productName(l.product_type) : l.description);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!ok || busy) return;
    onConfirm({ received_by_name: name.trim(), delivery_notes: notes.trim() || null,
      lines: short.map(l => ({ line_id: l.id, delivered_quantity: taken[l.id].trim() })),
      refusal_reason: short.length ? (reason as DeliveryReason) : null, refusal_details: short.length ? details.trim() || null : null,
      received_weight: weight.trim() || null, received_weight_unit: weightUnit });
  }
  return <Dialog title={title} busy={busy} onClose={onClose} onSubmit={submit}
    footer={<DialogFooter submitLabel={t("deliverDialog.confirm")} onCancel={onClose} busy={busy} disabled={!ok} />}>
    <p className={s.muted} style={{ margin: 0 }}>{t("deliverDialog.text")}</p>
    <label className={s.field}>{t("fields.received_by_name")}<input required maxLength={200} value={name} disabled={busy} onChange={e => setName(e.target.value)} /></label>
    {!pickup && <fieldset style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className={s.muted}>{t("deliverDialog.lines")}</legend>
      {shipment.lines.map(l => <label key={l.id} className={s.field}>{`${l.line_no}. ${lineName(l)}`}
        <span className={s.actions}><input inputMode="decimal" dir="ltr" style={{ maxWidth: 120 }} value={taken[l.id]} disabled={busy}
          aria-label={`${t("lineFields.delivered_quantity")} ${l.line_no}`} onChange={e => setTaken(old => ({ ...old, [l.id]: e.target.value }))} />
          <span className={s.muted}>{t("deliverDialog.of", { quantity: fmt.quantity(l.quantity, unit(l.unit)) })}</span></span>
      </label>)}
    </fieldset>}
    {short.length > 0 && <>
      <Notice tone="warning">{t("deliverDialog.partial", {
        items: joinList(short.map(l => `${l.line_no}: ${fmt.quantity(String(Number(l.quantity) - Number(taken[l.id])), unit(l.unit))}`), locale) })}</Notice>
      <label className={s.field}>{t("deliverDialog.refusalReason")}
        <RecordCombobox aria-label={t("deliverDialog.refusalReason")} required value={reason} disabled={busy} onChange={selectedValue => setReason(selectedValue as DeliveryReason)}>
          <option value="">—</option>{DELIVERY_REASONS.map(r => <option key={r} value={r}>{t(`returns.reasons.${r}`)}</option>)}
        </RecordCombobox></label>
      <label className={s.field}>{t("deliverDialog.refusalDetails")}<textarea maxLength={2000} value={details} disabled={busy} onChange={e => setDetails(e.target.value)} /></label>
    </>}
    <div className={s.grid}>
      <label className={s.field}>{t("deliverDialog.receivedWeight")}<input inputMode="decimal" dir="ltr" value={weight} disabled={busy} onChange={e => setWeight(e.target.value)} /></label>
      <label className={s.field}>{t("dispatchDialog.weightUnit")}
        <UnitSelect value={weightUnit} onChange={v => setWeightUnit(v || "kg")} groups={["weight"]} ariaLabel={t("dispatchDialog.weightUnit")} /></label>
    </div>
    <label className={s.field}>{t("fields.delivery_notes")}<textarea maxLength={2000} value={notes} disabled={busy} onChange={e => setNotes(e.target.value)} /></label>
  </Dialog>;
}

export function FailDialog({ busy, onClose, onConfirm }: { busy: boolean; onClose: () => void; onConfirm: (body: { reason: DeliveryReason; details: string | null }) => void }) {
  const t = useTranslations("shipping");
  const [reason, setReason] = useState<DeliveryReason | "">("");
  const [details, setDetails] = useState("");
  const ok = Boolean(reason) && (reason !== "other" || Boolean(details.trim()));
  return <Dialog title={t("failDialog.title")} size="sm" busy={busy} onClose={onClose}
    onSubmit={e => { e.preventDefault(); if (ok && !busy) onConfirm({ reason: reason as DeliveryReason, details: details.trim() || null }); }}
    footer={<DialogFooter submitLabel={t("failDialog.confirm")} onCancel={onClose} busy={busy} disabled={!ok} danger />}>
    <p className={s.muted} style={{ margin: 0 }}>{t("failDialog.text")}</p>
    <label className={s.field}>{t("failDialog.reason")}
      <RecordCombobox aria-label={t("failDialog.reason")} required value={reason} disabled={busy} onChange={selectedValue => setReason(selectedValue as DeliveryReason)}>
        <option value="">—</option>{DELIVERY_REASONS.map(r => <option key={r} value={r}>{t(`returns.reasons.${r}`)}</option>)}
      </RecordCombobox></label>
    <label className={s.field}>{t("failDialog.details")}<textarea maxLength={2000} required={reason === "other"} value={details} disabled={busy} onChange={e => setDetails(e.target.value)} /></label>
  </Dialog>;
}

function RescheduleDialog({ shipment, busy, onClose, onConfirm }: { shipment: Shipment; busy: boolean; onClose: () => void; onConfirm: (body: RescheduleBody) => void }) {
  const t = useTranslations("shipping");
  const [date, setDate] = useState(todayIso());
  return <Dialog title={t("rescheduleDialog.title")} size="sm" busy={busy} onClose={onClose} onSubmit={event => {
    event.preventDefault();
    if (date && !busy) onConfirm({shipment_date: date});
  }} footer={<DialogFooter submitLabel={t("rescheduleDialog.confirm")} onCancel={onClose} busy={busy} disabled={!date} />}>
    <p>{t("rescheduleDialog.text", {n: String(shipment.attempt + 1)})}</p>
    <label className={s.field}>{t("fields.date")}<input type="date" required value={date} disabled={busy} onChange={event => setDate(event.target.value)} /></label>
  </Dialog>;
}
