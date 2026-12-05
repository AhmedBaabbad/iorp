"use client";
import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Combobox } from "@/components/ui/Combobox";
import { Dialog } from "@/components/ui/Dialog";
import { useProductName } from "@/features/masterdata";
import { useFormatter } from "@/hooks/useFormatter";
import s from "@/features/production-demands/demands.module.css";
import { getShippableOrders } from "../api";
import { shippingErrorMessage } from "../shipping-errors";
import type { FulfilmentItem, OrderFulfilment } from "../types";

export function SalesOrderPicker({customerId, onClose, onPick}: {
  customerId: string; onClose: () => void; onPick: (order: OrderFulfilment, items: FulfilmentItem[]) => void;
}) {
  const t = useTranslations("shipping.fulfilment");
  const errors = useTranslations("shipping.errors");
  const productName = useProductName();
  const fmt = useFormatter();
  const [orders, setOrders] = useState<OrderFulfilment[]>([]);
  const [orderId, setOrderId] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    getShippableOrders(customerId).then(rows => { if (active) setOrders(rows); })
      .catch(error => { if (active) setError(shippingErrorMessage(error, errors)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [customerId, errors]);
  const order = orders.find(row => row.id === orderId);
  return <Dialog title={t("addFromOrder")} onClose={onClose} size="lg" footer={
    <button type="button" className={s.button} disabled={!order || chosen.length === 0}
      onClick={() => { if (order) onPick(order, order.items.filter(item => chosen.includes(item.id))); }}>{t("addItems")}</button>
  }>
    <Combobox label={t("order")} value={orderId} options={orders.map(row => ({id: row.id, name: row.number}))}
      loading={loading} onChange={id => { setOrderId(id); setChosen([]); }} />
    {error && <p role="alert" className={s.error}>{error}</p>}
    {order?.items.map(item => <div key={item.id} style={{ padding: "10px 0", borderBlockEnd: "1px solid var(--border)" }}>
      <label><input type="checkbox" checked={chosen.includes(item.id)}
        disabled={item.status === "closed_short" || Number(item.remaining) <= 0}
        onChange={event => setChosen(old => event.target.checked ? [...old, item.id] : old.filter(id => id !== item.id))}
      /> {t("orderLine", {order: order.number, line: item.line_no})} · {productName(item.product_type)}</label>
      <p className={s.muted} style={{ margin: "4px 0 0", paddingInlineStart: 24 }}>{t("itemQuantities", {ordered: fmt.quantity(item.ordered, item.unit), shipped: fmt.quantity(item.shipped, item.unit),
        planned: fmt.quantity(item.planned, item.unit), remaining: fmt.quantity(item.remaining, item.unit)})}</p>
    </div>)}
  </Dialog>;
}
