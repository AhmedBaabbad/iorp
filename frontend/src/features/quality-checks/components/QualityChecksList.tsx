"use client";
import {RecordCombobox} from "@/components/ui/RecordCombobox";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { Pagination } from "@/components/pagination/Pagination";
import { SortChoice } from "@/components/pagination/SortChoice";
import { usePagedFilters, type Page } from "@/lib/pagination";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { useFormatter } from "@/hooks/useFormatter";
import { Q } from "@/lib/quality-permissions";
import { DefectChips } from "@/features/quality-defects/components/DefectChips";
import { DEFECT_CATEGORIES } from "@/features/quality-defects/types";
import { useClassificationChoices } from "@/features/masterdata";
import { getQualityChecks } from "../api/quality-checks-api";
import { CHECK_RESULTS, CHECK_STATUSES, CHECK_TYPES, type QualityCheckListFilters, type QualityCheckListItem } from "../types";
import { QualityCheckResultBadge } from "./QualityCheckResultBadge";
import { QualityCheckStatusBadge } from "./QualityCheckStatusBadge";
import { qualityErrorMessage } from "./quality-errors";

type Filters = Required<{ [K in keyof QualityCheckListFilters]: string }>;
const EMPTY: Filters = { production_order_id: "", check_type: "", status: "", result: "", date_from: "", date_to: "", search: "", defect_category: "" };


// "فحوصات الجودة": inspections of production lots and samples, newest first.
export function QualityChecksList() {
  const t = useTranslations("quality.qualityChecks");
  const errors = useTranslations("quality.errors");
  const enums = useTranslations("enums.qualityCheck");
  const defectChoices = useClassificationChoices("defect_category", DEFECT_CATEGORIES, "qualityDefect", "defectCategory");
  const common = useTranslations("common");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  const canCreate = usePermission(Q.CHECKS_CREATE);
  // Filters and page live in the address (ARCH-PAGE-001); ?order= is the older link from an order's page.
  const paged = usePagedFilters(EMPTY, { order: "production_order_id" });
  const filters = paged.filters;
  const [data, setData] = useState<Page<QualityCheckListItem> | null>(null);
  const checks = data?.items ?? null;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const key = JSON.stringify(paged.query());
  const load = useCallback(async () => {
    setError(""); setLoading(true);
    try {
      const page = await getQualityChecks(paged.query());
      setData(page);
      // A filter left the page past the end: show the last page rather than an empty one.
      if (!page.items.length && page.total > 0 && paged.page > page.pages) paged.setPage(page.pages);
    } catch (e) { setError(qualityErrorMessage(e, errors)); }
    finally { setLoading(false); }
  }, [key, errors]); // eslint-disable-line react-hooks/exhaustive-deps -- paged changes every render; key is what matters
  useEffect(() => { void load(); }, [load]);

  const set = (field: keyof Filters & string, value: string) => paged.set(field, value);
  const newHref = filters.production_order_id ? `/quality-checks/new?order=${filters.production_order_id}` : "/quality-checks/new";

  return <PageFrame title={t("listTitle")} subtitle={t("subtitle")}
    action={canCreate ? <Link href={newHref} className={`${s.button} ${s.primary}`}>{t("newButton")}</Link> : undefined}>
    <section className={s.toolbar} aria-label={t("filtersAria")}>
      <SortChoice sort={paged.sort} onSort={paged.setSort} />
      <label className={s.field}>{t("filters.search")}
        <input type="search" value={filters.search} placeholder={t("filters.searchPlaceholder")} onChange={e => set("search", e.target.value)} />
      </label>
      <label className={s.field}>{t("fields.status")}
        <RecordCombobox aria-label={t("fields.status")} value={filters.status} onChange={selectedValue => set("status", selectedValue)}>
          <option value="">{t("filters.allStatuses")}</option>
          {CHECK_STATUSES.map(v => <option key={v} value={v}>{enums(`status.${v}`)}</option>)}
        </RecordCombobox>
      </label>
      <label className={s.field}>{t("fields.checkType")}
        <RecordCombobox aria-label={t("fields.checkType")} value={filters.check_type} onChange={selectedValue => set("check_type", selectedValue)}>
          <option value="">{t("filters.allTypes")}</option>
          {CHECK_TYPES.map(v => <option key={v} value={v}>{enums(`checkType.${v}`)}</option>)}
        </RecordCombobox>
      </label>
      <label className={s.field}>{t("fields.result")}
        <RecordCombobox aria-label={t("fields.result")} value={filters.result} onChange={selectedValue => set("result", selectedValue)}>
          <option value="">{t("filters.allResults")}</option>
          {CHECK_RESULTS.map(v => <option key={v} value={v}>{enums(`result.${v}`)}</option>)}
        </RecordCombobox>
      </label>
      <label className={s.field}>{t("filters.defectType")}
        <RecordCombobox aria-label={t("filters.defectType")} value={filters.defect_category} onChange={e => set("defect_category", e)}>
          <option value="">{t("filters.allDefectTypes")}</option>
          {defectChoices.map(c => <option key={c.key} value={c.key}>{c.label}</option>)}
        </RecordCombobox>
      </label>
      <label className={s.field}>{t("filters.dateFrom")}<input type="date" value={filters.date_from} onChange={e => set("date_from", e.target.value)} /></label>
      <label className={s.field}>{t("filters.dateTo")}<input type="date" value={filters.date_to} min={filters.date_from || undefined} onChange={e => set("date_to", e.target.value)} /></label>
      <button type="button" className={s.button} onClick={() => paged.clear()}>{t("filters.clear")}</button>
    </section>
    {filters.production_order_id && checks?.[0]?.order_number && <p className={s.muted}>{t("filters.forOrder", { number: checks[0].order_number })}</p>}
    {error && <div className={s.actions}><p role="alert" className={s.error}>{error}</p>
      <button type="button" className={s.button} onClick={() => void load()}>{common("actions.retry")}</button></div>}
    {!error && checks === null && <p className={s.muted}>{messages("loading.default")}</p>}
    {!error && checks?.length === 0 && <section className={s.panel}><h2 style={{ marginTop: 0 }}>{t("empty")}</h2><p className={s.muted} style={{ margin: 0 }}>{t("createFirst")}</p></section>}
    {!error && checks && checks.length > 0 && <section className={s.panel}>
      <div className={s.tableWrap}><table className={s.table} aria-label={t("listAria")}>
        <thead><tr>
          {["inspectionCode", "checkDate", "checkType", "subject", "line", "qtyInspected", "qtyAccepted", "qtyRejected", "status", "result", "defects", "inspector"].map(c => <th key={c}>{t(`fields.${c}`)}</th>)}
        </tr></thead>
        <tbody>{checks.map(c => <tr key={c.id}>
          <td><Link href={`/quality-checks/${c.id}`}><bdi>{c.inspection_code}</bdi></Link></td>
          <td>{fmt.dateTime(c.check_datetime)}</td>
          <td>{enums(`checkType.${c.check_type}`)}</td>
          <td>{c.order_number ? <Link href={`/production-orders/${c.production_order_id}`}><bdi>{c.order_number}</bdi></Link> : c.sample_code ? <bdi>{c.sample_code}</bdi> : "—"}</td>
          <td>{c.item_line_no ?? "—"}</td>
          <td><bdi>{fmt.quantity(c.qty_inspected, c.unit ?? "")}</bdi></td>
          <td><bdi>{c.status === "closed" ? fmt.quantity(c.qty_accepted, c.unit ?? "") : "—"}</bdi></td>
          <td><bdi>{c.status === "closed" ? fmt.quantity(c.qty_rejected, c.unit ?? "") : "—"}</bdi></td>
          <td><QualityCheckStatusBadge status={c.status} /></td>
          <td><QualityCheckResultBadge result={c.result} /></td>
          <td><DefectChips defects={c.defects ?? []} severity={c.severity} /></td>
          <td>{c.checked_by_name ?? "—"}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
    {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} pages={data.pages} disabled={loading}
      onPage={paged.setPage} onPageSize={paged.setPageSize} />}
  </PageFrame>;
}
