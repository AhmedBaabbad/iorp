"use client";
import { useSpecDisplay } from "@/features/masterdata/spec-display";
import { useCustomerNames } from "@/features/customers/use-customer-names";
import {useUnitLabel} from "@/components/UnitLabel";
import type { ReactNode } from "react";
import { useTranslations } from "next-intl";
import s from "./demands.module.css";

// The specification columns the server sorts lines by, in order.
export const SORT_COLUMNS = ["width_mm", "color", "thickness_mm", "roll_weight_kg"] as const;
type SortColumn = typeof SORT_COLUMNS[number];
const ALIASES: Record<string, string[]> = { width_mm: ["width_mm", "width"], color: ["color", "colour"], thickness_mm: ["thickness_mm", "thickness", "thickness_micron"], roll_weight_kg: ["roll_weight_kg", "weight_kg", "weight"] };

export type ArrangedAllocation = { key: string; customer_id?: string | null; customer_name: string | null; demand_number: string; demand_item_line_no: number; allocated_quantity: string; status?: string; addedAfterStart?: boolean;
  /** A completed item: the text shown beside its green check ("Completed on …"). */
  completed?: string };
export type ArrangedLine = { key: string; line_no: number; target_spec_json: Record<string, unknown> | null; planned_quantity: string; unit: string; allocations: ArrangedAllocation[] };

function columnKey(spec: Record<string, unknown> | null, column: SortColumn) {
  return ALIASES[column].find(key => spec?.[key] !== undefined && spec?.[key] !== null && spec?.[key] !== "");
}
function otherSpec(spec: Record<string, unknown> | null) {
  const known = new Set(Object.values(ALIASES).flat());
  const rest = Object.fromEntries(Object.entries(spec ?? {}).filter(([key]) => !known.has(key)));
  return Object.keys(rest).length ? rest : null;
}

// One row per specification line (width -> color -> thickness -> weight), then the demands feeding it.
export function ArrangementTable({ lines, quantityCell, actionsCell, caption }: {
  lines: ArrangedLine[]; caption?: string;
  quantityCell?: (a: ArrangedAllocation, line: ArrangedLine) => ReactNode; actionsCell?: (a: ArrangedAllocation, line: ArrangedLine) => ReactNode;
}) {
  const customerName = useCustomerNames(lines.flatMap(line => line.allocations.map(row => row.customer_id)));
  const unitText = useUnitLabel();
  const t = useTranslations("production.allocation");
  const p = useTranslations("production.planning");
  const d = useTranslations("production.demands");
  const spec = useSpecDisplay();
  const columns = 6 + (actionsCell ? 1 : 0);
  // A heading is the product catalogue's name for the column's property (master data); the usual words until one defines it.
  const heading = (c: SortColumn) => { const found = ALIASES[c].map(key => spec.property(key)).find(Boolean); return found ? spec.name(found) : p(`specColumns.${c}`); };
  const cell = (line: ArrangedLine, c: SortColumn) => { const key = columnKey(line.target_spec_json, c); return key ? spec.value(line.target_spec_json, key) : "—"; };
  return <div className={s.tableWrap}><table className={s.table} aria-label={caption ?? t("arrangement")}>
    <thead><tr><th>{t("lineNo")}</th>{SORT_COLUMNS.map(c => <th key={c}>{heading(c)}</th>)}<th>{t("lineQuantity")}</th>{actionsCell && <th />}</tr></thead>
    {lines.map(line => <tbody key={line.key} className={s.lineGroup}>
      <tr className={s.lineRow}>
        <th scope="row">{line.line_no}</th>
        {SORT_COLUMNS.map(c => <td key={c}><bdi>{cell(line, c)}</bdi></td>)}
        <td><strong>{line.planned_quantity} {unitText(line.unit)}</strong></td>{actionsCell && <td />}
      </tr>
      {otherSpec(line.target_spec_json) && <tr><td /><td colSpan={columns - 1} className={s.muted}>{spec.text(otherSpec(line.target_spec_json))}</td></tr>}
      {line.allocations.map(a => <tr key={a.key} className={a.status === "released" ? s.releasedRow : undefined}>
        <td />
        <td colSpan={4}>{a.completed && <span className={s.doneMark} role="img" aria-label={a.completed} title={a.completed}>✓</span>}
          {customerName(a.customer_id, a.customer_name)} · {a.demand_number} · {d("lineNo")} {a.demand_item_line_no}
          {a.completed && <span className={s.muted}> · {a.completed}</span>}
          {a.addedAfterStart && <> <span className={s.badge} title={t("addedAfterStartHint")}>{t("addedAfterStart")}</span></>}</td>
        <td>{quantityCell ? quantityCell(a, line) : `${a.allocated_quantity} ${unitText(line.unit)}`}</td>
        {actionsCell && <td>{actionsCell(a, line)}</td>}
      </tr>)}
    </tbody>)}
  </table></div>;
}
