"use client";
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { apiClient } from "@/lib/api-client";
import { ListSelect } from "@/features/masterdata";
import { DirectorySelect, type Option } from "./RecordSelect";
import s from "@/features/production-demands/demands.module.css";

export type DriverDraft = {
  name?: string | null; phone?: string | null; email?: string | null; identity_no?: string | null;
  license_no?: string | null; license_expiry?: string | null; vehicle_type?: string | null;
  default_vehicle_id?: string | null; carrier_id?: string | null; notes?: string | null;
  /** SHIP-PR1b: the vehicles the driver drives (the default one among them); the quick dialog types one plate instead. */
  vehicle_ids?: string[] | null; vehicle_plate?: string | null;
};
type Value = string | string[] | null;

export function DriverFields({ value, onChange, internal = false, requireIdentity = true, quick = false }: {
  value: DriverDraft; onChange: (key: keyof DriverDraft, value: Value) => void;
  internal?: boolean; requireIdentity?: boolean; quick?: boolean;
}) {
  const t=useTranslations("directory");
  const fields = [
    ["name", t("fields.name"), "text", 200],
    ["phone", t("fields.phone"), "tel", 30],
    ["email", t("fields.email"), "email", 255],
    ["identity_no", t("fields.identity_no"), "text", 40],
    ["license_no", t("fields.license_no"), "text", 40],
    ["license_expiry", t("fields.license_expiry"), "date", undefined],
  ] as const;
  return <>
    {internal && <p className={s.muted} style={{ gridColumn: "1 / -1" }}>{t("driver.employeeSourceHint")}</p>}
    {fields.map(([key, label, type, maxLength]) => <label key={key} className={s.field}>{label}
      <input type={type} value={value[key] ?? ""} maxLength={maxLength}
        readOnly={internal && ["name", "phone", "email", "identity_no"].includes(key)}
        required={!internal && (key === "name" || (key === "identity_no" && requireIdentity))}
        onChange={event => onChange(key, event.target.value || null)} />
    </label>)}
    {quick && <label className={s.field}>{t("fields.plate")}
      <input value={value.vehicle_plate ?? ""} maxLength={40} dir="auto" placeholder={t("quickPlateHint")}
        onChange={event => onChange("vehicle_plate", event.target.value || null)} /></label>}
    <label className={s.field}>{t("fields.vehicle_type")}
      <ListSelect list="vehicle_type" value={value.vehicle_type ?? ""} onChange={v => onChange("vehicle_type", v || null)}
        ariaLabel={t("fields.vehicle_type")} />
    </label>
    {!quick && <DriverVehicles value={value} onChange={onChange} />}
    <DirectorySelect path="/shipping/directory/carriers/options" label={t("fields.carrier_id")}
      value={value.carrier_id} onChange={id => onChange("carrier_id", id || null)} />
    <label className={s.field}>{t("fields.notes")}
      <textarea value={value.notes ?? ""} onChange={event => onChange("notes", event.target.value || null)} />
    </label>
  </>;
}

/** The driver's vehicles: add one from the directory, mark the default, remove one. */
function DriverVehicles({ value, onChange }: { value: DriverDraft; onChange: (key: keyof DriverDraft, value: Value) => void }) {
  const t = useTranslations("directory");
  const ids = [...new Set([...(value.vehicle_ids ?? []), ...(value.default_vehicle_id ? [value.default_vehicle_id] : [])])];
  const [labels, setLabels] = useState<Record<string, string>>({});
  const missing = ids.filter(id => !labels[id]).join(",");
  useEffect(() => {
    if (!missing) return;
    let live = true;
    Promise.all(missing.split(",").map(id => apiClient<Option[]>(`/shipping/directory/vehicles/options?selected_id=${encodeURIComponent(id)}`)
      .then(rows => rows.find(row => row.id === id)).catch(() => undefined)))
      .then(rows => { if (live) setLabels(old => ({ ...old, ...Object.fromEntries(rows.filter(Boolean).map(row => [row!.id, row!.plate ?? row!.name])) })); });
    return () => { live = false; };
  }, [missing]);
  function set(next: string[], fallbackDefault = value.default_vehicle_id ?? null) {
    onChange("vehicle_ids", next);
    onChange("default_vehicle_id", fallbackDefault && next.includes(fallbackDefault) ? fallbackDefault : next[0] ?? null);
  }
  return <fieldset style={{ gridColumn: "1 / -1", border: "1px solid var(--border)", borderRadius: 8, padding: 12, display: "grid", gap: 8 }}>
    <legend style={{ padding: "0 6px", fontWeight: 600 }}>{t("driverVehicles")}</legend>
    {ids.length === 0 && <p className={s.muted} style={{ margin: 0 }}>{t("noDriverVehicles")}</p>}
    {ids.map(id => <div key={id} className={s.actions} style={{ alignItems: "center" }}>
      <label style={{ flex: "1 1 200px" }}><input type="radio" name="default-vehicle" checked={value.default_vehicle_id === id}
        onChange={() => onChange("default_vehicle_id", id)} /> <bdi>{labels[id] ?? "…"}</bdi>
        {value.default_vehicle_id === id && <span className={s.muted}> — {t("defaultVehicle")}</span>}</label>
      <button type="button" className={s.button} aria-label={`${t("removeVehicle")} — ${labels[id] ?? ""}`}
        onClick={() => set(ids.filter(item => item !== id))}>{t("removeVehicle")}</button>
    </div>)}
    <DirectorySelect path="/shipping/directory/vehicles/options" label={t("addDriverVehicle")} value={null}
      onChange={(id, row) => { if (!id || ids.includes(id)) return; if (row) setLabels(old => ({ ...old, [id]: row.plate ?? row.name })); set([...ids, id]); }} />
  </fieldset>;
}
