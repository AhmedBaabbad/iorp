"use client";
import {useListPage} from "@/hooks/useListPage";
import {Pagination,ListToolbar} from "@/components/pagination";

import { useCustomerNames } from "@/features/customers/use-customer-names";
import { DriverAffiliation } from "@/features/reference-directory/DirectorySelect";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { S } from "@/lib/shipping-permissions";
import { getShipments, type ShipmentFilters } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import { DELIVERY_METHODS, SHIPMENT_STATUSES, type ShipmentListItem } from "../types";
import { ShipmentStatusBadge } from "./ShipmentStatusBadge";
import { Combobox } from "@/components/ui/Combobox";
import { ListPanel, Notice, StatusBadge, buttonClass } from "@/components/ui/RecordLayout";

const EMPTY: Required<ShipmentFilters> = { status: "", method: "", date_from: "", date_to: "", search: "" };

// "إشعارات التسليم": delivery notes, from preparation to receipt by the customer.
export function ShipmentsList() {
  const t = useTranslations("shipping");
  const trips = useTranslations("shipping.trips");
  const canReadTrip = usePermission(S.TRIPS_READ);
  const errors = useTranslations("shipping.errors");
  const common = useTranslations("common");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const units = useTranslations("common.units.units");
  const unit = (code: string) => (units.has(code) ? units(code) : code);
  const canCreate = usePermission(S.SHIPMENTS_CREATE);
  const page=useListPage<ShipmentListItem>(EMPTY);
  const {params,accept}=page;
  const filters=page.filters as Required<ShipmentFilters>;
  const [rows, setRows] = useState<ShipmentListItem[] | null>(null);
  const customerName = useCustomerNames((rows ?? []).map(row => row.customer_id));
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try { accept(await getShipments(params),setRows); } catch (e) { setError(shippingErrorMessage(e, errors)); }
  }, [params, accept, errors]);
  useEffect(() => { void load(); }, [load]);
  const set = (field: keyof ShipmentFilters, value: string) => page.set(field,value);

  const statusOptions = SHIPMENT_STATUSES.map(id => ({id, name: t(`statuses.${id}`)}));
  const methodOptions = DELIVERY_METHODS.map(id => ({id, name: t(`methods.${id}`)}));
  const transportOf = (r: ShipmentListItem) => r.delivery_method === "carrier" ? r.carrier_name : [r.driver_name, r.vehicle_plate].filter(Boolean).join(" · ");

  return <PageFrame section="Shipping" title={t("listTitle")} subtitle={t("subtitle")}
    action={canCreate && <Link href="/shipments/new" className={buttonClass("primary")}>{t("newButton")}</Link>}>
    <ListToolbar sort={page.sort} onSort={page.setSort} search={filters.search} onSearch={value=>page.set("search",value)} searchHint={t("filters.searchPlaceholder")} onClear={page.clear} hasFilters={page.hasFilters}>
      <Combobox label={t("fields.status")} value={filters.status} placeholder={t("filters.allStatuses")} options={statusOptions} onChange={id => set("status", id)} />
      <Combobox label={t("fields.method")} value={filters.method} placeholder={t("filters.allMethods")} options={methodOptions} onChange={id => set("method", id)} />
      <label className={s.field}>{t("filters.dateFrom")}<input type="date" value={filters.date_from} onChange={e => set("date_from", e.target.value)} /></label>
      <label className={s.field}>{t("filters.dateTo")}<input type="date" value={filters.date_to} min={filters.date_from || undefined} onChange={e => set("date_to", e.target.value)} /></label>
    </ListToolbar>
    {error && <Notice tone="danger" role="alert">{error} <button type="button" className={buttonClass()} onClick={() => void load()}>{common("actions.retry")}</button></Notice>}
    {!error && rows === null && <p className={s.muted}>{messages("loading.default")}</p>}
    {!error && rows && <ListPanel label={t("listTitle")} isEmpty={rows.length === 0} empty={t("empty")} emptyHint={t("emptyHint")}
      footer={<Pagination {...page.pagination} disabled={page.pending}/>}>
      <table className={s.table} aria-label={t("listTitle")}>
        <thead><tr>{(["number", "date", "customer", "quantity"] as const).map(c => <th key={c}>{t(`fields.${c}`)}</th>)}
          <th>{trips("tripTransport")}</th><th>{t("fields.status")}</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.id}>
          <td><Link href={`/shipments/${r.id}`}><bdi dir="ltr">{r.shipment_no}</bdi></Link></td>
          <td>{fmt.date(r.shipment_date)}</td>
          <td>{customerName(r.customer_id, r.customer_name)}{r.customer_reference && <div className={s.muted}><bdi>{r.customer_reference}</bdi></div>}</td>
          <td><bdi>{r.quantities.map(q => fmt.quantity(q.quantity, unit(q.unit))).join(" · ") || "—"}</bdi>
            {r.weight_total_kg && <div className={s.muted}><bdi>{fmt.quantity(r.weight_total_kg, unit("kg"))}</bdi></div>}</td>
          <td>{r.trip ? <>{canReadTrip ? <Link href={`/shipping/trips/${r.trip.id}`}><bdi dir="ltr">{r.trip.number}</bdi></Link> : <bdi dir="ltr">{r.trip.number}</bdi>}
              {r.trip.shared && <> <StatusBadge tone="warning">{trips("shared", {count: r.trip.customer_count})}</StatusBadge></>}</>
            : !r.delivery_method && <span className={s.muted}>{trips("unassigned")}</span>}
            {r.delivery_method && <div className={s.muted}>{t(`methods.${r.delivery_method}`)}{transportOf(r) && <> · <bdi>{transportOf(r)}</bdi></>}</div>}
            {r.delivery_method && r.delivery_method !== "carrier" && r.driver_name && <div className={s.muted}><DriverAffiliation value={r.driver_affiliation}/></div>}</td>
          <td><ShipmentStatusBadge status={r.status} />
            {r.attempt > 1 && <div className={s.muted}>{t("attemptBadge", { n: String(r.attempt) })}</div>}
            {r.open_returns > 0 && <div className={s.muted}>{t("openReturnsHint", { count: String(r.open_returns) })}</div>}</td>
        </tr>)}</tbody>
      </table>
    </ListPanel>}
  </PageFrame>;
}
