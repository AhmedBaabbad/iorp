"use client";
/** SAMPLES-002: a sample's final outcome and each item's own outcome, shown with what tells the items apart (5 mm, 12 mm…). */
import { useLocale, useTranslations } from "next-intl";

import { useUnitLabel } from "@/components/UnitLabel";
import { useEnumLabel } from "@/i18n/enum-helpers";
import { localName } from "@/lib/local-name";
import { specificationRows } from "@/lib/spec-value";
import { sampleFinalOutcomeColors, sampleItemOutcomeColors } from "@/styles/badge-colors";
import { sharedStyles } from "@/styles/shared-styles";
import type { SampleFinalOutcome, SampleItem, SampleItemOutcome } from "../types";

const MARKS: Record<SampleItemOutcome, string> = {
  pending: "⏳", accepted: "✓", rejected: "✗", needs_modification: "✎", revised: "↪", cancelled: "⛔",
};

/** A short name for each item of a sample: the specification value that differs between its items, else its product. */
export function useItemLabels() {
  const t = useTranslations("commercial.samples.items");
  const locale = useLocale() === "ar" ? "ar" : "en";
  const unitLabel = useUnitLabel();
  return (items: SampleItem[]) => {
    const rows = items.map(item => specificationRows(item.property_values ?? item.requested_spec_json,
      { properties: item.product_definition?.properties, locale, unitLabel }));
    const keys = rows.flatMap(r => r.map(row => row.key)).filter((key, index, all) => all.indexOf(key) === index);
    const differing = keys.find(key => new Set(rows.map(r => r.find(row => row.key === key)?.valueWithUnit ?? "")).size > 1);
    const products = new Set(items.map(item => item.product_type)).size > 1;
    const labels = items.map((item, index) => {
      const product = item.product_definition ? localName(item.product_definition, locale) : item.product_type;
      const spec = (differing ? rows[index].find(row => row.key === differing) : rows[index][0])?.valueWithUnit;
      return [products ? product : null, spec].filter(Boolean).join(" · ") || t("line", { line: item.line_no });
    });
    return new Map(items.map((item, index) => [item.id,
      labels.indexOf(labels[index]) !== labels.lastIndexOf(labels[index]) ? `${t("line", { line: item.line_no })} · ${labels[index]}` : labels[index]]));
  };
}

export function FinalOutcomeBadge({ outcome }: { outcome: SampleFinalOutcome }) {
  const label = useEnumLabel("commercial", "sampleFinalOutcome");
  return <span style={{ ...sharedStyles.badge, ...sampleFinalOutcomeColors[outcome] }}>{label(outcome)}</span>;
}

export function ItemOutcomeBadge({ outcome }: { outcome: SampleItemOutcome }) {
  const label = useEnumLabel("commercial", "sampleItemOutcome");
  return <span style={{ ...sharedStyles.badge, ...sampleItemOutcomeColors[outcome] }}>
    <span aria-hidden="true">{MARKS[outcome]} </span>{label(outcome)}
  </span>;
}

/** One small chip per item still in play (a modified item gives way to its modification). */
export function ItemOutcomeChips({ items }: { items: SampleItem[] }) {
  const labels = useItemLabels()(items);
  const outcome = useEnumLabel("commercial", "sampleItemOutcome");
  const shown = items.filter(item => item.outcome !== "revised");
  if (shown.length < 2) return null;
  return <span style={{ display: "inline-flex", flexWrap: "wrap", gap: 4 }}>
    {shown.map(item => <span key={item.id} title={outcome(item.outcome)}
      style={{ ...sharedStyles.badge, ...sampleItemOutcomeColors[item.outcome], fontSize: 12, padding: "2px 8px", position: "relative" }}>
      <span aria-hidden="true">{MARKS[item.outcome]} </span><bdi>{labels.get(item.id)}</bdi>
      <span style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clip: "rect(0 0 0 0)" }}> — {outcome(item.outcome)}</span>
    </span>)}
  </span>;
}

/** "Accepted: line 1 (5 mm) — Rejected: line 2 (12 mm)" under the final outcome. */
export function OutcomeSummary({ items }: { items: SampleItem[] }) {
  const t = useTranslations("commercial.samples.items");
  const separator = useLocale() === "ar" ? "، " : ", ";
  const labels = useItemLabels()(items);
  const groups = (["accepted", "rejected", "needs_modification", "pending"] as const)
    .map(outcome => [outcome, items.filter(item => item.outcome === outcome)] as const)
    .filter(([, found]) => found.length > 0);
  if (items.length < 2 || !groups.length) return null;
  return <p style={{ ...sharedStyles.meta, margin: "6px 0 0" }}>
    {groups.map(([outcome, found], index) => <span key={outcome}>{index > 0 ? " — " : ""}{t(`summary.${outcome}`)}: {
      found.map(item => t("lineWith", { line: item.line_no, label: labels.get(item.id) ?? "" })).join(separator)}</span>)}
  </p>;
}
