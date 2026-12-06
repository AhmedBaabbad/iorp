"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Combobox } from "@/components/ui/Combobox";
import { UnitSelect } from "@/components/forms/UnitSelect";
import { Dialog } from "@/components/ui/Dialog";
import { Pagination } from "@/components/pagination";
import { PageFrame } from "@/components/layout/page-frame";
import { usePermission } from "@/features/auth/permission-hooks";
import { useListPage } from "@/hooks/useListPage";
import { useFormatter } from "@/hooks/useFormatter";
import { TransportDialog } from "./TripTransportDialog";
import { useListName } from "@/features/masterdata";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import s from "@/features/production-demands/demands.module.css";
import { S } from "@/lib/shipping-permissions";
import { queryString } from "@/lib/page-response";
import { deliverShipment, downloadTripManifest, failShipment, getShipment } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import { availableTripNotes, changeTrip, createTrip, getTrip, listTrips, TRIP_STATUSES, updateTrip,
  type Batch, type Trip, type TripRow, type TripStatus } from "../trips";
import type { Shipment } from "../types";
import { FormBox } from "./FormBox";
import { DeliverDialog, FailDialog } from "./ShipmentDetail";
import { ShipmentStatusBadge } from "./ShipmentStatusBadge";

const FILTERS = {status: "", date_from: "", date_to: ""};

export function TripBadge({shared, customers}: {shared: boolean; customers: number}) {
  const t = useTranslations("shipping.trips");
  return <span className={s.badge}>{shared ? t("shared", {count: customers}) : t("dedicated")}</span>;
}

export function BatchLabel({batch}: {batch: Batch}) {
  const t = useTranslations("shipping.trips");
  return batch.batch == null ? t("plannedBatch", {total: batch.total, order: batch.order_no})
    : t("batchRank", {batch: batch.batch, total: batch.total, order: batch.order_no});
}

function Status({status}: {status: TripStatus}) {
  const t = useTranslations("shipping.trips");
  return <span className={s.badge}>{t(`statuses.${status}`)}</span>;
}

export function TripsList() {
  const router = useRouter();
  const t = useTranslations("shipping.trips");
  const errors = useTranslations("shipping.errors");
  const fmt = useFormatter();
  const canManage = usePermission(S.TRIPS_MANAGE);
  const page = useListPage<TripRow>(FILTERS);
  const {params, accept} = page;
  const [rows, setRows] = useState<TripRow[]>([]);
  const [create, setCreate] = useState(false);
  const [error, setError] = useState("");
  const query = queryString(params).replace(/^\?/, "");
  useEffect(() => {
    let active = true;
    listTrips(query).then(result => { if (active) accept(result, setRows); })
      .catch(error => { if (active) setError(shippingErrorMessage(error, errors)); });
    return () => { active = false; };
  }, [query, accept, errors]);
  return <PageFrame title={t("title")} action={canManage && <button type="button" className={s.button} onClick={() => setCreate(true)}>{t("create")}</button>}>
    {error && <p role="alert">{error}</p>}
    <div className={s.toolbar}>
      <Combobox label={t("status")} value={page.filters.status} placeholder={t("allStatuses")}
        options={TRIP_STATUSES.map(id => ({id, name: t(`statuses.${id}`)}))} onChange={id => page.set("status", id)} />
      <label className={s.field}>{t("dateFrom")}<input type="date" value={page.filters.date_from} onChange={event => page.set("date_from", event.target.value)} /></label>
      <label className={s.field}>{t("dateTo")}<input type="date" value={page.filters.date_to} onChange={event => page.set("date_to", event.target.value)} /></label>
    </div>
    <div className={s.tableWrap}><table className={s.table}>
      <thead><tr>{(["number", "date", "transport", "customers", "notes", "sharing", "status"] as const).map(key => <th key={key}>{t(key)}</th>)}</tr></thead>
      <tbody>{rows.map(trip => <tr key={trip.id}>
        <td><Link href={`/shipping/trips/${trip.id}`}>{trip.trip_no}</Link></td><td>{fmt.date(trip.trip_date)}</td>
        <td>{[trip.driver_name, trip.vehicle_plate, trip.carrier_name].filter(Boolean).join(" · ")}</td>
        <td>{trip.customer_count}</td><td>{trip.note_count}</td><td><TripBadge shared={trip.shared} customers={trip.customer_count} /></td>
        <td><Status status={trip.status} /> {trip.has_exceptions && <span className={s.badge}>{t("exceptions")}</span>}</td>
      </tr>)}</tbody>
    </table></div>
    <Pagination {...page.pagination} disabled={page.pending} />
    {create && <TransportDialog onClose={() => setCreate(false)} onSave={async form => {
      const trip = await createTrip(form);
      router.push(`/shipping/trips/${trip.id}`);
    }} />}
  </PageFrame>;
}

function NotePicker({onClose, onPick}: { onClose: () => void; onPick: (id: string) => void}) {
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
  return <Dialog title={t("addNote")} onClose={onClose} footer={
    <button type="button" className={s.button} disabled={!chosen} onClick={() => onPick(chosen)}>{t("addNote")}</button>
  }>
    <Combobox label={t("selectNote")} value={chosen} options={options} onSearch={setQuery} onChange={setChosen}/>
    {error && <p role="alert">{error}</p>}
  </Dialog>;
}

export function TripDetail({id}: {id: string}) {
  const t = useTranslations("shipping.trips");
  const errors = useTranslations("shipping.errors");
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
  const [dialog, setDialog] = useState<"edit" | "add" | "depart" | "cancel" | null>(null);
  const [outcome, setOutcome] = useState<{action: "deliver" | "fail"; shipment: Shipment}>();
  const [gate, setGate] = useState("");
  const [gateUnit, setGateUnit] = useState("kg");
  const [receiver, setReceiver] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [limits, setLimits] = useState<{line_id: string; shipment_id: string; ordered: string; shipped: string; this_shipment: string; limit: string}[]>([]);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const refresh = useCallback(async () => setTrip(await getTrip(id)), [id]);
  useEffect(() => { void refresh().catch(error => setError(shippingErrorMessage(error, errors))); }, [refresh, errors]);
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setError("");
    try { await action(); await refresh(); setDialog(null); setOutcome(undefined); setLimits([]); }
    catch (error) {
      const detail = (error as {details?: {detail?: {override_allowed?: boolean; lines?: typeof limits; shipment_id?: string}}})?.details?.detail;
      if (canOverride && detail?.override_allowed && detail.lines) setLimits(detail.lines);
      // Name the delivery note the error is about (e.g. the one still missing its address).
      const note = detail?.shipment_id ? trip?.stops.flatMap(stop => stop.notes).find(row => row.id === detail.shipment_id) : undefined;
      setError(shippingErrorMessage(error, errors) + (note ? ` (${note.number})` : ""));
    } finally { setBusy(false); }
  }
  const planning = trip?.status === "planning";
  const button = (label: string, action: () => void) => <button type="button" className={s.button} disabled={busy} onClick={action}>{label}</button>;
  const quantities = (values: Record<string, string>) => Object.entries(values).map(([unit, value]) => fmt.quantity(value, unit)).join(" · ");
  const divider = (current: number, change: number) => {
    if (!trip) return;
    const ids = trip.stops.map(stop => stop.id);
    const moved = ids.splice(current, 1)[0];
    ids.splice(current + change, 0, moved);
    void run(() => changeTrip(id, "stops", "PUT", {stop_ids: ids}));
  };
  return <PageFrame title={trip?.trip_no ?? t("title")} action={<Link href="/shipping/trips">{t("title")}</Link>}>
    {error && <p role="alert">{error}</p>}
    {trip && <>
      <p><Status status={trip.status} /> {trip.has_exceptions && <span className={s.badge}>{t("exceptions")}</span>} <TripBadge shared={trip.shared} customers={trip.customer_count}/></p>
      <div className={s.actions}>
        {planning && canDepart && button(t("depart"), () => { setDialog("depart"); setLimits([]); setReasons({}); })}
        {planning && canManage && button(t("editTrip"), () => setDialog("edit"))}
        {planning && canManage && button(t("cancel"), () => setDialog("cancel"))}
        {trip.status === "departed" && canComplete && !trip.stops.some(stop => stop.notes.some(note => note.current_attempt && note.status === "dispatched"))
          && button(t("complete"), () => void run(() => changeTrip(id, "complete", "POST")))}
        {button(t("manifestArabic"), () => void run(() => downloadTripManifest(id, "ar")))}
        {button(t("manifestEnglish"), () => void run(() => downloadTripManifest(id, "en")))}
      </div>
      <FormBox number={1} title={t("transport")}>
        <p>{fmt.date(trip.trip_date)}</p>
        <p>{[trip.driver_name, trip.driver_phone, trip.vehicle_plate, trip.vehicle_type && vehicleType(trip.vehicle_type),
          trip.carrier_name, trip.tracking_no].filter(Boolean).join(" · ")}</p>
        {trip.notes && <p>{trip.notes}</p>}
      </FormBox>
      <FormBox number={2} title={t("stops")}>
        {planning && canManage && button(t("addNote"), () => setDialog("add"))}
        <div className={s.tableWrap}><table className={s.table}><thead><tr>
          <th>{t("stop")}</th><th>{t("customers")}</th><th>{t("notes")}</th><th>{t("quantities")}</th><th>{t("netWeight")}</th>
        </tr></thead><tbody>{trip.stops.map((stop, index) => <tr key={stop.id}>
          <td>{stop.sequence}
            {planning && canManage && <div className={s.actions}>
              {index > 0 && button(t("moveUp"), () => divider(index, -1))}
              {index + 1 < trip.stops.length && button(t("moveDown"), () => divider(index, 1))}
            </div>}</td><td>{stop.customer_name}{stop.notes[0]?.city && <p>{cityName(stop.notes[0].city)}</p>}</td>
          <td>{stop.notes.map(note => <div key={note.id}><Link href={`/shipments/${note.id}`}>{note.number}</Link>
            {note.batches.map(batch => <p key={batch.order_id}><BatchLabel batch={batch}/></p>)}
            {planning && canManage && button(t("removeNote"), () => void run(() => changeTrip(id, `notes/${note.id}`, "DELETE")))}
          </div>)}</td>
          <td>{stop.notes.map(note => <p key={note.id}>{quantities(note.quantities)}</p>)}</td>
          <td>{stop.notes.map(note => <p key={note.id}>{note.net_weight && fmt.quantity(note.net_weight, "kg")}</p>)}</td>
        </tr>)}</tbody></table></div>
      </FormBox>
      <FormBox number={3} title={t("load")}>
        <p>{t("loadCounts", {customers: trip.customer_count, notes: trip.note_count})}</p>
        <p>{quantities(trip.quantities)}</p>
        {trip.net_weight && <p>{t("netWeight")} {fmt.quantity(trip.net_weight, "kg")}</p>}
        {trip.packaging_weight != null && <p>{t("packagingWeight")} {fmt.quantity(trip.packaging_weight, "kg")}</p>}
        {trip.other_weight != null && <p>{t("otherWeight")} {fmt.quantity(trip.other_weight, "kg")}</p>}
        {trip.gross_weight != null && <p>{t("grossWeight")} {fmt.quantity(trip.gross_weight, "kg")}</p>}
        {trip.gate_weight_kg && <p>{t("gateWeight")} {fmt.quantity(trip.gate_weight_kg, "kg")}</p>}
        {trip.weight_check && <p>{t(trip.weight_check.within_tolerance ? "difference" : "outsideTolerance")} {fmt.quantity(trip.weight_check.difference_kg, "kg")}</p>}
      </FormBox>
      <FormBox number={4} title={t("outcomes")}>
        {trip.stops.map(stop => <div key={stop.id}><h3>{stop.customer_name}</h3>{stop.notes.map(note => <p key={note.id}>
          <Link href={`/shipments/${note.id}`}>{note.number}</Link> <ShipmentStatusBadge status={note.status} />
          {note.current_attempt && note.status === "dispatched" && (["deliver", "fail"] as const).map(action =>
            (action === "deliver" ? canDeliver : canFail) && <span key={action}>{button(t(action), () => {
              void getShipment(note.id).then(shipment => setOutcome({action, shipment})).catch(error => setError(shippingErrorMessage(error, errors)));
            })}</span>)}
        </p>)}</div>)}
      </FormBox>
      <FormBox number={5} title={t("history")}>
        <ul>{trip.history.map((entry, index) => <li key={index}>{t(`events.${entry.action.split(".")[1]}`)} · {fmt.dateTime(entry.at)} {entry.reason}</li>)}</ul>
      </FormBox>
      {dialog === "edit" && <TransportDialog trip={trip} onClose={() => setDialog(null)} onSave={async body => {
        setTrip(await updateTrip(id, body)); setDialog(null);
      }} />}
      {dialog === "add" && <NotePicker onClose={() => setDialog(null)}
        onPick={noteId => void run(() => changeTrip(id, "notes", "POST", {shipment_ids: [noteId]}))} />}
      {dialog === "cancel" && <ReasonDialog title={t("cancel")} description={t("cancelHint")} confirmLabel={t("cancel")}
        busy={busy} onClose={() => setDialog(null)} onConfirm={reason => void run(() => changeTrip(id, "cancel", "POST", {reason}))} />}
      {dialog === "depart" && <Dialog title={t("depart")} onClose={() => setDialog(null)} busy={busy} onSubmit={event => {
        event.preventDefault(); void run(() => changeTrip(id, "depart", "POST", {gate_weight: gate || null, gate_weight_unit: gateUnit, received_by_name: trip.mode === "customer_pickup" ? (receiver ?? trip.driver_name) : null, overrides: reasons}));
      }} footer={<button type="submit" className={s.button} disabled={busy}>{t("depart")}</button>}>
        {trip.shared && <p>{t("sharedConfirmation", {count: trip.customer_count})}</p>}
        {error && <p role="alert">{error}</p>}
        {trip.mode === "customer_pickup" && <label className={s.field}>{t("receivedBy")}
          <input required value={receiver ?? trip.driver_name ?? ""} onChange={event => setReceiver(event.target.value)} /></label>}
        <label className={s.field}>{t("gateWeight")}<input type="number" min="0" step="0.001" value={gate} onChange={event => setGate(event.target.value)}/></label>
        <label className={s.field}>{t("gateUnit")}<UnitSelect value={gateUnit} groups={["weight"]} allowed={["kg", "ton"]}
          onChange={value => setGateUnit(value || "kg")} ariaLabel={t("gateUnit")} /></label>
        {limits.map(line => <label key={line.line_id} className={s.field}>
          {trip.stops.flatMap(stop => stop.notes).find(note => note.id === line.shipment_id)?.number}
          {" "}{t("overrideLine", {ordered: line.ordered, shipped: line.shipped, current: line.this_shipment, limit: line.limit})}
          <input required value={reasons[line.line_id] ?? ""} maxLength={2000} onChange={event => setReasons(old => ({...old, [line.line_id]: event.target.value}))}/>
        </label>)}
      </Dialog>}
      {outcome?.action === "deliver" && <DeliverDialog shipment={outcome.shipment} busy={busy} onClose={() => setOutcome(undefined)}
        onConfirm={body => void run(() => deliverShipment(outcome.shipment.id, body))} />}
      {outcome?.action === "fail" && <FailDialog busy={busy} onClose={() => setOutcome(undefined)}
        onConfirm={body => void run(() => failShipment(outcome.shipment.id, body))} />}
    </>}
  </PageFrame>;
}
