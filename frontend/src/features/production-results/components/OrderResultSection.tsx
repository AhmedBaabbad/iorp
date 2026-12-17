"use client";
import { EntriesTable } from "./EntriesTable";
import { Dialog } from "@/components/ui/Dialog";

import {useUnitLabel} from "@/components/UnitLabel";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useTranslations } from "next-intl";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { correctResultEntry, createResultEntry, deleteResultEntry, getOrderResult, updateResultEntry } from "../api";
import { RESULT_PENDING_STATUSES } from "../result-rules";
import type { OrderResult, ResultOriginal, ResultSummary } from "../types";
import { CorrectionDialog } from "./CorrectionDialog";
import { ResultEntryDialog } from "./ResultEntryDialog";
import { resultErrorMessage } from "./result-errors";
import { P } from "@/lib/production-permissions";
import { WeightLossPanel } from "./WeightLossPanel";
import css from "./order-result.module.css";

type Dialog = { kind: "add" } | { kind: "edit" | "delete" | "correct"; entry: ResultOriginal } | null;
const pct = (value: string | null) => (value === null ? "—" : `${value}%`);

// "النتيجة النهائية للإنتاج": shown for completed and closed orders; what can be done comes from the server.
export function OrderResultSection({ order, revision = 0, onChanged }: {
  order: { id: string; status: string }; revision?: number; onChanged?: () => void;
}) {
  const unitText = useUnitLabel();
  const t = useTranslations("production.results");
  const canRead = usePermission(P.RESULTS_READ);
  const available = order.status === "completed" || order.status === "closed";
  const [view, setView] = useState<OrderResult | null>(null);
  const [loadError, setLoadError] = useState("");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoadError("");
    try { setView(await getOrderResult(order.id)); } catch (e) { setLoadError(resultErrorMessage(e, t)); }
  }, [order.id, t]);
  useEffect(() => { if (canRead && available) void load(); }, [canRead, available, load, revision, order.status]);
  // Opened from the results screen (…#result): bring the section into view once it has loaded.
  const loaded = Boolean(view);
  useEffect(() => {
    if (loaded && typeof window !== "undefined" && window.location.hash === "#result") document.getElementById("result")?.scrollIntoView({ block: "start" });
  }, [loaded]);

  async function run(action: () => Promise<OrderResult | void>) {
    setBusy(true); setError("");
    try {
      const next = await action();
      if (next) setView(next); else await load();
      setDialog(null);
      onChanged?.();
    } catch (e) { setError(resultErrorMessage(e, t)); }
    finally { setBusy(false); }
  }
  const close = () => { setDialog(null); setError(""); };

  if (!canRead || order.status === "cancelled") return null;
  if (!available) {
    return RESULT_PENDING_STATUSES.includes(order.status)
      ? <section className={s.panel} aria-label={t("title")}><h2 className={css.pendingTitle}>{t("title")}</h2><p className={`${s.muted} ${css.flush}`}>{t("pendingHint")}</p></section>
      : null;
  }

  return <section id="result" className={s.panel} aria-label={t("title")}>
    <div className={`${s.actions} ${css.heading}`}>
      <h2 className={css.flush}>{t("title")}</h2>
    </div>
    <p className={s.muted}>{view?.locked ? t("lockedHint") : t("editableHint")}</p>
    {loadError && <p role="alert" className={s.error}>{loadError}</p>}
    {error && !dialog && <p role="alert" className={s.error}>{error}</p>}
    {view && <>
      {view.totals.map(total => <SummaryCards key={total.unit} summary={total} unit={total.unit} showUnit={view.totals.length > 1} />)}
      {view.weight_loss && <WeightLossPanel loss={view.weight_loss} orderId={order.id} editable={view.can_edit_core_weights} onSaved={next => { setView(next); onChanged?.(); }} />}
      {view.allocation_level === "none" && <p className={s.muted}>{t("noAllocationHint")}</p>}
      <EntriesTable entries={view.entries} busy={busy} onAction={(kind, entry) => setDialog({ kind, entry })}
        action={view.actions.includes("create") && <button type="button" className={`${s.button} ${s.primary}`} disabled={busy} onClick={() => setDialog({ kind: "add" })}>{t("actions.add")}</button>} />
    </>}
    {view && dialog?.kind === "add" && <ResultEntryDialog view={view} entry={null} busy={busy} error={error} onClose={close}
      onSave={body => run(() => createResultEntry(order.id, body))} />}
    {view && dialog?.kind === "edit" && <ResultEntryDialog view={view} entry={dialog.entry} busy={busy} error={error} onClose={close}
      onSave={body => run(() => updateResultEntry(order.id, dialog.entry.id, body))} />}
    {dialog?.kind === "correct" && <CorrectionDialog entry={dialog.entry} busy={busy} error={error} onClose={close}
      onSave={body => run(() => correctResultEntry(order.id, dialog.entry.id, body))} />}
    {dialog?.kind === "delete" && <Dialog title={t("delete.title")} onClose={close} busy={busy} role="alertdialog"
      footer={<><button type="button" className={s.button} disabled={busy} onClick={close} autoFocus>{t("actions.cancel")}</button>
        <button type="button" className={`${s.button} ${s.danger}`} disabled={busy} onClick={() => run(() => deleteResultEntry(order.id, dialog.entry.id))}>{t("actions.delete")}</button></>}>
      <p className={s.muted}>{t("delete.text", { disposition: t(`dispositions.${dialog.entry.disposition}`), quantity: dialog.entry.quantity, unit: unitText(dialog.entry.unit) })}</p>
      {error && <p role="alert" className={s.error}>{error}</p>}
    </Dialog>}
  </section>;
}

export function SummaryCards({ summary, unit, showUnit }: { summary: ResultSummary; unit: string; showUnit?: boolean }) {
  const t = useTranslations("production.results");
  const fmt = useFormatter();
  const q = (value: string) => <bdi>{fmt.quantity(value, unit)}</bdi>;
  const cards: [string, ReactNode][] = [
    ["planned", q(summary.planned_qty)], ["customerGood", q(summary.customer_good)], ["stockGood", q(summary.stock_good)],
    ["samples", q(summary.samples_total)], ["scrap", q(summary.scrap_total)], ["rework", q(summary.rework_total)],
    ["fulfillment", pct(summary.fulfillment_pct)], ["lossPct", pct(summary.loss_pct)],
  ];
  return <div className={css.summary}>
    {showUnit && <h3 className={css.summaryHeading}>{t("summary.unitGroup", { unit })}</h3>}
    <dl className={`${s.grid} ${css.flush}`} aria-label={t("summary.label", { unit })}>
      {cards.map(([key, value]) => <div key={key} className={`${s.panel} ${css.card}`}>
        <dt className={s.muted}>{t(`summary.${key}`)}</dt><dd className={css.value}>{value}</dd>
      </div>)}
    </dl>
    <p className={s.muted}>
      {t("summary.details", { good: summary.good_total, samplesLoss: summary.samples_loss, loss: summary.loss_total, total: summary.total_output, unit })}
      {" · "}{t("summary.yield")}: {pct(summary.yield_pct)}{" · "}{t("summary.variance")}: <bdi>{fmt.quantity(summary.variance_qty, unit)}</bdi>
      {summary.secondary_totals.map(sec => <span key={sec.unit}>{" · "}{t("summary.secondary")}: <bdi>{fmt.quantity(sec.quantity, sec.unit)}</bdi></span>)}
    </p>
  </div>;
}
