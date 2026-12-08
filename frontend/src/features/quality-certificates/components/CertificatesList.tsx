"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";

import { useCustomerNames } from "@/features/customers/use-customer-names";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { PageFrame } from "@/components/layout/page-frame";
import { Pagination } from "@/components/pagination/Pagination";
import { SortChoice } from "@/components/pagination/SortChoice";
import { usePagedFilters, type Page } from "@/lib/pagination";
import { usePermission } from "@/features/auth/permission-hooks";
import s from "@/features/production-demands/demands.module.css";
import { qualityErrorMessage } from "@/features/quality-checks/components/quality-errors";
import { useFormatter } from "@/hooks/useFormatter";
import { Q } from "@/lib/quality-permissions";
import { getCertificates, getQualitySettings, updateQualitySettings } from "../api";
import { CERTIFICATE_STATUSES, type CertificateListItem, type CertificateStatus, type QualitySettings } from "../types";
import { CertificateStatusBadge } from "./CertificateStatusBadge";

// "شهادات التحليل": certificates issued to customers for conforming batches, and drafts awaiting approval.
export function CertificatesList() {
  const t = useTranslations("quality.certificates");
  const errors = useTranslations("quality.errors");
  const messages = useTranslations("messages");
  const fmt = useFormatter();
  // Filters and page live in the address (ARCH-PAGE-001); the search waits for a short pause in typing.
  const paged = usePagedFilters({ status: "", search: "", quality_check_id: "" });
  const status = paged.filters.status as CertificateStatus | "";
  const [search, setSearch] = useState(paged.filters.search);
  useEffect(() => {
    if (search.trim() === paged.filters.search) return;
    const timer = setTimeout(() => paged.set("search", search.trim()), 350);
    return () => clearTimeout(timer);
  }, [search]); // eslint-disable-line react-hooks/exhaustive-deps
  const setStatus = (value: CertificateStatus | "") => paged.set("status", value);
  const [data, setData] = useState<Page<CertificateListItem> | null>(null);
  const customerName = useCustomerNames((data?.items ?? []).map(row => row.customer_id));
  const rows = data?.items ?? null;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const key = JSON.stringify(paged.query());
  const load = useCallback(async () => {
    setError(""); setLoading(true);
    try {
      const page = await getCertificates(paged.query());
      setData(page);
      // A filter left the page past the end: show the last page rather than an empty one.
      if (!page.items.length && page.total > 0 && paged.page > page.pages) paged.setPage(page.pages);
    } catch (e) { setError(qualityErrorMessage(e, errors)); }
    finally { setLoading(false); }
  }, [key, errors]); // eslint-disable-line react-hooks/exhaustive-deps -- paged changes every render; key is what matters
  useEffect(() => { void load(); }, [load]);

  return <PageFrame title={t("listTitle")} subtitle={t("subtitle")}>
    <section className={s.toolbar} aria-label={t("filtersAria")}>
      <SortChoice sort={paged.sort} onSort={paged.setSort} />
      <label className={s.field}>{t("search")}<input type="search" value={search} placeholder={t("searchPlaceholder")} onChange={e => setSearch(e.target.value)} /></label>
      <label className={s.field}>{t("fields.status")}
        <RecordCombobox aria-label={t("fields.status")} value={status} onChange={selectedValue => setStatus(selectedValue as CertificateStatus | "")}>
          <option value="">{t("allStatuses")}</option>
          {CERTIFICATE_STATUSES.map(v => <option key={v} value={v}>{t(`statuses.${v}`)}</option>)}
        </RecordCombobox>
      </label>
    </section>
    {error && <p role="alert" className={s.error}>{error}</p>}
    {!error && rows === null && <p className={s.muted}>{messages("loading.default")}</p>}
    {!error && rows?.length === 0 && <section className={s.panel}><h2 style={{ marginTop: 0 }}>{t("empty")}</h2><p className={s.muted} style={{ margin: 0 }}>{t("emptyHint")}</p></section>}
    {!error && rows && rows.length > 0 && <section className={s.panel}>
      <div className={s.tableWrap}><table className={s.table} aria-label={t("listTitle")}>
        <thead><tr>{["number", "status", "customer", "product", "batch", "quantity", "inspection", "issuedAt"].map(c => <th key={c}>{t(`fields.${c}`)}</th>)}</tr></thead>
        <tbody>{rows.map(r => <tr key={r.id}>
          <td><Link href={`/quality-certificates/${r.id}`}><bdi>{r.certificate_no ?? t("draftNumber")}</bdi></Link>
            {r.supersedes_no && <div className={s.muted}>{t("supersedes", { number: r.supersedes_no })}</div>}</td>
          <td><CertificateStatusBadge status={r.status} /></td>
          <td>{customerName(r.customer_id, r.customer_name)}</td><td>{r.product_description}</td><td><bdi>{r.batch_no}</bdi></td>
          <td><bdi>{fmt.quantity(r.quantity, r.unit_label)}</bdi></td>
          <td><Link href={`/quality-checks/${r.quality_check_id}`}><bdi>{r.inspection_code}</bdi></Link></td>
          <td>{r.issued_at ? `${fmt.date(r.issued_at)} — ${r.issued_by_name ?? ""}` : "—"}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
    {data && <Pagination page={data.page} pageSize={data.page_size} total={data.total} pages={data.pages} disabled={loading}
      onPage={paged.setPage} onPageSize={paged.setPageSize} />}
    <NumberingSettings />
  </PageFrame>;
}

// Certificate numbering: the prefix and the last number used, to continue from paper certificates (never backwards).
function NumberingSettings() {
  const t = useTranslations("quality.certificates.settings");
  const errors = useTranslations("quality.errors");
  const canEdit = usePermission(Q.SETTINGS_UPDATE);
  const [settings, setSettings] = useState<QualitySettings | null>(null);
  const [draft, setDraft] = useState<QualitySettings | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    getQualitySettings().then(v => { setSettings(v); setDraft(v); }).catch(() => setSettings(null));
  }, []);
  if (!settings || !draft) return null;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setMessage("");
    try { const saved = await updateQualitySettings(draft!); setSettings(saved); setDraft(saved); setMessage(t("saved")); }
    catch (e) { setMessage(qualityErrorMessage(e, errors)); } finally { setBusy(false); }
  }
  const next = `${settings.coa_prefix}${String(settings.coa_last_number + 1).padStart(4, "0")}`;
  return <form className={s.panel} onSubmit={save} aria-label={t("title")}>
    <h2 style={{ marginTop: 0 }}>{t("title")}</h2>
    <p className={s.muted}>{t("next", { number: next })}</p>
    {canEdit && <>
      <div className={s.grid}>
        <label className={s.field}>{t("prefix")}<input dir="ltr" required maxLength={20} pattern="[A-Za-z0-9_\-/]+" value={draft.coa_prefix}
          onChange={e => setDraft({ ...draft, coa_prefix: e.target.value })} /></label>
        <label className={s.field}>{t("lastNumber")}<input type="number" min={settings.coa_last_number} value={draft.coa_last_number}
          onChange={e => setDraft({ ...draft, coa_last_number: Number(e.target.value) })} /></label>
      </div>
      <p className={s.muted}>{t("hint")}</p>
      <button type="submit" className={s.button} disabled={busy}>{t("save")}</button>
      {message && <span role="status" className={s.muted} style={{ marginInlineStart: 10 }}>{message}</span>}
    </>}
  </form>;
}
