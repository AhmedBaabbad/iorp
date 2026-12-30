"use client";
/**
 * AI-001c: the organization's AI switch and monthly cost cap (spec §6.3, §7.2), for holders of ai:settings:manage.
 * Every change needs a reason, kept in the activity log. A cap below what this month has committed is refused by the
 * server, which stays the arbiter; this screen only shows the state and the server's answer.
 */
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { useFormatter } from "@/hooks/useFormatter";
import s from "@/features/production-demands/demands.module.css";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { aiErrorMessage, getAiSettings, updateAiSettings, type AiSettings } from "./api";
import { formatAmount } from "./amount";
import css from "./ai.module.css";

const CAP = /^\d{1,6}(\.\d{1,6})?$/;  // the server's bounds: Numeric(12,6), at least zero

export function AiSettingsPage() {
  const t = useTranslations("ai.settings");
  const errors = useTranslations("ai.errors");
  const messages = useTranslations("messages");
  const format = useFormatter();
  const locale = useLocale();
  const [current, setCurrent] = useState<AiSettings | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [cap, setCap] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const fail = (e: unknown) => setError(aiErrorMessage(e, errors, (x) => getApiErrorMessage(x, messages)));
  const show = (x: AiSettings) => { setCurrent(x); setEnabled(x.enabled); setCap(x.monthly_cost_cap); };

  useEffect(() => { getAiSettings().then(show).catch(fail); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const capValid = CAP.test(cap.trim());
  const reasonGiven = reason.trim().length > 0;
  const money = (value: string) => { const shown = formatAmount(value, locale); return current?.currency ? `${shown} ${current.currency}` : shown; };

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!capValid || !reasonGiven || busy) return;
    setBusy(true); setSaved(""); setError("");
    try {
      show(await updateAiSettings({ enabled, monthly_cost_cap: cap.trim(), change_reason: reason.trim() }));
      setReason(""); setSaved(t("saved"));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  return <PageFrame section="AI" title={t("title")} subtitle={t("subtitle")}>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {!current && !error && <p className={s.muted}>{messages("loading.default")}</p>}
    {current && <>
      <section className={s.panel} aria-label={t("status")}>
        {!current.feature_enabled && <p role="note" className={css.warning}>{t("featureOff")}</p>}
        <dl className={css.facts}>
          <div><dt>{t("status")}</dt><dd>{current.enabled ? t("on") : t("off")}</dd></div>
          <div><dt>{t("cap")}</dt><dd dir="ltr">{money(current.monthly_cost_cap)}</dd></div>
          <div><dt>{t("currency")}</dt><dd>{current.currency ?? t("currencyUnset")}</dd></div>
          <div><dt>{t("spent")}</dt><dd dir="ltr">{money(current.month.spent)}</dd></div>
          <div><dt>{t("reserved")}</dt><dd dir="ltr">{money(current.month.reserved)}</dd></div>
          <div><dt>{t("provider")}</dt><dd dir="ltr">{current.provider}</dd></div>
          <div><dt>{t("lastChange")}</dt><dd>{current.changed_at
            ? <>{t("changedBy", { name: current.changed_by_name ?? "—", at: format.dateTime(current.changed_at) })}
              {current.change_reason && <span className={css.reason}>{current.change_reason}</span>}</>
            : t("neverChanged")}</dd></div>
        </dl>
      </section>
      <form className={s.panel} onSubmit={submit} aria-label={t("title")}>
        <fieldset disabled={busy} className={css.fields}>
          <label className={css.check}><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />{t("enabled")}</label>
          <div className={s.grid}>
            <label className={s.field}>{t("cap")}
              <input inputMode="decimal" dir="ltr" required value={cap} onChange={(e) => setCap(e.target.value)} aria-invalid={!capValid} />
              <span className={s.muted}>{t("capHint")}</span></label>
            <label className={s.field}>{t("currency")}
              <input value={current.currency ?? t("currencyUnset")} readOnly aria-readonly="true" /></label>
          </div>
          <label className={s.field}>{t("reason")}
            <textarea required rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
            <span className={s.muted}>{t("reasonHint")}</span></label>
          {!capValid && <p className={s.error}>{t("capInvalid")}</p>}
          {!reasonGiven && <p className={s.muted}>{t("reasonRequired")}</p>}
          <div className={s.actions}>
            <button type="submit" className={`${s.button} ${s.primary}`} disabled={!capValid || !reasonGiven || busy}>{t("save")}</button>
            {saved && <span role="status" className={s.muted}>{saved}</span>}
          </div>
        </fieldset>
      </form>
    </>}
  </PageFrame>;
}
