"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Notice, SummaryCards, StatusBadge, buttonClass } from "@/components/ui/RecordLayout";
import { useFormatter } from "@/hooks/useFormatter";
import { useUnitLabel } from "@/components/UnitLabel";
import { WEIGHT_UNITS } from "@/lib/units";
import type { OrderResult, WeightLoss } from "../types";
import { CoreWeightDialog } from "./CoreWeightDialog";
import css from "./weight-loss.module.css";

function WeightBreakdown({ loss }: { loss: WeightLoss }) {
  const t = useTranslations("production.results.weightLoss");
  const rtl = useLocale() === "ar";
  const fmt = useFormatter();
  const hatchId = useId();
  const clipId = useId();
  const bar = useRef<SVGSVGElement>(null);
  const [width, setWidth] = useState(400);
  useEffect(() => {
    const element = bar.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(entry.contentRect.width);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const planned = Number(loss.planned_weight_kg);
  const used = Number(loss.good_weight_kg) + Number(loss.scrap_weight_kg) + Number(loss.waste_weight_kg);
  const total = Math.max(planned, used);
  const over = loss.excess_weight_kg == null ? loss.exceeds_planned_weight : Number(loss.excess_weight_kg) > 0;
  const planX = over ? width * planned / total : width;
  const labelX = Math.max(54, Math.min(width - 54, rtl ? width - planX : planX));
  const slices = [
    { key: "good", value: Number(loss.good_weight_kg), color: css.good },
    { key: "scrap", value: Number(loss.scrap_weight_kg), color: css.scrap },
    { key: "waste", value: Number(loss.waste_weight_kg), color: css.waste },
    { key: "remaining", value: Number(loss.remaining_weight_kg), color: css.remaining },
  ] as const;
  // Save 4px for tiny nonzero segments, then divide the remaining pixels proportionally.
  const nonzero = slices.filter(slice => slice.value > 0);
  const minimum = Math.min(4, width / nonzero.length);
  const flexiblePixels = width - minimum * nonzero.length;
  const flexibleSize = (value: number) => Math.max(0, value / total * width - minimum);
  const flexibleTotal = nonzero.reduce((sum, slice) => sum + flexibleSize(slice.value), 0);
  let start = 0;
  const rectangles = nonzero.map(slice => {
    const size = minimum + (flexibleTotal ? flexibleSize(slice.value) / flexibleTotal * flexiblePixels : 0);
    const x = start;
    start += size;
    return <rect key={slice.key} data-segment={slice.key} x={x} y={24} width={size} height={28} className={slice.color} />;
  });
  const kg = (value: number | string) => fmt.quantity(value, "kg");
  const cards = [
    ...slices.slice(0, over ? 3 : 4).map(slice => ({
      ...slice,
      percent: slice.key === "waste" ? loss.waste_pct : (slice.value / planned * 100).toFixed(2),
    })),
    ...(over ? [{ key: "excess" as const, value: Number(loss.excess_weight_kg ?? used - planned),
      color: css.hatchedSwatch, percent: loss.excess_pct }] : []),
  ];

  return <>
    <svg ref={bar} className={css.bar} role="img" aria-label={t("bar", {
      planned: kg(planned), used: kg(used), excess: kg(loss.excess_weight_kg ?? Math.max(0, used - planned)),
    })} viewBox={`0 0 ${width} 54`} preserveAspectRatio="none">
      <defs>
        <pattern id={hatchId} patternUnits="userSpaceOnUse" width={7} height={7}>
          <path d="M-1 1L1 -1M0 7L7 0M6 8L8 6" className={css.hatchLine} />
        </pattern>
        <clipPath id={clipId}><rect y={24} width={width} height={28} rx={14} /></clipPath>
      </defs>
      <g transform={rtl ? `translate(${width} 0) scale(-1 1)` : undefined}>
        <g clipPath={`url(#${clipId})`}>
          {rectangles}
          {over && <rect x={planX} y={24} width={width - planX} height={28} fill={`url(#${hatchId})`} />}
        </g>
        <rect x={0.5} y={24.5} width={width - 1} height={27} rx={13.5} className={css.barOutline} />
        <line x1={Math.min(planX, width - 1)} x2={Math.min(planX, width - 1)} y1={20} y2={52} className={css.planLine} />
      </g>
      <text x={labelX} y={15} textAnchor="middle" className={css.planLabel}>{t("planMarker", { kg: kg(planned) })}</text>
    </svg>
    <ul className={css.legend} aria-label={t("legend")}>
      {cards.map(card => <li key={card.key}>
        <div className={css.legendLabel}><svg aria-hidden="true" viewBox="0 0 12 12" className={css.swatch}>
          <rect width={12} height={12} rx={3} className={card.color} fill={card.key === "excess" ? `url(#${hatchId})` : undefined} />
        </svg>{t(card.key)}</div>
        <strong><bdi>{kg(card.value)}</bdi></strong>
        <span className={css.legendPercent}><bdi>{card.percent == null ? "—" : `${card.percent}%`}</bdi></span>
        {card.key === "excess" && <small className={css.legendHint}>{t("excessHint")}</small>}
      </li>)}
    </ul>
  </>;
}

export function WeightLossPanel({ loss, orderId, editable, onSaved }: {
  loss: WeightLoss; orderId: string; editable?: boolean; onSaved: (result: OrderResult) => void;
}) {
  const titleId = useId();
  const t = useTranslations("production.results.weightLoss");
  const fmt = useFormatter();
  const unit = useUnitLabel();
  const [editing, setEditing] = useState(false);
  const coreItems = loss.items.filter(item => item.unit !== "t" && !WEIGHT_UNITS.includes(item.unit));
  const editButton = editable && coreItems.length > 0 &&
    <button type="button" className={buttonClass()} onClick={() => setEditing(true)}>{t("editCore")}</button>;
  const kg = (value: string | null) => <bdi>{value === null ? "—" : fmt.quantity(value, "kg")}</bdi>;
  const rollWeight = (value: string | null) => {
    const places = value?.split(".")[1]?.replace(/0+$/, "").length ?? 0;
    return places > 3 ? <bdi>{fmt.decimal(value, places)} {unit("kg")}</bdi> : kg(value);
  };
  const percent = (value: string | null) => <bdi>{value === null ? "—" : `${value}%`}</bdi>;
  const planned = Number(loss.planned_weight_kg);
  const hasBar = planned > 0 && loss.good_weight_kg !== null && loss.scrap_weight_kg !== null;

  return <section className={css.panel} aria-labelledby={titleId}>
    <div className={css.heading}><h3 id={titleId}>{t("title")}</h3>{!loss.core_missing && editButton}</div>
    <SummaryCards items={[
      { key: "planned", label: t("plannedWeight"), value: kg(loss.planned_weight_kg) },
      { key: "scrap", label: t("scrapWeight"), value: kg(loss.scrap_weight_kg) },
      { key: "waste", label: t("wasteWeight"), value: kg(loss.waste_weight_kg) },
      { key: "wastePct", label: t("wastePct"), value: percent(loss.waste_pct) },
      { key: "totalLossPct", label: t("totalLossPct"), value: percent(loss.total_loss_pct) },
    ]} />
    {hasBar ? <WeightBreakdown loss={loss} /> : <Notice tone="warning">{t("unavailable")}</Notice>}
    {loss.missing_items.map(item => <Notice key={item.id} tone="warning">
      {loss.items.some(line => line.id === item.id && line.gross_unit_weight_kg != null && line.net_unit_weight_kg === null)
        ? `${t("itemNumber", { line: item.line_no })}. ${t("invalidCore")}`
        : t("missingItem", { line: item.line_no })}
    </Notice>)}
    {loss.waste_unconverted_count > 0 && <Notice tone="warning">{t("unconvertedWaste", { count: loss.waste_unconverted_count })}</Notice>}
    {loss.core_missing && <Notice>{t("coreMissing")} {editButton}</Notice>}
    {loss.items.length > 0 && <div className={css.tableWrap}>
      <table className={css.table} role="table" aria-label={t("items")}>
        <thead role="rowgroup"><tr role="row">{["item", "plannedQuantity", "grossRollWeight", "core", "netRollWeight", "plannedWeight", "scrapWeight"].map(key => <th key={key} scope="col" role="columnheader">{t(key)}</th>)}</tr></thead>
        <tbody role="rowgroup">{loss.items.map(item => <tr key={item.id} role="row">
          <th scope="row" role="rowheader">{t("itemNumber", { line: item.line_no })}</th>
          <td role="cell" data-label={t("plannedQuantity")}><bdi>{fmt.quantity(item.planned_quantity, item.unit)}</bdi></td>
          <td role="cell" data-label={t("grossRollWeight")}>{rollWeight(item.gross_unit_weight_kg === undefined ? item.unit_weight_kg : item.gross_unit_weight_kg)}</td>
          <td role="cell" data-label={t("core")}><span>{rollWeight(item.core_weight_kg ?? null)}
            {item.core_source === "default" && <small className={css.coreBadge}><StatusBadge tone="neutral">{t("defaultCore")}</StatusBadge></small>}</span></td>
          <td role="cell" data-label={t("netRollWeight")}>{rollWeight(item.net_unit_weight_kg ?? null)}</td>
          <td role="cell" data-label={t("plannedWeight")}>{kg(item.planned_weight_kg)}</td>
          <td role="cell" data-label={t("scrapWeight")}>{kg(item.scrap_weight_kg)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {editing && <CoreWeightDialog items={coreItems} orderId={orderId} defaultCore={loss.default_core_weight_kg}
      onClose={() => setEditing(false)} onSaved={onSaved} />}
  </section>;
}
