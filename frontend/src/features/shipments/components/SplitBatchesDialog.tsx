"use client";
import { useState } from "react";
import { useTranslations } from "next-intl";
import { Dialog } from "@/components/ui/Dialog";
import { DialogFooter, Notice } from "@/components/ui/RecordLayout";
import { useProductName } from "@/features/masterdata";
import { useFormatter } from "@/hooks/useFormatter";
import s from "@/features/production-demands/demands.module.css";
import { shippingErrorMessage, todayIso } from "../shipping-errors";
import { splitOrderBatches, type SplitBatch } from "../trips";
import type { FulfilmentItem } from "../types";

export function splitRemaining(remaining: string, count: number): string[] {
  const [whole, fraction = ""] = remaining.split(".");
  const units = BigInt(whole + fraction.padEnd(3, "0"));
  const share = units / BigInt(count);
  return Array.from({length: count}, (_, index) => {
    const value = index + 1 === count ? units - share * BigInt(count - 1) : share;
    return `${value / BigInt(1000)}.${String(value % BigInt(1000)).padStart(3, "0")}`;
  });
}

export function SplitBatchesDialog({orderId, items, onClose, onSaved}: {
  orderId: string; items: FulfilmentItem[]; onClose: () => void; onSaved: () => Promise<void>;
}) {
  const t = useTranslations("shipping.trips");
  const errors = useTranslations("shipping.errors");
  const productName = useProductName();
  const fmt = useFormatter();
  function preview(n: number) {
    const quantities = items.map(item => splitRemaining(item.remaining, n));
    return Array.from({length: n}, (_, index) => ({date: todayIso(),
      lines: items.map((item, column) => ({order_item_id: item.id, quantity: quantities[column][index]})),
    }));
  }
  const [count, setCount] = useState("2");
  const [batches, setBatches] = useState<SplitBatch[]>(() => preview(2));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const valid = batches.length === Number(count) && batches.every(batch => batch.date && batch.lines.some(line => Number(line.quantity) > 0));
  return <Dialog title={t("split")} size="lg" busy={busy} onClose={onClose} onSubmit={event => {
    event.preventDefault();
    if (!valid || busy) return;
    setBusy(true); setError("");
    void splitOrderBatches(orderId, batches.map(batch => ({...batch, lines: batch.lines.filter(line => Number(line.quantity) > 0)})))
      .then(onSaved).then(onClose).catch(error => setError(shippingErrorMessage(error, errors))).finally(() => setBusy(false));
  }} footer={<DialogFooter submitLabel={t("createBatches")} onCancel={onClose} busy={busy} disabled={!valid} />}>
    <label className={s.field}>{t("batchCount")}<input type="number" required min="2" max="100" value={count} onChange={event => {
      const n = Number(event.target.value);
      setCount(event.target.value);
      if (Number.isInteger(n) && n >= 2 && n <= 100) setBatches(preview(n));
    }}/></label>
    {error && <Notice tone="danger" role="alert">{error}</Notice>}
    <div className={s.tableWrap}><table className={s.table}>
      <thead><tr><th>{t("batchColumn")}</th><th>{t("date")}</th>{items.map(item =>
        <th key={item.id}>{productName(item.product_type)} <bdi>{fmt.quantity(item.remaining, item.unit)}</bdi></th>
      )}</tr></thead>
      <tbody>{batches.map((batch, index) => <tr key={index}>
        <td>{index + 1}</td>
        <td><input aria-label={t("batchDate", {batch: index + 1})} type="date" required value={batch.date}
          onChange={event => setBatches(old => old.map((row, n) => n === index ? {...row, date: event.target.value} : row))}/></td>
        {batch.lines.map((line, column) => <td key={line.order_item_id}><input type="number" min="0" step="0.001" required
          aria-label={t("batchQuantity", {batch: index + 1, line: items[column].line_no})} value={line.quantity}
          onChange={event => setBatches(old => old.map((row, n) => n === index ? {...row, lines: row.lines.map(
            (cell, c) => c === column ? {...cell, quantity: event.target.value} : cell)} : row))}/>
        </td>)}
      </tr>)}</tbody>
    </table></div>
  </Dialog>;
}
