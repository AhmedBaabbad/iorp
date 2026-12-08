"use client";
import { useLocale, useTranslations } from "next-intl";
import { Combobox } from "@/components/ui/Combobox";
import type { DemandStatus } from "./api";
import { ALL_STATUSES, isAll, isDefault, toggle } from "./status-visibility";

export function StatusVisibilityPicker({ value, defaults, onChange }: { value: DemandStatus[]; defaults: DemandStatus[]; onChange: (next: DemandStatus[]) => void }) {
  const t = useTranslations("production.demands");
  const locale = useLocale();
  const options = [
    ...ALL_STATUSES.map(id => ({id, name: t(`statuses.${id}`), disabled: value.length === 1 && value.includes(id)})),
    {id: "all", name: t("statusVisibility.showAll"), disabled: isAll(value)},
    {id: "reset", name: t("statusVisibility.reset"), disabled: isDefault(value, defaults)},
  ];
  const displayValue = isAll(value) ? t("all") : new Intl.ListFormat(locale).format(value.map(id => t(`statuses.${id}`)));
  return <Combobox label={t("statusVisibility.label")} selection={value} displayValue={displayValue} clearable={false}
    options={options} onChange={id => {
      if (id === "all") onChange([...ALL_STATUSES]);
      else if (id === "reset") onChange([...defaults]);
      else onChange(toggle(value, id as DemandStatus));
    }} />;
}
