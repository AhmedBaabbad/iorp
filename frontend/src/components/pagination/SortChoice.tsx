"use client";
import { RecordCombobox } from "@/components/ui/RecordCombobox";

import { useTranslations } from "next-intl";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

import type { ListSort } from "@/lib/pagination";
import { sharedStyles } from "@/styles/shared-styles";

const KEY = "iorp.listSort:";

/**
 * The order of a list of records: the newest added first (the default) or the newest by the record's own date (an issue
 * date, a shipment date, ...). The choice is in the address with the page; this browser also remembers it for the list,
 * so the list opens the same way next time.
 */
export function SortChoice({ sort, onSort }: { sort: ListSort; onSort: (value: ListSort) => void }) {
  const t = useTranslations("common.listSort");
  const key = KEY + usePathname();
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    try { if (sort === "newest" && window.localStorage.getItem(key) === "date") onSort("date"); } catch { /* storage unavailable */ }
  }, [key, sort, onSort]);
  function choose(value: ListSort) {
    try { window.localStorage.setItem(key, value); } catch { /* storage unavailable */ }
    onSort(value);
  }
  return <label style={{ ...sharedStyles.field, flex: "0 1 220px" }}>
    <span style={sharedStyles.label}>{t("label")}</span>
    <RecordCombobox aria-label={t("label")} style={sharedStyles.input} value={sort} onChange={selectedValue => choose(selectedValue as ListSort)}>
      <option value="newest">{t("newest")}</option>
      <option value="date">{t("date")}</option>
    </RecordCombobox>
  </label>;
}
