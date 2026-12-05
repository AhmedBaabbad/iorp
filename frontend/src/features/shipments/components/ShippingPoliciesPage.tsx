"use client";
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { PageFrame } from "@/components/layout/page-frame";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { getShippingPolicy, updateShippingPolicy } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import type { ShippingPolicy } from "../types";

export function ShippingPoliciesPage() {
  const t = useTranslations("shipping.fulfilment");
  const errors = useTranslations("shipping.errors");
  const canEdit = usePermission("shipping:policies:manage");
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
  async function save(value: ShippingPolicy) {
    setBusy(true);
    setError("");
    const {require_sales_order, over_tolerance_pct, under_tolerance_pct, over_action, allow_quick_order} = value;
    try {
      setPolicy(await updateShippingPolicy({require_sales_order, over_tolerance_pct, under_tolerance_pct, over_action, allow_quick_order}));
      setSaved(true);
    }
    catch (error) { setError(shippingErrorMessage(error, errors)); }
    finally { setBusy(false); }
  }
  return <PageFrame title={t("policies")}>
    {error && <p role="alert">{error}</p>}
    {policy && <form className={s.panel} onSubmit={event => { event.preventDefault(); void save(policy); }}>
      <fieldset disabled={!canEdit || busy} className={s.grid}>
        <label><input type="checkbox" checked={policy.require_sales_order}
          onChange={event => edit("require_sales_order", event.target.checked)} /> {t("requireOrder")}</label>
        <label><input type="checkbox" checked={policy.allow_quick_order}
          onChange={event => edit("allow_quick_order", event.target.checked)} /> {t("allowQuick")}</label>
        <label className={s.field}>{t("overPct")}<input type="number" required min="0" max="50" step="0.01"
          value={policy.over_tolerance_pct} onChange={event => edit("over_tolerance_pct", event.target.value)} /></label>
        <label className={s.field}>{t("underPct")}<input type="number" required min="0" max="50" step="0.01"
          value={policy.under_tolerance_pct} onChange={event => edit("under_tolerance_pct", event.target.value)} /></label>
        <label className={s.field}>{t("overAction")}<select value={policy.over_action}
          onChange={event => edit("over_action", event.target.value as ShippingPolicy["over_action"])}>
          <option value="warn">{t("warn")}</option><option value="block">{t("block")}</option>
        </select></label>
      </fieldset>
      {canEdit && <button className={s.button} disabled={busy}>{t("savePolicy")}</button>}
      {saved && <p role="status">{t("policySaved")}</p>}
    </form>}
  </PageFrame>;
}
