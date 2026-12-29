"use client";
/**
 * AI-001c: the production summary (spec §4.3). The user picks a period and a language and asks for a draft. The server
 * writes the text itself from local templates, after checking every figure against the production records; this
 * screen shows it as plain text, with the orders it names as links and what it covers. Nothing here is saved.
 */
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { useFormatter } from "@/hooks/useFormatter";
import { PeriodBar } from "@/components/dashboard/DashboardKit";
import { DEFAULT_PERIOD, type Period } from "@/components/dashboard/types";
import s from "@/features/production-demands/demands.module.css";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { aiErrorMessage, generateSummary, SUMMARY_LANGUAGES, type Draft, type SummaryLanguage } from "./api";
import css from "./ai.module.css";

export function ProductionInsightsPage() {
  const t = useTranslations("ai.insights");
  const errors = useTranslations("ai.errors");
  const messages = useTranslations("messages");
  const format = useFormatter();
  const locale = useLocale();
  const [period, setPeriod] = useState<Period>(DEFAULT_PERIOD);
  const [language, setLanguage] = useState<SummaryLanguage>(locale === "en" ? "en" : "ar");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function generate() {
    if (busy) return;
    setBusy(true); setError(""); setDraft(null);
    try { setDraft(await generateSummary(period, language)); }
    catch (e) { setError(aiErrorMessage(e, errors, (x) => getApiErrorMessage(x, messages))); }
    finally { setBusy(false); }
  }

  const missing = draft?.coverage.orders_missing_weights ?? 0;
  return <PageFrame section="AI" title={t("title")} subtitle={t("subtitle")}>
    <div className={s.panel}>
      <div className={css.controls}>
        <div className={css.control}><span className={css.label}>{t("period")}</span>
          <PeriodBar period={period} onPeriod={(p) => { setPeriod(p); setDraft(null); }} /></div>
        <div className={css.control}><span className={css.label} id="ai-summary-language">{t("language")}</span>
          <div className={css.segments} role="group" aria-labelledby="ai-summary-language">
            {SUMMARY_LANGUAGES.map((l) => <button key={l} type="button" aria-pressed={l === language}
              className={`${css.segment} ${l === language ? css.segmentOn : ""}`}
              onClick={() => { setLanguage(l); setDraft(null); }}>{t(`languages.${l}`)}</button>)}
          </div></div>
        <button type="button" className={`${s.button} ${s.primary}`} disabled={busy} onClick={() => void generate()}>
          {busy ? t("generating") : t("generate")}</button>
      </div>
    </div>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {!draft && !error && !busy && <p className={s.muted}>{t("empty")}</p>}
    {draft && <article className={`${s.panel} ${css.draft}`} aria-label={t("draftLabel")}>
      <p className={css.badge} role="note">{t("draftLabel")}</p>
      <p className={s.muted}>{t("draftNote")}</p>
      {/* Plain text: each line is a paragraph, written by React as text; never parsed as HTML or Markdown. */}
      <div className={css.text} lang={draft.language} dir={draft.language === "ar" ? "rtl" : "ltr"} data-testid="ai-draft-text">
        {draft.text.split("\n").filter(Boolean).map((line, i) => <p key={i}>{line}</p>)}
      </div>
      {draft.references.length > 0 && <section className={css.block}>
        <h2 className={css.heading}>{t("references")}</h2>
        <ul className={css.list}>
          {draft.references.map((r) => <li key={r.ref}><Link href={r.href} dir="ltr">{r.order_number}</Link></li>)}
        </ul>
      </section>}
      <section className={css.block}>
        <h2 className={css.heading}>{t("coverage")}</h2>
        <ul className={css.list}>{draft.coverage.sections.map((x) => <li key={x}>{t(`sections.${x}`)}</li>)}</ul>
        {missing > 0 && <p className={s.muted}>{t("missingWeights", { count: missing })}</p>}
      </section>
      <p className={s.muted}>{t("generatedAt", { at: format.dateTime(draft.generated_at) })}</p>
    </article>}
  </PageFrame>;
}
