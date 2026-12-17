"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { Dialog } from "@/components/ui/Dialog";
import { DialogFooter, Notice, buttonClass } from "@/components/ui/RecordLayout";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
import { useUnitLabel } from "@/components/UnitLabel";
import { coreWeightInKg, type CoreWeightUnit } from "@/lib/core-weight";
import { updateCoreWeights } from "../api";
import type { OrderResult, WeightLoss } from "../types";
import css from "./weight-loss.module.css";

type Draft = { value: string; unit: CoreWeightUnit };
const blank: Draft = { value: "", unit: "kg" };

export function CoreWeightDialog({ items, orderId, defaultCore, onClose, onSaved }: {
  items: WeightLoss["items"]; orderId: string; defaultCore?: string | null;
  onClose: () => void; onSaved: (result: OrderResult) => void;
}) {
  const t = useTranslations("production.results.weightLoss");
  const common = useTranslations("common.actions");
  const unitLabel = useUnitLabel();
  const [drafts, setDrafts] = useState<Draft[]>(() => items.map(item => ({
    unit: "kg", value: item.core_source === "item" ? item.core_weight_kg ?? "" : "",
  })));
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const values = drafts.map(draft => coreWeightInKg(draft.value, draft.unit));
  const invalid = values.some((value, index) => {
    if (value === undefined) return true;
    const core = value ?? defaultCore;
    const gross = items[index].gross_unit_weight_kg;
    return core != null && (gross == null || Number(core) >= Number(gross));
  });

  return <Dialog title={t("editCore")} size="md" busy={busy} onClose={onClose}
    footer={<DialogFooter submitLabel={common("save")} onCancel={onClose} busy={busy} disabled={invalid} />}
    onSubmit={async event => {
      event.preventDefault();
      if (invalid || busy) return;
      setBusy(true);
      setError(false);
      try {
        const result = await updateCoreWeights(orderId, items.map((item, index) => ({
          item_id: item.id, core_weight_kg: values[index] ?? null,
        })));
        onSaved(result);
        onClose();
      } catch {
        setError(true);
      } finally {
        setBusy(false);
      }
    }}>
    <label><input type="checkbox" checked={all} disabled={busy} onChange={event => {
      setAll(event.target.checked);
      if (event.target.checked) setDrafts(drafts.map(() => drafts[0] ?? blank));
    }} /> {t("applyAll")}</label>
    {items.map((item, index) => {
      const label = t("itemNumber", { line: item.line_no });
      const draft = drafts[index];
      const change = (next: Draft) => setDrafts(drafts.map((previous, position) => all || position === index ? next : previous));
      return <div key={item.id} className={css.coreRow}>
        <label>{label}<input dir="ltr" inputMode="decimal" value={draft.value} disabled={busy}
          placeholder={defaultCore == null ? undefined : `${defaultCore} ${unitLabel("kg")}`}
          onChange={event => change({ ...draft, value: event.target.value })} /></label>
        <RecordCombobox aria-label={t("coreUnit", { item: label })} value={draft.unit} disabled={busy}
          onChange={unit => change({ ...draft, unit: unit as CoreWeightUnit })}>
          <option value="g">{unitLabel("g")}</option><option value="kg">{unitLabel("kg")}</option>
        </RecordCombobox>
      </div>;
    })}
    <button type="button" className={buttonClass()} disabled={busy} onClick={() => setDrafts(drafts.map(() => blank))}>{t("resetCore")}</button>
    {invalid && <Notice tone="warning">{t("invalidCore")}</Notice>}
    {error && <Notice tone="danger" role="alert">{t("saveCoreError")}</Notice>}
  </Dialog>;
}
