"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";
import {RecordHistoryTabs} from "@/components/RecordHistoryTabs";

import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import {useAuth} from "@/features/auth";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { MD } from "@/lib/masterdata-permissions";
import { getBusinessSettings, updateBusinessSettings } from "../api";
import { refreshCatalog } from "../catalog";
import { masterdataErrorMessage } from "../masterdata-errors";
import type { BusinessSettings } from "../types";
import { coreWeightInKg, type CoreWeightUnit } from "@/lib/core-weight";
import { useUnitLabel } from "@/components/UnitLabel";
import css from "./general-settings.module.css";

const RATE = /^\d{1,3}(\.\d{1,2})?$/;

// «الإعدادات العامة»: the VAT rate and the default currency of new quotations and purchase orders.
export function GeneralSettings() {
  const {user}=useAuth();
  const t = useTranslations("masterdata.settings");
  const errors = useTranslations("masterdata.errors");
  const messages = useTranslations("messages");
  const currencies = useTranslations("common.currencies");
  const unitLabel = useUnitLabel();
  const canEdit = usePermission(MD.SETTINGS_UPDATE);
  const [v, setV] = useState<BusinessSettings | null>(null);
  const [rate, setRate] = useState("");
  const [core, setCore] = useState("");
  const [coreUnit, setCoreUnit] = useState<CoreWeightUnit>("kg");
  const [coreChanged, setCoreChanged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    getBusinessSettings().then(x => { setV(x); setRate(String(Number(x.vat_rate))); setCore(x.default_core_weight_kg ?? ""); }).catch(e => setError(masterdataErrorMessage(e, errors)));
  }, [errors]);
  const valid = RATE.test(rate.trim()) && Number(rate) <= 100;
  const coreKg = coreWeightInKg(core, coreUnit);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!v || !valid || coreKg === undefined || busy) return;
    setBusy(true); setMessage(""); setError("");
    try {
      const saved = await updateBusinessSettings({ vat_rate: rate.trim(), default_currency: v.default_currency,
        ...(coreChanged ? { default_core_weight_kg: coreKg } : {}),
      });
      setV(saved); setRate(String(Number(saved.vat_rate))); refreshCatalog(); setMessage(t("saved"));
      setCore(saved.default_core_weight_kg ?? ""); setCoreUnit("kg"); setCoreChanged(false);
    } catch (e) { setError(masterdataErrorMessage(e, errors)); } finally { setBusy(false); }
  }
  return <PageFrame title={t("title")} subtitle={t("subtitle")}><RecordHistoryTabs entityType="masterdata_settings" entityId={user?.organization_id ?? ""} namespace="masterdata.recordHistory">
    {error && <p role="alert" className={s.error}>{error}</p>}
    {!v && !error && <p className={s.muted}>{messages("loading.default")}</p>}
    {v && <form className={s.panel} onSubmit={submit} aria-label={t("title")}>
      <fieldset disabled={!canEdit || busy} className={css.fields}>
        <div className={s.grid}>
          <label className={s.field}>{t("vatRate")}<input inputMode="decimal" dir="ltr" required value={rate} onChange={e => setRate(e.target.value)} />
            <span className={s.muted}>{t("vatHint")}</span></label>
          <label className={s.field}>{t("currency")}
            <RecordCombobox aria-label={t("currency")} value={v.default_currency} onChange={selectedValue => setV({ ...v, default_currency: selectedValue as BusinessSettings["default_currency"] })}>
              {v.currencies.map(c => <option key={c} value={c}>{currencies.has(c) ? currencies(c) : c} ({c})</option>)}</RecordCombobox>
            <span className={s.muted}>{t("currencyHint")}</span></label>
          <label className={s.field}>{t("defaultCoreWeight")}
            <input inputMode="decimal" dir="ltr" value={core} onChange={event => { setCore(event.target.value); setCoreChanged(true); }} />
          </label>
          <label className={s.field}>{t("coreWeightUnit")}
            <RecordCombobox aria-label={t("coreWeightUnit")} value={coreUnit} onChange={value => { setCoreUnit(value as CoreWeightUnit); setCoreChanged(true); }}>
              <option value="g">{unitLabel("g")}</option><option value="kg">{unitLabel("kg")}</option>
            </RecordCombobox>
          </label>
        </div>
        {!valid && <p className={s.error}>{t("vatInvalid")}</p>}
        {coreKg === undefined && <p className={s.error}>{t("coreWeightInvalid")}</p>}
        <p className={s.muted}>{t("note")}</p>
        {canEdit && <div className={s.actions}><button type="submit" className={`${s.button} ${s.primary}`} disabled={!valid || coreKg === undefined || busy}>{t("save")}</button>
          {message && <span role="status" className={s.muted}>{message}</span>}</div>}
      </fieldset>
    </form>}
  </RecordHistoryTabs></PageFrame>;
}
