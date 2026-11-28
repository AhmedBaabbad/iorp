"use client";
import {RecordCombobox} from "@/components/ui/RecordCombobox";

import {EditorSurface} from "@/components/forms/EditorSurface";
import { useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";


import s from "@/features/production-demands/demands.module.css";
import { getInspectableOrders, getQualityCheckById } from "@/features/quality-checks/api/quality-checks-api";
import { QUANTITY, qualityErrorMessage, todayIso } from "@/features/quality-checks/components/quality-errors";
import type { InspectableOrder, QualityCheckData } from "@/features/quality-checks/types";
import { useFormatter } from "@/hooks/useFormatter";
import { createQualityRejection, getQualityRejectionById, updateQualityRejection } from "../api/quality-rejections-api";
import { REJECTION_REASONS, type QualityRejectionData, type RejectionReason } from "../types";
import { RejectionDefectsPicker, type PickedDefect } from "./RejectionDefectsPicker";
import { useClassificationChoices, useProductName } from "@/features/masterdata";

type Values = { order: string; item: string; date: string; reason: RejectionReason; quantity: string; notes: string };

// A rejection not opened by closing a check: more of a closed check's rejected lot (?check=) or a running order's;
// or edits one still awaiting its decision (rejectionId).
function useQualityRejectionEditor({rejectionId,initialCheckId}:{rejectionId?:string;initialCheckId?:string}){
  const t = useTranslations("quality.qualityRejections");
  const errors = useTranslations("quality.errors");

  const orderStatus = useTranslations("enums.productionOrder.status");
  const fmt = useFormatter();
  const params = useSearchParams();
  const checkId = initialCheckId ?? params.get("check") ?? "";
  const editing = Boolean(rejectionId);
  const [values, setValues] = useState<Values>({ order: params.get("order") ?? "", item: "", date: todayIso(), reason: "failed_quality_check", quantity: "", notes: "" });
  const reasonChoices = useClassificationChoices("rejection_reason", REJECTION_REASONS, "qualityRejection", "rejectionReason", values.reason);
  const [existing, setExisting] = useState<QualityRejectionData | null>(null);
  const [check, setCheck] = useState<QualityCheckData | null>(null);
  const [orders, setOrders] = useState<InspectableOrder[]>([]);
  const [loading, setLoading] = useState(editing || Boolean(checkId));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<PickedDefect[]>([]);

  useEffect(() => {
    if (!editing && !checkId) getInspectableOrders().then(setOrders).catch(() => setOrders([]));
  }, [editing, checkId]);
  useEffect(() => {
    if (!rejectionId && !checkId) return;
    let active = true;
    const request = rejectionId
      ? getQualityRejectionById(rejectionId).then(r => {
        if (!active) return;
        setExisting(r);
        setValues({ order: r.production_order_id ?? "", item: r.production_order_item_id ?? "", date: r.rejection_date, reason: r.rejection_reason,
          quantity: r.quantity_rejected, notes: r.rejection_notes });
        setPicked((r.defects ?? []).map(d => ({ quality_defect_id: d.quality_defect_id, affected_quantity: d.affected_quantity ?? "" })));
      })
      : getQualityCheckById(checkId).then(c => { if (active) { setCheck(c); setValues(old => ({ ...old, notes: c.notes ?? "" })); } });
    request.catch(e => { if (active) setError(qualityErrorMessage(e, errors)); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [rejectionId, checkId, errors]);

  const order = useMemo(() => orders.find(o => o.id === values.order) ?? null, [orders, values.order]);
  const unit = existing?.unit ?? check?.unit ?? order?.items.find(i => i.id === values.item)?.unit ?? order?.unit ?? "";
  const locked = Boolean(existing && !existing.actions.includes("edit"));
  // The defects come from the rejection's inspection; a manual rejection on an order has none to name.
  const inspection = existing?.quality_check_id ?? (checkId || null);
  const affectedOk = picked.every(p => !p.affected_quantity || (QUANTITY.test(p.affected_quantity) && Number(p.affected_quantity) > 0
    && Number(p.affected_quantity) <= Number(values.quantity || 0)));
  const valid = Boolean((editing || checkId || values.order) && values.date && values.notes.trim() && QUANTITY.test(values.quantity) && Number(values.quantity) > 0
    && affectedOk);
  const set = <K extends keyof Values>(field: K, value: Values[K]) => setValues(old => ({ ...old, [field]: value, ...(field === "order" ? { item: "" } : {}) }));

  async function save() {
    if (!valid || busy || locked) return null;
    setBusy(true); setError("");
    const defects = inspection ? { defects: picked.map(p => ({ quality_defect_id: p.quality_defect_id, affected_quantity: p.affected_quantity || null })) } : {};
    const body = { rejection_date: values.date, rejection_reason: values.reason, quantity_rejected: values.quantity, rejection_notes: values.notes.trim(), ...defects };
    try {
      const saved = rejectionId ? await updateQualityRejection(rejectionId, body)
        : await createQualityRejection({ ...body, ...(checkId ? { quality_check_id: checkId }
          : { production_order_id: values.order, production_order_item_id: values.item || null }) });
      setBusy(false);return saved;
    } catch (e) { setError(qualityErrorMessage(e, errors)); setBusy(false); return null; }
  }

  const back = rejectionId ? `/quality-rejections/${rejectionId}` : checkId ? `/quality-checks/${checkId}` : "/quality-rejections";
  const source = existing ? (existing.inspection_code ?? existing.order_number ?? "—") : check?.inspection_code;
  return {t,orderStatus,busy,locked,values,set,source,orders,order,fmt,unit,check,inspection,picked,setPicked,affectedOk,editing,reasonChoices,rejectionId,initialCheckId,existing,loading,error,valid,save,back};
}
export function QualityRejectionForm({rejectionId,initialCheckId,onSaved,onClose}:{rejectionId?:string;initialCheckId?:string;onSaved?:(record:QualityRejectionData)=>void;onClose?:()=>void}){
  const editor=useQualityRejectionEditor({rejectionId,initialCheckId}),router=useRouter();
  const {t,editing,existing,back,loading,busy,locked,valid,error}=editor;
  return <EditorSurface title={editing?t("editTitle"):t("createTitle")} subtitle={editing?existing?.rejection_code:t("createSubtitle")}
    back={back} backLabel={t("actions.back")} cancelLabel={t("actions.cancel")} saveLabel={editing?t("actions.save"):t("createButton")}
    loading={loading} busy={busy} disabled={!valid||locked} error={error} onClose={onClose}
    onSave={async()=>{const saved=await editor.save();if(!saved)return false;if(onSaved)onSaved(saved);else router.push(`/quality-rejections/${saved.id}`);return true;}}>
    <QualityRejectionFields editor={editor}/>
  </EditorSurface>;
}
export function QualityRejectionFields({editor}:{editor:ReturnType<typeof useQualityRejectionEditor>}){
  const {t,orderStatus,busy,locked,values,set,source,orders,order,fmt,unit,check,inspection,picked,setPicked,affectedOk,editing,reasonChoices}=editor;
  const productName = useProductName();
  return <>      {locked && <p role="status" className={s.error}>{t("hints.locked")}</p>}
      <div className={s.grid}>
        {source ? <label className={s.field}>{t("fields.source")}<input readOnly value={source} /></label> : <>
          <label className={s.field}>{t("fields.productionOrder")}
            <RecordCombobox aria-label={t("fields.productionOrder")} required value={values.order} disabled={busy} onChange={e => set("order", e)}>
              <option value="">{orders.length ? t("placeholders.selectOrder") : t("placeholders.noOrders")}</option>
              {orders.map(o => <option key={o.id} value={o.id}>{o.number} — {productName(o.product_type)} ({orderStatus(o.status)})</option>)}
            </RecordCombobox>
          </label>
          {(order?.items.length ?? 0) > 0 && <label className={s.field}>{t("fields.lineOptional")}
            <RecordCombobox aria-label={t("fields.lineOptional")} value={values.item} disabled={busy} onChange={e => set("item", e)}>
              <option value="">{t("placeholders.wholeOrder")}</option>
              {order!.items.map(l => <option key={l.id} value={l.id}>{t("lineOption", { no: String(l.line_no), quantity: fmt.quantity(l.planned_quantity, l.unit) })}</option>)}
            </RecordCombobox>
          </label>}
        </>}
        <label className={s.field}>{t("fields.rejectionDate")}<input type="date" required value={values.date} disabled={busy || locked} onChange={e => set("date", e.target.value)} /></label>
        <label className={s.field}>{t("fields.rejectionReason")}
          <RecordCombobox aria-label={t("fields.rejectionReason")} required value={values.reason} disabled={busy || locked} onChange={e => set("reason", e)}>
            {reasonChoices.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
          </RecordCombobox>
        </label>
        <label className={s.field}>{unit ? t("fields.quantityRejectedUnit", { unit }) : t("fields.quantityRejected")}
          <input type="number" required min="0.001" step="0.001" inputMode="decimal" value={values.quantity} disabled={busy || locked} onChange={e => set("quantity", e.target.value)} />
        </label>
      </div>
      {check && <p className={s.muted}>{t("hints.fromCheck", { quantity: fmt.quantity(check.qty_rejected, check.unit ?? "") })}</p>}
      {inspection && <RejectionDefectsPicker checkId={inspection} value={picked} onChange={setPicked} unit={unit} disabled={busy || locked} />}
      {!affectedOk && <p role="alert" className={s.error}>{t("defects.affectedTooHigh")}</p>}
      {!check && !editing && <p className={s.muted}>{t("hints.manual")}</p>}
      <label className={s.field}>{t("fields.rejectionNotes")}
        <textarea required maxLength={2000} value={values.notes} placeholder={t("placeholders.rejectionNotes")} disabled={busy || locked} onChange={e => set("notes", e.target.value)} />
      </label>
</>;
}
