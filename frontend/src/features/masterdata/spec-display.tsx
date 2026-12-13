"use client";
import { useLocale } from "next-intl";

import { useUnitLabel } from "@/components/UnitLabel";
import { formatSpecValue, specificationRows, type SpecDisplayProperty } from "@/lib/spec-value";

import { useProducts } from "./catalog";
import type { Product } from "./types";

type Spec = Record<string, unknown> | null | undefined;
export type SpecRow = ReturnType<typeof specificationRows>[number];

/** Every property of every product, the first product (by code) to define a key naming it. */
function catalogProperties(products: readonly Product[] | null): SpecDisplayProperty[] {
  const seen = new Map<string, SpecDisplayProperty>();
  for (const product of [...(products ?? [])].sort((a, b) => a.code.localeCompare(b.code)))
    for (const property of product.properties) if (!seen.has(property.key)) seen.set(property.key, property);
  return [...seen.values()];
}

/** A record's specification as people read it (MD-001): the record's own product template names each key, in its order,
 * with its choices' labels and its units in the screen's language; a key the product does not define is named by the
 * product catalogue; a key no product defines is shown as stored. The product catalogue is the only source of the names. */
export function useSpecDisplay() {
  const locale = useLocale();
  const products = useProducts();
  const unitLabel = useUnitLabel();
  const catalog = catalogProperties(products);
  function properties(productKey?: string | null): SpecDisplayProperty[] {
    const own = products?.find(p => p.key === productKey)?.properties ?? [];
    return [...own, ...catalog.filter(p => !own.some(o => o.key === p.key))];
  }
  const rows = (spec: Spec, productKey?: string | null): SpecRow[] =>
    specificationRows(spec, { properties: properties(productKey), locale, unitLabel });
  return {
    rows,
    /** The property of `key` as the product (else the catalogue) defines it, for a column heading. */
    property: (key: string, productKey?: string | null) => properties(productKey).find(p => p.key === key),
    /** «Thickness: 0.5 mm · Color: Black». */
    text: (spec: Spec, productKey?: string | null, separator = " · ") => rows(spec, productKey).map(r => r.text).join(separator),
    /** One value as shown in a column: its choice label and unit. */
    value: (spec: Spec, key: string, productKey?: string | null) => rows(spec ? { [key]: spec[key] } : null, productKey)[0]?.valueWithUnit ?? "",
    name: (property: SpecDisplayProperty) => (locale === "ar" ? property.name_ar : property.name_en) || property.name_en || property.name_ar || property.key,
    unitLabel,
    formatSpecValue,
  };
}

/** A specification as a list of «name: value unit» lines. */
export function SpecList({ productKey, spec, className, style }: { productKey?: string | null; spec: Spec; className?: string; style?: React.CSSProperties }) {
  const rows = useSpecDisplay().rows(spec, productKey);
  if (!rows.length) return null;
  return <ul style={style ?? { margin: "6px 0 0", paddingInlineStart: 18 }} className={className}>
    {rows.map(row => <li key={row.key}><strong>{row.name}</strong>: <bdi dir={row.range ? "ltr" : "auto"}>{row.valueWithUnit}</bdi></li>)}
  </ul>;
}

export type SpecColumnSource = { productKey?: string | null; spec: Spec };
/** Columns for a table of specifications, as the documents build them (core/interfaces/specification_columns.py): each
 * property of the rows' products, in template order, that a row has a value for; its heading is the template's name, with
 * the unit when every product measures it the same. A row's values outside its product's template go in `extra`. */
export function useSpecColumns(sources: readonly SpecColumnSource[]) {
  const locale = useLocale();
  const products = useProducts();
  const unitLabel = useUnitLabel();
  const own = (key?: string | null) => products?.find(p => p.key === key)?.properties ?? [];
  const order: string[] = [], defined = new Map<string, SpecDisplayProperty[]>();
  for (const source of sources) for (const property of own(source.productKey)) {
    if (!defined.has(property.key)) { order.push(property.key); defined.set(property.key, []); }
    defined.get(property.key)!.push(property);
  }
  const has = (value: unknown) => value !== undefined && value !== null && value !== "";
  const keys = order.filter(key => sources.some(s => has(s.spec?.[key]) && own(s.productKey).some(p => p.key === key)));
  const columns = keys.map(key => {
    const first = defined.get(key)![0], units = new Set(defined.get(key)!.map(p => p.unit ?? ""));
    const unit = units.size === 1 ? [...units][0] : "";
    const name = (locale === "ar" ? first.name_ar : first.name_en) || first.name_en || first.name_ar || key;
    return { key, header: unit ? `${name} (${unitLabel(unit)})` : name, sharedUnit: units.size === 1 };
  });
  function cells(source: SpecColumnSource) {
    const properties = own(source.productKey);
    return columns.map(column => {
      const property = properties.find(p => p.key === column.key);
      if (!property || !has(source.spec?.[column.key])) return "—";
      const row = specificationRows({ [column.key]: source.spec![column.key] }, { properties: [property], locale, unitLabel })[0];
      return column.sharedUnit ? row.value : row.valueWithUnit;
    });
  }
  /** The row's values its product's template does not define: named by the catalogue, else as stored. */
  function extra(source: SpecColumnSource): Record<string, unknown> | null {
    const known = new Set(own(source.productKey).map(p => p.key));
    const rest = Object.fromEntries(Object.entries(source.spec ?? {}).filter(([key, value]) => !known.has(key) && has(value)));
    return Object.keys(rest).length ? rest : null;
  }
  return { columns, cells, extra, hasExtra: sources.some(s => extra(s) !== null) };
}
