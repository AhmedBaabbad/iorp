"use client";
/** Trips (UI-UNIFIED): the list (filters, table, empty state) and one trip: header with ONE primary action, summary cards,
 *  then tabs — stops and load (with each note's outcome), transport, history. */
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Fragment, useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Combobox } from "@/components/ui/Combobox";
import { UnitSelect } from "@/components/forms/UnitSelect";
import { Dialog } from "@/components/ui/Dialog";
import { Tabs } from "@/components/ui/Tabs";
import { ListToolbar, Pagination } from "@/components/pagination";
import { PageFrame } from "@/components/layout/page-frame";
import { Detail, Details, DialogFooter, ListPanel, Notice, RecordHeader, StatusBadge, SummaryCards, Timeline, buttonClass,
  buttonStyles as layout, type RecordAction } from "@/components/ui/RecordLayout";
import { usePermission } from "@/features/auth/permission-hooks";
import { useListPage } from "@/hooks/useListPage";
import { useFormatter } from "@/hooks/useFormatter";
import { useListName } from "@/features/masterdata";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import s from "@/features/production-demands/demands.module.css";
import { S } from "@/lib/shipping-permissions";
import { queryString } from "@/lib/page-response";
import { deliverShipment, downloadTripManifest, failShipment, getShipment } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import { availableTripNotes, changeTrip, createTrip, getTrip, listTrips, TRIP_STATUSES, updateTrip,
  type Batch, type Trip, type TripRow } from "../trips";
import type { Shipment } from "../types";
import { DeliverDialog, FailDialog } from "./ShipmentDetail";
import { ShipmentStatusBadge, TripStatusBadge } from "./ShipmentStatusBadge";
import { TransportDialog } from "./TripTransportDialog";

const FILTERS = {status: "", date_from: "", date_to: "", search: ""};
type LimitLine = {line_id: string; shipment_id: string; ordered: string; shipped: string; this_shipment: string; limit: string};

export function TripBadge({shared, customers}: {shared: boolean; customers: number}) {
  const t = useTranslations("shipping.trips");
  return <StatusBadge tone={shared ? "warning" : "neutral"}>{shared ? t("shared", {count: customers}) : t("dedicated")}</StatusBadge>;
}

export function BatchLabel({batch}: {batch: Batch}) {
  const t = useTranslations("shipping.trips");
  return batch.batch == null ? t("plannedBatch", {total: batch.total, order: batch.order_no})
    : t("batchRank", {batch: batch.batch, total: batch.total, order: batch.order_no});
}

const transportText = (trip: TripRow) => (trip.mode === "carrier" ? [trip.carrier_name, trip.tracking_no] : [trip.driver_name, trip.vehicle_plate])
  .filter(Boolean).join(" · ");

export function TripsList() {
  const router = useRouter();
  const t = useTranslations("shipping.trips");
  const shipping = useTranslations("shipping");
  const errors = useTranslations("shipping.errors");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const canManage = usePermission(S.TRIPS_MANAGE);
  const page = useListPage<TripRow>(FILTERS);
  const {params, accept} = page;
  const [rows, setRows] = useState<TripRow[] | null>(null);
  const [create, setCreate] = useState(false);
  const [error, setError] = useState("");
  const query = queryString(params).replace(/^\?/, "");
  useEffect(() => {
    let active = true;
    listTrips(query).then(result => { if (active) accept(result, setRows); })
      .catch(error => { if (active) setError(shippingErrorMessage(error, errors)); });
    return () => { active = false; };
  }, [query, accept, errors]);
  return <PageFrame section="Shipping" title={t("title")} action={canManage && <button type="button" className={buttonClass("primary")} onClick={() => setCreate(true)}>{t("create")}</button>}>
    <ListToolbar search={page.filters.search} onSearch={value => page.set("search", value)} searchHint={t("searchHint")}
      onClear={page.clear} hasFilters={page.hasFilters}>
      <Combobox label={t("status")} value={page.filters.status} placeholder={t("allStatuses")}
        options={TRIP_STATUSES.map(id => ({id, name: t(`statuses.${id}`)}))} onChange={id => page.set("status", id)} />
      <label className={s.field}>{t("dateFrom")}<input type="date" value={page.filters.date_from} onChange={event => page.set("date_from", event.target.value)} /></label>
      <label className={s.field}>{t("dateTo")}<input type="date" value={page.filters.date_to} min={page.filters.date_from || undefined} onChange={event => page.set("date_to", event.target.value)} /></label>
    </ListToolbar>
    {error && <Notice tone="danger" role="alert">{error}</Notice>}
    {!error && rows === null && <p className={s.muted}>{messages("loading.default")}</p>}
    {!error && rows && <ListPanel label={t("title")} isEmpty={rows.length === 0} empty={t("empty")} emptyHint={t("emptyHint")}
      footer={<Pagination {...page.pagination} disabled={page.pending} />}>
      <table className={s.table} aria-label={t("title")}>
        <thead><tr>{(["number", "date", "transport", "customers", "status"] as const).map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
        <tbody>{rows.map(trip => <tr key={trip.id}>
          <td><Link href={`/shipping/trips/${trip.id}`}><bdi dir="ltr">{trip.trip_no}</bdi></Link>
            <div className={s.muted}>{shipping(`methods.${trip.mode}`)}</div></td>
          <td>{fmt.date(trip.trip_date)}</td>
          <td><bdi>{transportText(trip) || "—"}</bdi></td>
          <td>{t("loadCounts", {customers: trip.customer_count, notes: trip.note_count})}
            <div><TripBadge shared={trip.shared} customers={trip.customer_count} /></div></td>
          <td><TripStatusBadge status={trip.status} />
            {trip.has_exceptions && <div><StatusBadge tone="warning">{t("exceptions")}</StatusBadge></div>}</td>
        </tr>)}</tbody>
      </table>
    </ListPanel>}
    {create && <TransportDialog onClose={() => setCreate(false)} onSave={async form => {
      const trip = await createTrip(form);
      router.push(`/shipping/trips/${trip.id}`);
    }} />}
  </PageFrame>;
}

function NotePicker({onClose, onPick, busy}: {onClose: () => void; onPick: (id: string) => void; busy: boolean}) {
  const t = useTranslations("shipping.trips");
  const errors = useTranslations("shipping.errors");
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<{id: string; name: string; detail: string}[]>([]);
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    availableTripNotes(query).then(rows => {
      if (active) setOptions(rows.map(row => ({id: row.id, name: row.number, detail: row.customer_name})));
    }).catch(error => { if (active) setError(shippingErrorMessage(error, errors)); });
    return () => { active = false; };
  }, [query, errors]);
  return <Dialog title={t("addNote")} size="sm" busy={busy} onClose={onClose}
    onSubmit={event => { event.preventDefault(); if (chosen) onPick(chosen); }}
    footer={<DialogFooter submitLabel={t("addNote")} onCancel={onClose} busy={busy} disabled={!chosen} />}>
    <Combobox label={t("selectNote")} value={chosen} options={options} onSearch={setQuery} onChange={setChosen} required />
    {error && <Notice tone="danger" role="alert">{error}</Notice>}
  </Dialog>;
}

export function TripDetail({id}: {id: string}) {
  const t = useTranslations("shipping.trips");
  const shipping = useTranslations("shipping");
  const errors = useTranslations("shipping.errors");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const cityName = useListName("city", key => key);
  const vehicleType = useListName("vehicle_type", key => key);
  const canManage = usePermission(S.TRIPS_MANAGE);
  const canDepart = usePermission(S.TRIPS_DISPATCH);
  const canComplete = usePermission(S.TRIPS_COMPLETE);
  const canDeliver = usePermission(S.SHIPMENTS_DELIVER);
  const canFail = usePermission(S.SHIPMENTS_FAIL);
  const canOverride = usePermission(S.FULFILMENT_OVERRIDE);
  const [trip, setTrip] = useState<Trip>();
  const [loadError, setLoadError] = useState("");
  const [dialog, setDialog] = useState<"edit" | "add" | "depart" | "cancel" | null>(null);
  const [outcome, setOutcome] = useState<{action: "deliver" | "fail"; shipment: Shipment}>();
  const [gate, setGate] = useState("");
  const [gateUnit, setGateUnit] = useState("kg");
  const [receiver, setReceiver] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [limits, setLimits] = useState<LimitLine[]>([]);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const refresh = useCallback(async () => setTrip(await getTrip(id)), [id]);
  useEffect(() => { void refresh().catch(error => setLoadError(shippingErrorMessage(error, errors))); }, [refresh, errors]);
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); await refresh(); setDialog(null); setOutcome(undefined); setLimits([]); }
    catch (error) {
      const detail = (error as {details?: {detail?: {override_allowed?: boolean; lines?: LimitLine[]; shipment_id?: string}}})?.details?.detail;
      if (canOverride && detail?.override_allowed && detail.lines) setLimits(detail.lines);
      // Name the delivery note the error is about (e.g. the one still missing its address).
      const note = detail?.shipment_id ? trip?.stops.flatMap(stop => stop.notes).find(row => row.id === detail.shipment_id) : undefined;
      setError(shippingErrorMessage(error, errors) + (note ? ` (${note.number})` : ""));
    } finally { setBusy(false); }
  }
  const back = <Link href="/shipping/trips" className={buttonClass()}>{t("back")}</Link>;
  if (!trip) return <PageFrame section="Shipping" title={t("title")} action={back}>
    {loadError ? <Notice tone="danger" role="alert">{loadError}</Notice> : <p className={s.muted}>{messages("loading.default")}</p>}
  </PageFrame>;

  const planning = trip.status === "planning";
  const pickup = trip.mode === "customer_pickup";
  const pending = trip.stops.some(stop => stop.notes.some(note => note.current_attempt && note.status === "dispatched"));
  const kg = (value?: string | null) => (value != null ? fmt.quantity(value, "kg") : "—");
  const quantities = (values: Record<string, string>) => Object.entries(values).map(([unit, value]) => fmt.quantity(value, unit)).join(" · ") || "—";
  const move = (current: number, change: number) => {
    const ids = trip.stops.map(stop => stop.id);
    const [moved] = ids.splice(current, 1);
    ids.splice(current + change, 0, moved);
    void run(() => changeTrip(id, "stops", "PUT", {stop_ids: ids}));
  };
  const openOutcome = (action: "deliver" | "fail", noteId: string) => void getShipment(noteId)
    .then(shipment => setOutcome({action, shipment})).catch(error => setError(shippingErrorMessage(error, errors)));
  const startDepart = () => { setDialog("depart"); setLimits([]); setReasons({}); setError(""); };

  const primary: RecordAction | null = planning && canDepart ? {key: "depart", label: t("depart"), onClick: startDepart, disabled: busy || trip.note_count === 0}
    : trip.status === "departed" && canComplete && !pending ? {key: "complete", label: t("complete"), disabled: busy,
      onClick: () => void run(() => changeTrip(id, "complete", "POST"))} : null;
  const secondary: RecordAction[] = planning && canManage ? [
    {key: "add", label: t("addNote"), onClick: () => setDialog("add"), disabled: busy},
    {key: "edit", label: t("editTrip"), onClick: () => setDialog("edit"), disabled: busy},
  ] : [];
  const print: RecordAction[] = [
    {key: "ar", label: t("manifestArabic"), onClick: () => void run(() => downloadTripManifest(id, "ar")), disabled: busy},
    {key: "en", label: t("manifestEnglish"), onClick: () => void run(() => downloadTripManifest(id, "en")), disabled: busy},
  ];
  const danger: RecordAction[] = planning && canManage ? [{key: "cancel", label: t("cancel"), onClick: () => setDialog("cancel"), disabled: busy}] : [];
  const transport = transportText(trip);

  const stopsTab = trip.stops.length === 0 ? <p className={s.muted}>{t("noStops")}</p> : <div className={s.tableWrap}>
    <table className={s.table} aria-label={t("tabStops")}>
      <thead><tr><th>{t("stop")}</th><th>{t("customer")}</th><th>{t("note")}</th><th>{t("quantities")}</th><th>{t("netWeight")}</th>
        <th>{t("status")}</th><th>{t("actionsColumn")}</th></tr></thead>
      <tbody>{trip.stops.map((stop, index) => <Fragment key={stop.id}>{stop.notes.map((note, row) => <tr key={note.id}>
        {row === 0 && <>
          <td rowSpan={stop.notes.length}><strong>{stop.sequence}</strong>
            {planning && canManage && trip.stops.length > 1 && <div className={layout.rowActions}>
              {index > 0 && <button type="button" className={`${buttonClass()} ${layout.small}`} disabled={busy} aria-label={t("moveUp")}
                onClick={() => move(index, -1)}>↑</button>}
              {index + 1 < trip.stops.length && <button type="button" className={`${buttonClass()} ${layout.small}`} disabled={busy}
                aria-label={t("moveDown")} onClick={() => move(index, 1)}>↓</button>}
            </div>}</td>
          <td rowSpan={stop.notes.length}><strong>{stop.customer_name}</strong>
            {note.city && <div className={s.muted}>{cityName(note.city)}</div>}
            {note.address && <div className={s.muted}>{note.address}</div>}</td>
        </>}
        <td><Link href={`/shipments/${note.id}`}><bdi dir="ltr">{note.number}</bdi></Link>
          {note.batches.map(batch => <div key={batch.order_id} className={s.muted}><BatchLabel batch={batch} /></div>)}</td>
        <td><bdi>{quantities(note.quantities)}</bdi></td>
        <td><bdi dir="ltr">{kg(note.net_weight)}</bdi></td>
        <td><ShipmentStatusBadge status={note.status} /></td>
        <td><div className={layout.rowActions}>
          {planning && canManage && <button type="button" className={`${buttonClass("danger")} ${layout.small}`} disabled={busy}
            onClick={() => void run(() => changeTrip(id, `notes/${note.id}`, "DELETE"))}>{t("removeNote")}</button>}
          {note.current_attempt && note.status === "dispatched" && canDeliver && <button type="button" className={`${buttonClass("primary")} ${layout.small}`}
            disabled={busy} onClick={() => openOutcome("deliver", note.id)}>{t("deliver")}</button>}
          {note.current_attempt && note.status === "dispatched" && canFail && <button type="button" className={`${buttonClass("danger")} ${layout.small}`}
            disabled={busy} onClick={() => openOutcome("fail", note.id)}>{t("fail")}</button>}
        </div></td>
      </tr>)}</Fragment>)}</tbody>
    </table></div>;

  const transportTab = <Details>
    <Detail label={t("mode")}>{shipping(`methods.${trip.mode}`)}</Detail>
    <Detail label={t("date")}>{fmt.date(trip.trip_date)}</Detail>
    {trip.mode === "carrier" ? <>
      <Detail label={t("carrier")}>{trip.carrier_name ?? "—"}</Detail>
      <Detail label={t("tracking")}><bdi dir="ltr">{trip.tracking_no ?? "—"}</bdi></Detail>
    </> : <>
      <Detail label={t("driver")}>{trip.driver_name ?? "—"}</Detail>
      <Detail label={t("phone")}><bdi dir="ltr">{trip.driver_phone ?? "—"}</bdi></Detail>
      <Detail label={t("vehicle")}><bdi>{[trip.vehicle_plate, trip.vehicle_type && vehicleType(trip.vehicle_type)].filter(Boolean).join(" · ") || "—"}</bdi></Detail>
    </>}
    <Detail label={t("departedAt")}>{trip.departed_at ? fmt.dateTime(trip.departed_at) : "—"}</Detail>
    {trip.notes && <Detail label={t("remarks")}>{trip.notes}</Detail>}
  </Details>;

  const historyTab = trip.history.length === 0 ? <p className={s.muted}>{t("noHistory")}</p> : <Timeline items={trip.history.map((entry, index) => ({
    key: String(index), title: t(`events.${entry.action.split(".")[1]}`), meta: fmt.dateTime(entry.at), text: entry.reason ?? undefined,
  }))} />;

  return <PageFrame section="Shipping" title={trip.trip_no} subtitle={`${shipping(`methods.${trip.mode}`)} · ${fmt.date(trip.trip_date)}${transport ? ` · ${transport}` : ""}`} action={back}>
    {error && !dialog && <Notice tone="danger" role="alert">{error}</Notice>}
    <RecordHeader label={t("trip")} primary={primary} secondary={secondary} print={print} danger={danger} badges={<>
      <TripStatusBadge status={trip.status} />
      <TripBadge shared={trip.shared} customers={trip.customer_count} />
      {trip.has_exceptions && <StatusBadge tone="warning">{t("exceptions")}</StatusBadge>}
    </>} />
    {planning && trip.shared && <Notice tone="warning">{t("sharedConfirmation", {count: trip.customer_count})}</Notice>}
    <SummaryCards items={[
      {key: "load", label: t("load"), value: t("stopsCount", {stops: trip.stops.length, notes: trip.note_count})},
      {key: "quantities", label: t("quantities"), value: <bdi>{quantities(trip.quantities)}</bdi>},
      {key: "net", label: t("netWeight"), value: <bdi dir="ltr">{kg(trip.net_weight)}</bdi>},
      {key: "gross", label: t("grossWeight"), value: <bdi dir="ltr">{kg(trip.gross_weight)}</bdi>,
        hint: trip.packaging_weight != null || trip.other_weight != null
          ? `${t("packagingWeight")} ${kg(trip.packaging_weight)} · ${t("otherWeight")} ${kg(trip.other_weight)}` : undefined},
      {key: "gate", label: t("gateWeight"), value: <bdi dir="ltr">{kg(trip.gate_weight_kg)}</bdi>, danger: trip.weight_check ? !trip.weight_check.within_tolerance : false,
        hint: trip.weight_check ? `${t(trip.weight_check.within_tolerance ? "difference" : "outsideTolerance")}: ${kg(trip.weight_check.difference_kg)}` : undefined},
    ]} />
    <Tabs label={t("trip")} items={[
      {id: "stops", label: t("tabStops"), content: stopsTab},
      {id: "transport", label: t("tabTransport"), content: transportTab},
      {id: "history", label: t("tabHistory"), content: historyTab},
    ]} />
    {dialog === "edit" && <TransportDialog trip={trip} onClose={() => setDialog(null)} onSave={async body => {
      setTrip(await updateTrip(id, body)); setDialog(null);
    }} />}
    {dialog === "add" && <NotePicker busy={busy} onClose={() => setDialog(null)}
      onPick={noteId => void run(() => changeTrip(id, "notes", "POST", {shipment_ids: [noteId]}))} />}
    {dialog === "cancel" && <ReasonDialog title={t("cancel")} description={t("cancelHint")} confirmLabel={t("cancel")} danger
      busy={busy} onClose={() => setDialog(null)} onConfirm={reason => void run(() => changeTrip(id, "cancel", "POST", {reason}))} />}
    {dialog === "depart" && <Dialog title={t("depart")} onClose={() => setDialog(null)} busy={busy} onSubmit={event => {
      event.preventDefault();
      void run(() => changeTrip(id, "depart", "POST", {gate_weight: gate || null, gate_weight_unit: gateUnit,
        received_by_name: pickup ? (receiver ?? trip.driver_name) : null, overrides: reasons}));
    }} footer={<DialogFooter submitLabel={t("depart")} onCancel={() => setDialog(null)} busy={busy}
      disabled={limits.some(line => !reasons[line.line_id]?.trim())} />}>
      {trip.shared && <Notice tone="warning">{t("sharedConfirmation", {count: trip.customer_count})}</Notice>}
      {error && <Notice tone="danger" role="alert">{error}</Notice>}
      {pickup && <label className={s.field}>{t("receivedBy")}
        <input required maxLength={255} value={receiver ?? trip.driver_name ?? ""} onChange={event => setReceiver(event.target.value)} /></label>}
      <div className={s.grid}>
        <label className={s.field}>{t("gateWeight")}<input type="number" min="0" step="0.001" dir="ltr" value={gate} onChange={event => setGate(event.target.value)}/></label>
        <label className={s.field}>{t("gateUnit")}<UnitSelect value={gateUnit} groups={["weight"]} allowed={["kg", "ton"]}
          onChange={value => setGateUnit(value || "kg")} ariaLabel={t("gateUnit")} /></label>
      </div>
      {limits.map(line => <label key={line.line_id} className={s.field}>
        <span><bdi dir="ltr">{trip.stops.flatMap(stop => stop.notes).find(note => note.id === line.shipment_id)?.number}</bdi>{" — "}
          {t("overrideLine", {ordered: line.ordered, shipped: line.shipped, current: line.this_shipment, limit: line.limit})}</span>
        <input required value={reasons[line.line_id] ?? ""} maxLength={2000} onChange={event => setReasons(old => ({...old, [line.line_id]: event.target.value}))}/>
      </label>)}
    </Dialog>}
    {outcome?.action === "deliver" && <DeliverDialog shipment={outcome.shipment} busy={busy} onClose={() => setOutcome(undefined)}
      onConfirm={body => void run(() => deliverShipment(outcome.shipment.id, body))} />}
    {outcome?.action === "fail" && <FailDialog busy={busy} onClose={() => setOutcome(undefined)}
      onConfirm={body => void run(() => failShipment(outcome.shipment.id, body))} />}
  </PageFrame>;
}
