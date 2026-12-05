"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { usePermission } from "@/features/auth/permission-hooks";
import { useProductName } from "@/features/masterdata";
import { ReasonDialog } from "@/features/production-demands/reason-dialog";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { changeItemClosure, getOrderFulfilment } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import type { FulfilmentItem, OrderFulfilment } from "../types";
import { FormBox } from "./FormBox";
import { ShipmentStatusBadge } from "./ShipmentStatusBadge";

const STATUS_TONE: Record<FulfilmentItem["status"], string> = { open: s.blue, complete: s.green, complete_within_tolerance: s.green, closed_short: s.high };

/** The "Shipping" box of a sales order (SHIP-PR2): per item what was ordered, shipped, planned and what remains, and the
 * shipments (batches) that carried it. Read only, except closing an item short or reopening it. */
export function OrderShippingBox({orderId}: {orderId: string}) {
  const canRead = usePermission("shipping:shipments:read");
  const canOverride = usePermission("shipping:fulfilment:override");
  const t = useTranslations("shipping.fulfilment");
  const errors = useTranslations("shipping.errors");
  const name = useProductName();
  const fmt = useFormatter();
  const [data, setData] = useState<OrderFulfilment>();
  const [closeId, setCloseId] = useState<string>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!canRead) return;
    let active = true;
    getOrderFulfilment(orderId).then(result => { if (active) setData(result); })
      .catch(error => { if (active) setError(shippingErrorMessage(error, errors)); });
    return () => { active = false; };
  }, [canRead, orderId, errors]);
  if (!canRead) return null;
  async function change(id: string, reason?: string) {
    setBusy(true); setError("");
    try { setData(await changeItemClosure(orderId, id, reason)); setCloseId(undefined); }
    catch (error) { setError(shippingErrorMessage(error, errors)); }
    finally { setBusy(false); }
  }
  const qty = (value: string, unit: string) => <bdi>{fmt.quantity(value, unit)}</bdi>;
  return <FormBox title={t("shipping")}>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {data?.items && <div className={s.tableWrap}><table className={s.table}>
      <thead><tr>
        <th>#</th><th>{t("columns.product")}</th><th>{t("columns.ordered")}</th><th>{t("columns.shipped")}</th>
        <th>{t("columns.planned")}</th><th>{t("columns.remaining")}</th><th>{t("columns.status")}</th>{canOverride && <th />}
      </tr></thead>
      <tbody>{data.items.map(item => <tr key={item.id}>
        <td>{item.line_no}</td>
        <td>{name(item.product_type)}</td>
        <td>{qty(item.ordered, item.unit)}</td>
        <td>{qty(item.shipped, item.unit)}</td>
        <td>{qty(item.planned, item.unit)}</td>
        <td>{qty(item.remaining, item.unit)}</td>
        <td><span className={`${s.badge} ${STATUS_TONE[item.status]}`}>{t(`itemStatus.${item.status}`)}</span>
          {item.closure_reason && <div className={s.muted}><bdi>{item.closure_reason}</bdi></div>}</td>
        {canOverride && <td>
          {item.status === "open" && <button type="button" className={s.button} disabled={busy} onClick={() => setCloseId(item.id)}>{t("closeShort")}</button>}
          {item.status === "closed_short" && <button type="button" className={s.button} disabled={busy} onClick={() => void change(item.id)}>{t("reopenItem")}</button>}
        </td>}
      </tr>)}</tbody>
    </table></div>}
    {data?.items && (data.shipments?.length ? <div>
      <strong>{t("columns.shipments")}</strong>
      <ul style={{ margin: "8px 0 0", paddingInlineStart: 20 }}>{data.shipments.map(shipment => <li key={shipment.id} style={{ marginBlockEnd: 6 }}>
        <Link href={`/shipments/${shipment.id}`}><bdi dir="ltr">{shipment.number}</bdi></Link>
        {" "}<ShipmentStatusBadge status={shipment.status} />
        {shipment.batch != null && <> · {t("batch", {batch: shipment.batch, order: data.number})}</>}
      </li>)}</ul>
    </div> : <p className={s.muted}>{t("noShipments")}</p>)}
    {closeId && <ReasonDialog title={t("closeShort")} description={t("closeShortHint")} confirmLabel={t("closeShort")}
      busy={busy} onClose={() => setCloseId(undefined)} onConfirm={reason => void change(closeId, reason)} />}
  </FormBox>;
}
