"use client";
import {useState} from "react";
import {useTranslations} from "next-intl";
import {Dialog} from "@/components/ui/Dialog";
import {Combobox} from "@/components/ui/Combobox";
import {DialogFooter, Notice} from "@/components/ui/RecordLayout";
import {ListSelect, useListName} from "@/features/masterdata";
import {TransportSelection} from "@/features/reference-directory/DirectorySelect";
import s from "@/features/production-demands/demands.module.css";
import {shippingErrorMessage, todayIso} from "../shipping-errors";
import type {TripDraft, TripMode, Trip} from "../trips";

export function TransportDialog({trip, shipmentId, onClose, onSave}: {trip?: Trip; shipmentId?: string; onClose: () => void; onSave: (body: TripDraft) => Promise<void>}) {
  const t = useTranslations("shipping.trips");
  const shipping = useTranslations("shipping");
  const directory = useTranslations("directory");
  const errors = useTranslations("shipping.errors");
  const vehicleTypeName = useListName("vehicle_type");
  const [data, setData] = useState<TripDraft>(() => trip ? {
    mode: trip.mode, trip_date: trip.trip_date, driver_id: trip.driver_id, vehicle_id: trip.vehicle_id,
    carrier_id: trip.carrier_id, driver_name: trip.driver_name, driver_phone: trip.driver_phone, driver_id_no: trip.driver_id_no,
    driver_affiliation: trip.driver_affiliation, vehicle_plate: trip.vehicle_plate, vehicle_type: trip.vehicle_type,
    carrier_name: trip.carrier_name, tracking_no: trip.tracking_no, notes: trip.notes,
  } : {mode: "factory_delivery", trip_date: todayIso(), driver_affiliation: "external"});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fields = data.mode === "carrier" ? (["carrier_name", "tracking_no"] as const)
    : data.driver_id ? (["vehicle_plate"] as const) : (["driver_name", "driver_phone", "driver_id_no", "vehicle_plate"] as const);
  return <Dialog title={t(trip ? "edit" : shipmentId ? "createForNote" : "create")} busy={busy} onClose={onClose} onSubmit={event => {
    event.preventDefault(); setBusy(true); setError("");
    void onSave({...data, shipment_id: shipmentId}).catch(error => setError(shippingErrorMessage(error, errors))).finally(() => setBusy(false));
  }} footer={<DialogFooter submitLabel={t("save")} onCancel={onClose} busy={busy} />}>
    {error && <Notice tone="danger" role="alert">{error}</Notice>}
    <label className={s.field}>{t("date")}<input type="date" lang="en-GB" dir="ltr" required value={data.trip_date} onChange={event => setData(old => ({...old, trip_date: event.target.value}))}/></label>
    {<Combobox label={t("transport")} value={data.mode}
      options={(["factory_delivery", "carrier", "customer_pickup"] as const).map(id => ({id, name: shipping(`methods.${id}`)}))}
      onChange={id => { if (id) setData({mode: id as TripMode, trip_date: data.trip_date, notes: data.notes, driver_affiliation: id === "carrier" ? undefined : "external"}); }} />}
    <TransportSelection value={{driver_id: data.driver_id, vehicle_id: data.vehicle_id, carrier_id: data.carrier_id, driver_affiliation: data.driver_affiliation}} carrier={data.mode === "carrier"} externalOnly={data.mode === "customer_pickup"} onChange={value => setData(old => ({...old, ...value}))}
      driverSnapshot={trip?.driver_id ? {id: trip.driver_id, name: trip.driver_name ?? "", phone: trip.driver_phone, identity_no: trip.driver_id_no, affiliation: trip.driver_affiliation ?? undefined} : undefined}
      onRecord={(kind, row) => setData(old => ({...old, ...(kind === "driver" ? {driver_name: row?.name, driver_phone: row?.phone, driver_id_no: row?.identity_no}
        : kind === "vehicle" ? {vehicle_plate: row?.plate, vehicle_type: row?.vehicle_type} : {carrier_name: row?.name})}))} />
    <p className={s.muted}>{data.driver_id || data.vehicle_id || data.carrier_id
      ? directory("transportSavedHint") : directory("transportHint")}</p>
    {fields.map(field => <label key={field} className={s.field}>{shipping(`fields.${field}`)}<input value={data[field] ?? ""}
      readOnly={(field === "vehicle_plate" && Boolean(data.vehicle_id)) || (field === "carrier_name" && Boolean(data.carrier_id))}
      onChange={event => {
        const value = event.target.value;
        setData(old => ({...old, [field]: value, ...(field === "driver_name" && value.trim() && !old.driver_affiliation
          ? {driver_affiliation: "external"} : {})}));
      }}/></label>)}
    {data.mode !== "carrier" && <label className={s.field}>{shipping("fields.vehicle_type")}
      {data.vehicle_id
        ? <input readOnly value={data.vehicle_type ? vehicleTypeName(data.vehicle_type) : ""}/>
        : <ListSelect list="vehicle_type" ariaLabel={shipping("fields.vehicle_type")} value={data.vehicle_type ?? ""}
          onChange={vehicle_type => setData(old => ({...old, vehicle_type}))}/>}
    </label>}
    <label className={s.field}>{t("remarks")}<textarea value={data.notes ?? ""} onChange={event => setData(old => ({...old, notes: event.target.value}))}/></label>
  </Dialog>;
}

