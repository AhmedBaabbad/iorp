"use client";

import { useId, type ReactNode } from "react";
import { useTranslations } from "next-intl";
import { RecordHistoryButton } from "@/components/RecordHistoryButton";
import { MenuButton, StatusBadge, buttonClass, type Tone } from "@/components/ui/RecordLayout";
import { useFormatter } from "@/hooks/useFormatter";
import { useUnitLabel } from "@/components/UnitLabel";
import type { Disposition, EntryAction, ResultEntry, ResultOriginal } from "../types";
import css from "./entries-table.module.css";

const tones: Record<Disposition, Tone> = {
  customer_good: "success", stock_good: "info", sample: "neutral", scrap: "warning", rework: "neutral",
};
const columns = ["item", "disposition", "quantity", "reasonNotes", "by", "actions"] as const;

export function EntriesTable({ entries, busy, onAction, action }: {
  entries: ResultOriginal[]; busy: boolean; onAction: (action: EntryAction, entry: ResultOriginal) => void; action?: ReactNode;
}) {
  const t = useTranslations("production.results");
  const titleId = useId();
  return <section className={css.panel} aria-labelledby={titleId}>
    <div className={css.heading}>
      <h3 id={titleId}>{t("entriesLabel")} {entries.length > 0 && <span className={css.count}>{entries.length}</span>}</h3>
      {action}
    </div>
    {entries.length ? <Table entries={entries} busy={busy} onAction={onAction} /> : <p className={css.empty}>{t("empty")}</p>}
  </section>;
}

function Table({ entries, busy, onAction }: {
  entries: ResultOriginal[]; busy: boolean; onAction: (action: EntryAction, entry: ResultOriginal) => void;
}) {
  const t = useTranslations("production.results");
  const fmt = useFormatter();
  const unit = useUnitLabel();

  function cells(entry: ResultEntry, correction = false) {
    const sign = (value: string) => correction && Number(value) > 0 ? "+" : "";
    const reason = correction ? entry.correction_reason : entry.reason_code;
    return <>
      <td>{entry.line_no == null ? "—" : t("weightLoss.itemNumber", { line: entry.line_no })}</td>
      <td><div className={css.badges}>
        <StatusBadge tone={tones[entry.disposition]}>{t(`dispositions.${entry.disposition}`)}</StatusBadge>
        {entry.counts_as_loss && <small><StatusBadge tone="warning">{t("columns.countsAsLoss")}</StatusBadge></small>}
        {correction && <small>{t("entryTypes.correction")}</small>}
      </div></td>
      <td><strong><bdi dir="ltr">{sign(entry.quantity)}{fmt.number(entry.quantity)}</bdi> {unit(entry.unit)}</strong>
        {entry.secondary_quantity != null && <small className={css.muted}>
          <bdi dir="ltr">{sign(entry.secondary_quantity)}{fmt.number(entry.secondary_quantity)}</bdi> {entry.secondary_unit && unit(entry.secondary_unit)}
        </small>}
      </td>
      <td>{reason || (!entry.notes && "—")}{entry.notes && <small className={css.muted}>{entry.notes}</small>}</td>
      <td>{entry.created_by_name ?? "—"}<small className={css.muted}>{fmt.dateTime(entry.created_at)}</small></td>
    </>;
  }

  return <div className={css.tableWrap}><table className={css.table} role="table" aria-label={t("entriesLabel")}>
    <thead><tr>{columns.map(column => <th key={column} scope="col">{t(`columns.${column}`)}</th>)}</tr></thead>
    {entries.map(entry => <tbody key={entry.id} role="rowgroup">
      <tr role="row">{cells(entry)}<td><div className={css.actions}>
        <RecordHistoryButton entityType="production_result" entityId={entry.id} namespace="production.recordHistory" className={buttonClass()} />
        {!!entry.actions.length && <MenuButton iconOnly label={t("entryMenu", { line: entry.line_no ?? "—" })} disabled={busy}
          items={entry.actions.map(action => ({ key: action, label: t(`actions.${action}`), onClick: () => onAction(action, entry) }))} />}
      </div></td></tr>
      {entry.corrections.map(correction => <tr role="row" className={css.correction} key={correction.id}>{cells(correction, true)}<td /></tr>)}
      {!!entry.corrections.length && <tr role="row"><td colSpan={6} className={css.effective}>
        {t("effective", { value: fmt.number(entry.effective_quantity), unit: unit(entry.unit) })}
      </td></tr>}
    </tbody>)}
  </table></div>;
}
