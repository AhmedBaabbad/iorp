"use client";
import { useCustomerNames } from "@/features/customers/use-customer-names";
import { UnitLabel } from "@/components/UnitLabel";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { AllocationStatusBadge } from "@/features/production-demands/demand-allocations";
import type { ProductionOrderData } from "../types";
import s from "@/features/production-demands/demands.module.css";
import { formatDate, formatDateTime } from "@/lib/formatters";
import type { Locale } from "@/i18n/config";

// Released rows stay listed: a cancelled order never loses its demand origin.
// Cancelling the order is a status action (OrderStatusPanel), not part of this section.
export function OrderAllocations({ order }: { order: ProductionOrderData }) {
  const t = useTranslations("production.allocation");
  const customerName = useCustomerNames((order.allocations ?? []).map(row => row.customer_id));
  const d = useTranslations("production.demands");
  const locale = useLocale() as Locale;
  const fmt = { dateTime: (v: string) => formatDateTime(v, locale) };
  return <section className={s.panel}><h2>{t("sources")}</h2>
    {!order.allocations?.length ? <p>{t("empty")}</p> : <div className={s.tableWrap}><table className={s.table}>
      <thead><tr><th>{d("customer")}</th><th>{d("demandNumber")}</th><th>{d("lineNo")}</th><th>{t("allocated")}</th><th>{d("unit")}</th><th>{t("allocationStatus")}</th><th>{t("releasedAt")}</th><th>{t("releaseReason")}</th></tr></thead>
      <tbody>{order.allocations.map(a => <tr key={a.id} style={a.status === "released" ? { opacity: 0.75 } : undefined}>
        <td>{customerName(a.customer_id, a.customer_name)}</td><td><Link href={`/production/demands/${a.production_demand_id}`}>{a.demand_number}</Link></td><td>{a.demand_item_line_no}</td><td>{a.allocated_quantity}</td><td><UnitLabel value={a.unit}/></td>
        <td><AllocationStatusBadge status={a.status} /></td><td>{a.released_at ? fmt.dateTime(a.released_at) : "—"}</td><td>{a.release_reason ?? "—"}</td>
      </tr>)}</tbody>
      <tfoot><tr><th colSpan={3}>{t("activeTotal")}</th><td>{order.active_allocated_quantity ?? order.planned_quantity}</td><td><UnitLabel value={order.unit}/></td><td colSpan={3} /></tr></tfoot>
    </table></div>}
  </section>;
}
