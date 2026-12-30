"use client";
/**
 * AI-001c: the production summary (spec §4.3). The user picks a period and a language and asks for a draft. The server
 * writes the text itself from local templates, after checking every figure against the production records; this
 * screen shows it as plain text, with the orders it names as links and what it covers. Nothing here is saved.
 *
 * Each request carries a key (its number, period and language). A response is kept only if its request is still the
 * latest one, and a draft is shown only while the chosen period and language are still those it was asked for: a
 * response for an earlier choice, or for an earlier request, is dropped without a message (Codex B-01 on PR #62).
 * A dropped request was still carried out by the server, so it stays in the usage ledger and counts against the cap.
 */
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { useFormatter } from "@/hooks/useFormatter";
import { PeriodBar } from "@/components/dashboard/DashboardKit";
import { DEFAULT_PERIOD, type Period } from "@/components/dashboard/types";
import s from "@/features/production-demands/demands.module.css";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { aiErrorMessage, generateSummary, SUMMARY_LANGUAGES, type Draft, type SummaryLanguage } from "./api";
import css from "./ai.module.css";

type Shown = { period: Period; language: SummaryLanguage; draft: Draft };

export function ProductionInsightsPage() {
  const t = useTranslations("ai.insights");
  const errors = useTranslations("ai.errors");
  const messages = useTranslations("messages");
  const format = useFormatter();
  const locale = useLocale();
  const [period, setPeriod] = useState<Period>(DEFAULT_PERIOD);
  const [language, setLanguage] = useState<SummaryLanguage>(locale === "en" ? "en" : "ar");
  const [result, setResult] = useState<Shown | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useRef(0);  // the number of the latest request; a response from any other one is dropped
  const draft = result && result.period === period && result.language === language ? result.draft : null;

  async function generate() {
    if (busy) return;
    const key = { id: ++latest.current, period, language };
    setBusy(true); setError(""); setResult(null);
    try {
      const answer = await generateSummary(key.period, key.language);
      if (key.id === latest.current) setResult({ period: key.period, language: key.language, draft: answer });
    } catch (e) {
      if (key.id === latest.current) setError(aiErrorMessage(e, errors, (x) => getApiErrorMessage(x, messages)));
    } finally {
      if (key.id === latest.current) setBusy(false);
    }
  }

  // A new choice drops the request in flight and hides what was shown for the old one.
  function choose(change: () => void) {
    latest.current += 1;
    change();
    setBusy(false); setError(""); setResult(null);
  }

  const missing = draft?.coverage.orders_missing_weights ?? 0;
  return <PageFrame section="AI" title={t("title")} subtitle={t("subtitle")}>
    <div className={s.panel}>
      <div className={css.controls}>
        <div className={css.control}><span className={css.label}>{t("period")}</span>
          <PeriodBar period={period} onPeriod={(p) => choose(() => setPeriod(p))} /></div>
        <div className={css.control}><span className={css.label} id="ai-summary-language">{t("language")}</span>
          <div className={css.segments} role="group" aria-labelledby="ai-summary-language">
            {SUMMARY_LANGUAGES.map((l) => <button key={l} type="button" aria-pressed={l === language}
              className={`${css.segment} ${l === language ? css.segmentOn : ""}`}
              onClick={() => choose(() => setLanguage(l))}>{t(`languages.${l}`)}</button>)}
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
