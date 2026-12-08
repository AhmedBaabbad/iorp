"use client";
import {useListPage} from "@/hooks/useListPage";
import {Pagination,ListToolbar} from "@/components/pagination";

import { useCustomerNames } from "@/features/customers/use-customer-names";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { Combobox } from "@/components/ui/Combobox";
import { ListPanel, Notice, StatusBadge, buttonClass } from "@/components/ui/RecordLayout";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { getReturns, type ReturnFilters } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import { RETURN_STATUSES, type ReturnListItem } from "../types";
import { ReturnStatusBadge } from "./ShipmentStatusBadge";

const EMPTY: Required<Omit<ReturnFilters, "shipment_id">> = { status: "", kind: "", date_from: "", date_to: "", search: "" };

// "المرتجعات": goods that came back after leaving, each numbered against its delivery note.
export function ReturnsList() {
  const t = useTranslations("shipping.returns");
  const shipping = useTranslations("shipping");
  const errors = useTranslations("shipping.errors");
  const common = useTranslations("common");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const units = useTranslations("common.units.units");
  const unit = (code: string) => (units.has(code) ? units(code) : code);
  const page=useListPage<ReturnListItem>(EMPTY);
  const {params,accept}=page;
  const filters=page.filters as typeof EMPTY;
  const [rows, setRows] = useState<ReturnListItem[] | null>(null);
  const customerName = useCustomerNames((rows ?? []).map(row => row.customer_id));
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try { accept(await getReturns(params),setRows); } catch (e) { setError(shippingErrorMessage(e, errors)); }
  }, [params, accept, errors]);
  useEffect(() => { void load(); }, [load]);
  const set = (field: keyof typeof EMPTY, value: string) => page.set(field,value);

  return <PageFrame section="Shipping" title={t("listTitle")} subtitle={t("subtitle")} action={<Link href="/shipments" className={buttonClass()}>{shipping("backToList")}</Link>}>
    <ListToolbar sort={page.sort} onSort={page.setSort} search={filters.search} onSearch={value=>page.set("search",value)} searchHint={t("searchPlaceholder")} onClear={page.clear} hasFilters={page.hasFilters}>
      <Combobox label={t("fields.kind")} value={filters.kind} placeholder={t("allKinds")}
        options={(["delivery", "customer"] as const).map(id => ({id, name: t(`kinds.${id}`)}))} onChange={id => set("kind", id)} />
      <Combobox label={t("fields.status")} value={filters.status} placeholder={shipping("filters.allStatuses")}
        options={RETURN_STATUSES.map(id => ({id, name: t(`statuses.${id}`)}))} onChange={id => set("status", id)} />
      <label className={s.field}>{shipping("filters.dateFrom")}<input type="date" value={filters.date_from} onChange={e => set("date_from", e.target.value)} /></label>
      <label className={s.field}>{shipping("filters.dateTo")}<input type="date" value={filters.date_to} min={filters.date_from || undefined} onChange={e => set("date_to", e.target.value)} /></label>
    </ListToolbar>
    {error && <Notice tone="danger" role="alert">{error}{" "}
      <button type="button" className={buttonClass()} onClick={() => void load()}>{common("actions.retry")}</button></Notice>}
    {!error && rows === null && <p className={s.muted}>{messages("loading.default")}</p>}
    {!error && rows && <ListPanel label={t("listTitle")} isEmpty={rows.length === 0} empty={t("empty")} emptyHint={t("emptyHint")}
      footer={<Pagination {...page.pagination} disabled={page.pending}/>}>
      <div className={s.tableWrap}><table className={s.table} aria-label={t("listTitle")}>
        <thead><tr>{["number", "requested_at", "note", "customer", "kind", "reason", "quantity", "status"].map(c => <th key={c}>{t(`fields.${c}`)}</th>)}</tr></thead>
        <tbody>{rows.map(r => <tr key={r.id}>
          <td><Link href={`/shipment-returns/${r.id}`}><bdi dir="ltr">{r.return_no}</bdi></Link></td>
          <td>{fmt.date(r.requested_at)}</td>
          <td><Link href={`/shipments/${r.shipment_id}`}><bdi dir="ltr">{r.shipment_no}</bdi></Link></td>
          <td>{customerName(r.customer_id, r.customer_name)}{r.customer_reference && <div className={s.muted}><bdi>{r.customer_reference}</bdi></div>}</td>
          <td>{t(`kinds.${r.kind}`)}</td>
          <td>{t(`reasons.${r.reason}`)}<div className={s.muted}>{t(`responsibility.${r.responsibility}`)}</div></td>
          <td><bdi>{r.quantities.map(q => fmt.quantity(q.quantity, unit(q.unit))).join(" · ") || "—"}</bdi>
            {r.weight_kg && <div className={s.muted}><bdi>{fmt.quantity(r.weight_kg, unit("kg"))}</bdi></div>}</td>
          <td><ReturnStatusBadge status={r.status} />{r.is_late && <div><StatusBadge tone="danger">{t("late")}</StatusBadge></div>}
            {r.quality_status && <div className={s.muted}>{t(`quality.status.${r.quality_status}`)}</div>}</td>
        </tr>)}</tbody>
      </table></div>
    </ListPanel>}
  </PageFrame>;
}
