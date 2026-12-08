"use client";
/** "إعدادات الشحن": the fulfilment policy (sales order link, tolerances, quick order) and the numbering, return window and
 *  weight tolerance, each in its own box and each saved on its own (UI-UNIFIED). */
import { useEffect, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";
import { PageFrame } from "@/components/layout/page-frame";
import { Combobox } from "@/components/ui/Combobox";
import { Notice, buttonClass, buttonStyles as layout } from "@/components/ui/RecordLayout";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { S } from "@/lib/shipping-permissions";
import { getShippingPolicy, getShippingSettings, updateShippingPolicy, updateShippingSettings } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import type { ShippingPolicy, ShippingSettings } from "../types";
import { FormBox, boxStyles as box } from "./FormBox";

export function ShippingPoliciesPage() {
  const t = useTranslations("shipping.fulfilment");
  const canPolicy = usePermission(S.POLICIES_MANAGE);
  const canNumbering = usePermission(S.SETTINGS_UPDATE);
  return <PageFrame section="Shipping" title={t("policies")} subtitle={t("policiesSubtitle")}>
    <div className={box.boxes}>
      {canPolicy && <PolicyBox />}
      {canNumbering && <NumberingBox />}
    </div>
  </PageFrame>;
}

function PolicyBox() {
  const t = useTranslations("shipping.fulfilment");
  const errors = useTranslations("shipping.errors");
  const [policy, setPolicy] = useState<ShippingPolicy>();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    getShippingPolicy().then(result => { if (active) setPolicy(result); })
      .catch(error => { if (active) setError(shippingErrorMessage(error, errors)); });
    return () => { active = false; };
  }, [errors]);
  function edit<K extends keyof ShippingPolicy>(key: K, value: ShippingPolicy[K]) {
    setPolicy(old => old && {...old, [key]: value});
    setSaved(false);
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!policy) return;
    setBusy(true); setError("");
    const {require_sales_order, over_tolerance_pct, under_tolerance_pct, over_action, allow_quick_order} = policy;
    try {
      setPolicy(await updateShippingPolicy({require_sales_order, over_tolerance_pct, under_tolerance_pct, over_action, allow_quick_order}));
      setSaved(true);
    } catch (error) { setError(shippingErrorMessage(error, errors)); }
    finally { setBusy(false); }
  }
  return <FormBox number={1} title={t("policyBox")}>
    {error && <Notice tone="danger" role="alert">{error}</Notice>}
    {policy && <form onSubmit={save} aria-label={t("policyBox")}>
      <fieldset disabled={busy} className={`${s.grid} ${layout.fieldset}`}>
        <label><input type="checkbox" checked={policy.require_sales_order}
          onChange={event => edit("require_sales_order", event.target.checked)} /> {t("requireOrder")}</label>
        <label><input type="checkbox" checked={policy.allow_quick_order}
          onChange={event => edit("allow_quick_order", event.target.checked)} /> {t("allowQuick")}</label>
        <label className={s.field}>{t("overPct")}<input type="number" required min="0" max="50" step="0.01" dir="ltr"
          value={policy.over_tolerance_pct} onChange={event => edit("over_tolerance_pct", event.target.value)} /></label>
        <label className={s.field}>{t("underPct")}<input type="number" required min="0" max="50" step="0.01" dir="ltr"
          value={policy.under_tolerance_pct} onChange={event => edit("under_tolerance_pct", event.target.value)} /></label>
        <Combobox label={t("overAction")} value={policy.over_action} required
          options={[{id: "warn", name: t("warn")}, {id: "block", name: t("block")}]}
          onChange={id => { if (id) edit("over_action", id as ShippingPolicy["over_action"]); }} />
      </fieldset>
      <div className={layout.formActions}>
        <button type="submit" className={buttonClass("primary")} disabled={busy}>{t("savePolicy")}</button>
        {saved && <span role="status" className={s.muted}>{t("policySaved")}</span>}
      </div>
    </form>}
  </FormBox>;
}

// Number prefixes (DN- and RT- by default; numbers already issued keep theirs), the return window and the weight tolerance.
function NumberingBox() {
  const t = useTranslations("shipping.settings");
  const errors = useTranslations("shipping.errors");
  const [v, setV] = useState<ShippingSettings | null>(null);
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => { getShippingSettings().then(setV).catch(() => setV(null)); }, []);
  if (v === null) return null;
  const set = (field: keyof ShippingSettings, value: string) => setV(old => (old ? { ...old, [field]: value } : old));
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setMessage(""); setFailed(false);
    try {
      setV(await updateShippingSettings({ note_prefix: v!.note_prefix, return_prefix: v!.return_prefix,
        return_window_days: Number(v!.return_window_days), weight_tolerance_pct: String(v!.weight_tolerance_pct) }));
      setMessage(t("saved"));
    } catch (e) { setMessage(shippingErrorMessage(e, errors)); setFailed(true); } finally { setBusy(false); }
  }
  const year = new Date().getFullYear();
  return <FormBox number={2} title={t("title")}>
    <form onSubmit={save} aria-label={t("title")}>
      <div className={s.grid}>
        <label className={s.field}>{t("prefix")}<input dir="ltr" required maxLength={20} pattern="[A-Za-z0-9_\-/]+" value={v.note_prefix} onChange={e => set("note_prefix", e.target.value)} /></label>
        <label className={s.field}>{t("returnPrefix")}<input dir="ltr" required maxLength={20} pattern="[A-Za-z0-9_\-/]+" value={v.return_prefix} onChange={e => set("return_prefix", e.target.value)} /></label>
        <label className={s.field}>{t("returnWindow")}<input type="number" dir="ltr" required min={0} max={365} value={v.return_window_days} onChange={e => set("return_window_days", e.target.value)} /></label>
        <label className={s.field}>{t("tolerance")}<input type="number" dir="ltr" required min={0} max={50} step="0.01" value={String(Number(v.weight_tolerance_pct))} onChange={e => set("weight_tolerance_pct", e.target.value)} /></label>
      </div>
      <p className={s.muted}>{t("example", { number: `${v.note_prefix}${year}-0001`, returnNumber: `${v.return_prefix}${year}-0001` })}</p>
      <div className={layout.formActions}>
        <button type="submit" className={buttonClass("primary")} disabled={busy}>{t("save")}</button>
        {message && <span role={failed ? "alert" : "status"} className={failed ? s.error : s.muted}>{message}</span>}
      </div>
    </form>
  </FormBox>;
}
