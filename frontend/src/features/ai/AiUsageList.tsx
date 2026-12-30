"use client";
/**
 * AI-001c: the organization's AI usage ledger (spec §6), for holders of ai:usage:view. One row per summary request,
 * refusals included, newest first, one server page at a time. The cost is the confirmed one, or the provisional one
 * (marked) when the provider's token counts were not known.
 */
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { useFormatter } from "@/hooks/useFormatter";
import { Pagination } from "@/components/pagination/Pagination";
import s from "@/features/production-demands/demands.module.css";
import { getApiErrorMessage } from "@/lib/api-error-handler";
import { usageCode } from "@/lib/ai-usage-codes";
import { useListQuery, type Page } from "@/lib/pagination";
import { getAiUsage, type UsageRow } from "./api";
import { formatAmount } from "./amount";
import css from "./ai.module.css";

const NO_FILTERS = [] as const;

function codeCell(status: string) {
  const value = usageCode(status);
  return value ? <code dir="ltr" className={css.code}>{value}</code> : "—";
}

export function AiUsageList() {
  const t = useTranslations("ai.usage");
  const periods = useTranslations("dashboard.kit.past");
  const languages = useTranslations("ai.insights.languages");
  const messages = useTranslations("messages");
  const format = useFormatter();
  const locale = useLocale();
  const list = useListQuery(NO_FILTERS), query = list.apiQuery();
  const [data, setData] = useState<Page<UsageRow> | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    getAiUsage(query).then((d) => { if (live) setData(d); }).catch((e) => { if (live) setError(getApiErrorMessage(e, messages)); });
    return () => { live = false; };
  }, [query]); // eslint-disable-line react-hooks/exhaustive-deps

  const cost = (row: UsageRow) => {
    const value = row.cost_actual ?? row.cost_provisional;
    if (value === null) return t("noCost");
    const shown = formatAmount(value, locale);
    return row.cost_actual === null ? `${shown} (${t("provisional")})` : shown;
  };
  const known = (group: "statuses" | "reasons", code: string) => t.has(`${group}.${code}`) ? t(`${group}.${code}`) : code;

  return <PageFrame section="AI" title={t("title")} subtitle={t("subtitle")}>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {!data && !error && <p className={s.muted}>{messages("loading.default")}</p>}
    {data && data.items.length === 0 && <p className={s.muted}>{t("empty")}</p>}
    {data && data.items.length > 0 && <div className={s.tableWrap}>
      <table className={s.table}>
        <thead><tr>
          {(["date", "user", "status", "code", "reason", "period", "language", "cost"] as const).map((c) => <th key={c} scope="col">{t(`columns.${c}`)}</th>)}
        </tr></thead>
        <tbody>{data.items.map((row) => <tr key={row.id}>
          <td>{format.dateTime(row.created_at)}</td>
          <td>{row.user_name ?? "—"}</td>
          <td><span className={`${s.badge} ${row.status === "succeeded" ? s.green : ""}`}>{known("statuses", row.status)}</span></td>
          <td>{codeCell(row.status)}</td>
          <td>{row.reject_reason ? known("reasons", row.reject_reason) : "—"}</td>
          <td>{periods.has(row.period_key) ? periods(row.period_key) : row.period_key}</td>
          <td>{languages.has(row.language) ? languages(row.language) : row.language}</td>
          <td dir="ltr">{cost(row)}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {data && data.total > 0 && <Pagination page={data.page} pageSize={data.page_size} total={data.total} pages={data.pages}
      onPage={list.setPage} onPageSize={list.setPageSize} />}
  </PageFrame>;
}
