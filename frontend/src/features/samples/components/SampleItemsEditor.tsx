"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
/** SAMPLES-002: the items of a sample (5 mm, 12 mm…), each with its product, specification and quantity. */
import { normalizeSpecDraft, type SpecTemplateProperty } from "@/lib/spec-rows";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { UnitSelect } from "@/components/forms/UnitSelect";
import { sharedStyles } from "@/styles/shared-styles";
import type { RequestedSpec, SampleItem, SampleItemInput } from "../types";
import { SampleProductFields } from "./SampleProperties";
import { ItemOutcomeBadge, useItemLabels } from "./SampleOutcome";

export type SampleItemDraft = {
  key: string;
  saved?: SampleItem;
  product_type: string;
  property_values: RequestedSpec;
  quantity: string;
  unit: string;
  revises_item_id: string | null;
  cancelled: boolean;
  specChanged: boolean;
  template: SpecTemplateProperty[];
};

let counter = 0;
export function newItemDraft(previous?: SampleItemDraft): SampleItemDraft {
  counter += 1;
  return { key: `new-${counter}`, product_type: previous?.product_type ?? "", property_values: {}, quantity: "",
    unit: previous?.unit ?? "", revises_item_id: null, cancelled: false, specChanged: true, template: [] };
}

export function savedItemDraft(item: SampleItem): SampleItemDraft {
  return { key: item.id, saved: item, product_type: item.product_type, property_values: item.property_values ?? item.requested_spec_json ?? {},
    quantity: item.quantity ?? "", unit: item.unit ?? "", revises_item_id: item.revises_item_id,
    cancelled: item.cancelled_at !== null, specChanged: false, template: [] };
}

/** The items as the API takes them; an unchanged specification is sent back exactly as it was saved. */
export function itemInputs(drafts: SampleItemDraft[], requested: boolean): SampleItemInput[] {
  return drafts.map(draft => ({
    ...(draft.saved ? { id: draft.saved.id } : {}),
    product_type: draft.product_type,
    property_values: draft.specChanged ? normalizeSpecDraft(draft.property_values, draft.template)
      : (draft.saved?.property_values ?? draft.saved?.requested_spec_json ?? null),
    quantity: requested && draft.quantity !== "" ? Number(draft.quantity) : null,
    unit: requested ? (draft.unit || null) : null,
    revises_item_id: draft.revises_item_id,
    cancelled: draft.cancelled,
  }));
}

type EditorProps = {
  drafts: SampleItemDraft[];
  onChange: (update: (drafts: SampleItemDraft[]) => SampleItemDraft[]) => void;
  onReady: (ready: boolean) => void;
  requested: boolean;
  disabled: boolean;
  /** Cancelling an item, or bringing it back, needs the sample cancellation permission. */
  canCancel: boolean;
};

export function SampleItemsEditor({ drafts, onChange, onReady, requested, disabled, canCancel }: EditorProps) {
  const t = useTranslations("commercial.samples.items");
  const [ready, setReady] = useState<Record<string, boolean>>({});
  const update = useCallback((key: string, patch: Partial<SampleItemDraft>) =>
    onChange(list => list.map(draft => draft.key === key ? { ...draft, ...patch } : draft)), [onChange]);
  const report = useCallback((key: string, value: boolean) =>
    setReady(current => current[key] === value ? current : { ...current, [key]: value }), []);
  const allReady = drafts.length > 0 && drafts.every(draft => draft.cancelled || ready[draft.key]);
  useEffect(() => { onReady(allReady); }, [allReady, onReady]);
  const saved = drafts.flatMap(draft => draft.saved ? [draft.saved] : []);
  const labels = useItemLabels()(saved);
  // Only an earlier item still in play can be modified by a new one.
  const revisable = saved.filter(item => item.outcome !== "cancelled" && item.outcome !== "revised");

  return <section style={{ display: "grid", gap: 16 }} aria-label={t("title")}>
    <h2 style={{ fontSize: 18, margin: 0 }}>{t("title")}</h2>
    {drafts.map((draft, index) => <ItemCard key={draft.key} draft={draft} position={index + 1} requested={requested}
      disabled={disabled} canCancel={canCancel} onlyItem={drafts.length === 1} update={update} report={report}
      revisable={revisable} labels={labels}
      onRemove={() => onChange(list => list.filter(item => item.key !== draft.key))} />)}
    <button type="button" style={{ ...sharedStyles.secondaryButton, width: "fit-content" }} disabled={disabled}
      onClick={() => onChange(list => [...list, newItemDraft(list.at(-1))])}>+ {t("add")}</button>
  </section>;
}

function ItemCard({ draft, position, requested, disabled, canCancel, onlyItem, update, report, revisable, labels, onRemove }: {
  draft: SampleItemDraft; position: number; requested: boolean; disabled: boolean; canCancel: boolean; onlyItem: boolean;
  update: (key: string, patch: Partial<SampleItemDraft>) => void; report: (key: string, ready: boolean) => void;
  revisable: SampleItem[]; labels: Map<string, string>; onRemove: () => void;
}) {
  const t = useTranslations("commercial.samples.items");
  const fields = useTranslations("commercial.samples.fields");
  const { key, saved } = draft;
  // An evaluated item keeps its product and specification: a different one is a new item (or its modification).
  const locked = saved !== undefined && saved.evaluated_at !== null;
  const onReady = useCallback((value: boolean) => report(key, value), [report, key]);
  const onTemplate = useCallback((template: SpecTemplateProperty[]) => update(key, { template }), [update, key]);
  const line = saved?.line_no ?? position;
  return <fieldset style={{ border: "1px solid var(--border)", borderRadius: 8, padding: 16, display: "grid", gap: 12,
    opacity: draft.cancelled ? 0.6 : 1 }}>
    <legend style={{ display: "flex", gap: 8, alignItems: "center", padding: "0 6px" }}>
      <strong>{saved ? t("line", { line }) : t("newLine")}</strong>
      {saved ? <ItemOutcomeBadge outcome={draft.cancelled ? "cancelled" : saved.cancelled_at ? "pending" : saved.outcome} /> : null}
    </legend>
    {draft.cancelled ? <p style={sharedStyles.meta}>{t("cancelledNote")}</p> : null}
    {locked && !draft.cancelled ? <p style={sharedStyles.meta}>{t("evaluatedNote")}</p> : null}
    <SampleProductFields productKey={draft.product_type} values={draft.property_values} original={saved?.product_definition}
      unchanged={saved !== undefined && !draft.specChanged} disabled={disabled || locked || draft.cancelled}
      onReady={onReady} onTemplate={onTemplate}
      onChange={(product, values, unit) => update(key, { product_type: product, property_values: values, specChanged: true,
        ...(unit !== undefined && !draft.unit ? { unit: unit ?? "" } : {}) })} />
    {requested ? <div style={{ display: "grid", gap: 12, gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))" }}>
      <label style={sharedStyles.field}><span style={sharedStyles.label}>{fields("requestedSampleQuantity")} *</span>
        <input style={sharedStyles.input} type="number" step="0.01" min="0.01" required={!draft.cancelled} value={draft.quantity}
          disabled={disabled || draft.cancelled} aria-label={`${fields("requestedSampleQuantity")} ${line}`}
          onChange={event => update(key, { quantity: event.target.value })} /></label>
      <label style={sharedStyles.field}><span style={sharedStyles.label}>{fields("unit")} *</span>
        <UnitSelect value={draft.unit} onChange={unit => update(key, { unit })} disabled={disabled || draft.cancelled} ariaLabel={fields("unit")} /></label>
    </div> : null}
    {!saved && revisable.length > 0 ? <label style={sharedStyles.field}>
      <span style={sharedStyles.label}>{t("revises")}</span>
      <RecordCombobox aria-label={t("revises")} style={sharedStyles.input} value={draft.revises_item_id ?? ""} disabled={disabled}
        onChange={selectedValue => update(key, { revises_item_id: selectedValue || null })}>
        <option value="">{t("revisesNone")}</option>
        {revisable.map(item => <option key={item.id} value={item.id}>{t("lineWith", { line: item.line_no, label: labels.get(item.id) ?? "" })}</option>)}
      </RecordCombobox>
      <small style={sharedStyles.meta}>{t("revisesHint")}</small>
    </label> : null}
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
      {!saved && !onlyItem ? <button type="button" style={sharedStyles.secondaryButton} disabled={disabled} onClick={onRemove}>{t("remove")}</button> : null}
      {saved && !locked && !onlyItem ? <button type="button" style={sharedStyles.secondaryButton} disabled={disabled} onClick={onRemove}>{t("remove")}</button> : null}
      {saved && canCancel ? <button type="button" style={sharedStyles.secondaryButton} disabled={disabled}
        onClick={() => update(key, { cancelled: !draft.cancelled })}>{draft.cancelled ? t("restore") : t("cancel")}</button> : null}
    </div>
  </fieldset>;
}
