"use client";
import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { apiClient } from "@/lib/api-client";
import { ListSelect } from "@/features/masterdata";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
import { OptionalDateInput } from "@/components/forms/OptionalDateInput";
import { Detail, Details, Notice, buttonClass } from "@/components/ui/RecordLayout";
import { usePermission } from "@/features/auth/permission-hooks";
import { FormBox } from "@/features/shipments/components/FormBox";
import { todayIso } from "@/features/shipments/shipping-errors";
import { DirectorySelect, type Option } from "./RecordSelect";
import s from "@/features/production-demands/demands.module.css";
import css from "./driver-form.module.css";

export type DriverDraft = {
  affiliation?: string | null; workforce_member_id?: string | null;
  name?: string | null; phone?: string | null; email?: string | null; identity_no?: string | null;
  license_no?: string | null; license_expiry?: string | null; vehicle_type?: string | null;
  default_vehicle_id?: string | null; carrier_id?: string | null; notes?: string | null;
  /** The vehicles the driver drives (the default one among them), plus an optional new plate added and linked on save. */
  vehicle_ids?: string[] | null; vehicle_plate?: string | null;
};
export type DriverPatch = Partial<DriverDraft>;

/** The one driver form of the system: the transport directory (add/edit) and "New driver" from a trip or a receipt show the
 *  same boxes in the same order. `quick` = opened from a trip: the driver is external (internal drivers come from the
 *  directory by choosing an employee) and there is no active/inactive switch. Boxes stack in one column; the fields inside a
 *  box sit two per row on a wide screen, so the dialog has no empty gaps. */
export function DriverFields({ value, onChange, requireIdentity = true, quick = false, active }: {
  value: DriverDraft; onChange: (patch: DriverPatch) => void;
  requireIdentity?: boolean; quick?: boolean; active?: ReactNode;
}) {
  const t = useTranslations("directory");
  const canReadEmployee = usePermission("workforce:members:read");
  const canUpdateEmployee = usePermission("workforce:members:update");
  const internal = !quick && value.affiliation === "internal";
  const personal = [
    ["name", t("fields.name"), "text", 200],
    ["phone", t("fields.phone"), "tel", 30],
    ["identity_no", t("fields.identity_no"), "text", 40],
    ["email", t("fields.email"), "email", 255],
  ] as const;
  const missing = internal && value.workforce_member_id && (!value.phone?.trim() || !value.identity_no?.trim())
    ? (!value.phone?.trim() && !value.identity_no?.trim() ? t("driver.missingPhoneAndId") : !value.phone?.trim() ? t("driver.missingPhone") : t("driver.missingId"))
    : null;
  return <div className={css.form}>
    <FormBox number={1} title={t("driverAffiliation")}>
      <div className={css.row}>
        <label className={s.field}>{t("driverAffiliation")}
          {quick ? <input readOnly value={t("external")} aria-label={t("driverAffiliation")} />
            : <RecordCombobox aria-label={t("driverAffiliation")} value={value.affiliation === "internal" ? "internal" : "external"}
              onChange={next => onChange({ affiliation: next, workforce_member_id: null, name: "", phone: "", email: "", identity_no: "" })}>
              <option value="internal">{t("internal")}</option><option value="external">{t("external")}</option>
            </RecordCombobox>}
        </label>
        {internal && <DirectorySelect path="/shipping/directory/workers" value={value.workforce_member_id} label={t("employee")}
          onChange={(id, row) => onChange({ workforce_member_id: id || null, name: row?.name ?? "", phone: row?.phone ?? "",
            email: row?.email ?? "", identity_no: row?.identity_no ?? "" })} />}
      </div>
      {quick && <p className={s.muted}>{t("driver.internalDirectoryHint")}</p>}
    </FormBox>

    <FormBox number={2} title={t("driver.personal")}>
      {internal ? <>
        {value.workforce_member_id
          ? <Details>{personal.map(([key, label]) => <Detail key={key} label={label}><bdi>{value[key] || "—"}</bdi></Detail>)}</Details>
          : <p className={s.muted}>{t("driver.chooseEmployee")}</p>}
        {missing && <Notice tone="warning">{missing}</Notice>}
        <div className={css.footer}>
          <span className={s.muted}>{t("driver.employeeSourceHint")}</span>
          {value.workforce_member_id && (canReadEmployee || canUpdateEmployee) && <Link className={buttonClass()}
            href={`/workforce/${value.workforce_member_id}`} target="_blank" rel="noopener noreferrer">{t("driver.openEmployee")}</Link>}
        </div>
      </> : <div className={css.row}>{personal.map(([key, label, type, maxLength]) => <label key={key} className={s.field}>{label}
        <input type={type} value={value[key] ?? ""} maxLength={maxLength} dir={key === "name" ? undefined : "ltr"}
          required={key === "name" || (key === "identity_no" && requireIdentity)}
          onChange={event => onChange({ [key]: event.target.value || null })} />
      </label>)}</div>}
    </FormBox>

    <FormBox number={3} title={t("driver.license")}>
      <div className={css.row}>
        <label className={s.field}>{t("fields.license_no")}
          <input maxLength={40} dir="ltr" value={value.license_no ?? ""} onChange={event => onChange({ license_no: event.target.value || null })} />
        </label>
        <div className={s.field}><span>{t("fields.license_expiry")}</span>
          <OptionalDateInput label={t("fields.license_expiry")} value={value.license_expiry ?? ""}
            onChange={next => onChange({ license_expiry: next || null })} />
        </div>
      </div>
      {value.license_expiry && value.license_expiry < todayIso() && <Notice tone="warning">{t("licenseExpired")}</Notice>}
    </FormBox>

    <FormBox number={4} title={t("driver.vehiclesCarrier")}>
      <div className={css.row}>
        <label className={s.field}>{t("fields.vehicle_type")}
          <ListSelect list="vehicle_type" value={value.vehicle_type ?? ""} onChange={v => onChange({ vehicle_type: v || null })}
            ariaLabel={t("fields.vehicle_type")} />
        </label>
        <DirectorySelect path="/shipping/directory/carriers/options" label={t("fields.carrier_id")}
          value={value.carrier_id} onChange={id => onChange({ carrier_id: id || null })} />
      </div>
      <DriverVehicles value={value} onChange={onChange} />
    </FormBox>

    <FormBox number={5} title={t(active ? "driver.notesStatus" : "fields.notes")}>
      <label className={s.field}>{t("fields.notes")}
        <textarea rows={2} value={value.notes ?? ""} onChange={event => onChange({ notes: event.target.value || null })} />
      </label>
      {active}
    </FormBox>
  </div>;
}

/** The driver's vehicles: pick saved ones (one is the default), remove one, or type a new plate that is added and linked on save. */
function DriverVehicles({ value, onChange }: { value: DriverDraft; onChange: (patch: DriverPatch) => void }) {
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
  function set(next: string[]) {
    const current = value.default_vehicle_id ?? null;
    onChange({ vehicle_ids: next, default_vehicle_id: current && next.includes(current) ? current : next[0] ?? null });
  }
  return <div className={css.vehicles}>
    <span className={css.label}>{t("driverVehicles")}</span>
    {ids.length === 0 ? <p className={s.muted}>{t("noDriverVehicles")}</p>
      : <ul className={css.list}>{ids.map(id => <li key={id}>
        <label><input type="radio" name="default-vehicle" checked={value.default_vehicle_id === id}
          onChange={() => onChange({ default_vehicle_id: id })} /> <bdi>{labels[id] ?? "…"}</bdi>
          {value.default_vehicle_id === id && <span className={s.muted}> — {t("defaultVehicle")}</span>}</label>
        <button type="button" className={s.button} aria-label={`${t("removeVehicle")} — ${labels[id] ?? ""}`}
          onClick={() => set(ids.filter(item => item !== id))}>{t("removeVehicle")}</button>
      </li>)}</ul>}
    <div className={css.row}>
      <DirectorySelect path="/shipping/directory/vehicles/options" label={t("addDriverVehicle")} value={null}
        onChange={(id, row) => { if (!id || ids.includes(id)) return; if (row) setLabels(old => ({ ...old, [id]: row.plate ?? row.name })); set([...ids, id]); }} />
      <label className={s.field}>{t("driver.newPlate")}
        <input value={value.vehicle_plate ?? ""} maxLength={40} dir="ltr" placeholder={t("quickPlateHint")}
          onChange={event => onChange({ vehicle_plate: event.target.value || null })} />
      </label>
    </div>
  </div>;
}
