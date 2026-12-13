"use client";
import { useTranslations } from "next-intl";
import { Money } from "@/components/money/Money";
import s from "@/features/production-demands/demands.module.css";

/** VAT on the lines after discount, to the halala, as the server computes it (commercial/domain/pricing.py). */
export const vatOf = (subtotal: number, rate: number) => Math.round(Math.max(subtotal, 0) * rate) / 100;

/** A sales order's amounts: before VAT, the VAT and the total including VAT. Without a rate (an order saved before VAT
 *  was recorded) only the amount before VAT shows, labelled so, with "VAT not set". */
export function OrderTotals({ subtotal, rate, currency, tax, total }: {
  subtotal: number; rate: number | null; currency: string; tax?: number | null; total?: number | null;
}) {
  const t = useTranslations("commercial.commercialOrders.totals");
  const vat = rate == null ? null : tax ?? vatOf(subtotal, rate);
  const all = vat == null ? null : total ?? subtotal + vat;
  return <dl className={s.grid} style={{ marginBlockEnd: 0 }} aria-label={t("title")}>
    <div><dt className={s.muted}>{t("subtotal")}</dt><dd style={{ margin: 0 }}><Money amount={subtotal} currency={currency} /></dd></div>
    <div><dt className={s.muted}>{rate == null ? t("vat") : rate > 0 ? t("vatRate", { rate: String(rate) }) : t("vat")}</dt>
      <dd style={{ margin: 0 }}>{vat == null ? <span className={s.muted}>{t("vatNotSet")}</span>
        : rate === 0 ? <span>{t("withoutVat")}</span> : <Money amount={vat} currency={currency} />}</dd></div>
    {all != null && <div><dt className={s.muted}>{t("total")}</dt><dd style={{ margin: 0 }}><strong><Money amount={all} currency={currency} /></strong></dd></div>}
  </dl>;
}
