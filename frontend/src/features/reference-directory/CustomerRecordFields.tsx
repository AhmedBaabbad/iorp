"use client";
/** A customer's contact and delivery site fields: one layout for the customer page and the shipment's "+ new" (SHIP-PR1). */
import { useTranslations } from "next-intl";
import { CountryCityFields } from "@/components/forms/CountryCityFields";
import { DirectorySelect } from "./RecordSelect";
import s from "@/features/production-demands/demands.module.css";

export type RecordDraft = Record<string, string | number | boolean | null | undefined>;
type Props = { value: RecordDraft; onChange: (patch: RecordDraft) => void };

function Text({ field, value, onChange, required = false, type = "text", max = 200, ltr = false, placeholder }: Props & {
  field: string; required?: boolean; type?: string; max?: number; ltr?: boolean; placeholder?: string;
}) {
  const t = useTranslations("directory");
  return <label className={s.field}>{t(`fields.${field}`)}{required ? " *" : ""}
    <input type={type} value={String(value[field] ?? "")} required={required} maxLength={max} dir={ltr ? "ltr" : undefined}
      inputMode={type === "tel" ? "tel" : undefined} placeholder={placeholder} onChange={event => onChange({ [field]: event.target.value })} /></label>;
}

function Notes({ value, onChange, hint }: Props & { hint: string }) {
  const t = useTranslations("directory");
  return <label className={s.field} style={{ gridColumn: "1 / -1" }}>{t("fields.notes")}
    <textarea value={String(value.notes ?? "")} maxLength={2000} placeholder={hint} onChange={event => onChange({ notes: event.target.value })} /></label>;
}

export function ContactFields({ value, onChange }: Props) {
  const t = useTranslations("directory");
  return <div className={s.grid}>
    <Text field="name" required value={value} onChange={onChange} />
    <Text field="role" max={120} value={value} onChange={onChange} />
    <Text field="phone" type="tel" max={30} ltr placeholder={t("phoneExample")} value={value} onChange={onChange} />
    <Text field="secondary_phone" type="tel" max={30} ltr placeholder={t("phoneExample")} value={value} onChange={onChange} />
    <Text field="email" type="email" max={255} ltr value={value} onChange={onChange} />
    <Notes hint={t("contactNotesHint")} value={value} onChange={onChange} />
  </div>;
}

/** Country, city, address, map link, the site's contact (when the list is given) and access notes. */
export function SiteFields({ value, onChange, contactPath }: Props & { contactPath?: string }) {
  const t = useTranslations("directory");
  return <div className={s.grid}>
    <Text field="name" required value={value} onChange={onChange} />
    <div style={{ gridColumn: "1 / -1" }}><CountryCityFields value={{ country: String(value.country ?? ""), city: String(value.city ?? ""),
      city_other: String(value.city_other ?? "") }} onChange={patch => onChange(patch)} /></div>
    <Text field="address" required max={1000} value={value} onChange={onChange} />
    <Text field="location_url" type="url" max={500} ltr placeholder={t("mapExample")} value={value} onChange={onChange} />
    {contactPath && <DirectorySelect path={contactPath} value={value.contact_id as string | null} label={t("fields.contact_id")}
      onChange={id => onChange({ contact_id: id || null })} />}
    <Notes hint={t("siteNotesHint")} value={value} onChange={onChange} />
  </div>;
}
