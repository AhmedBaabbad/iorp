export type CoreWeightUnit = "g" | "kg";

/** Convert the decimal as entered without floating-point rounding. */
export function coreWeightInKg(input: string, unit: CoreWeightUnit): string | null | undefined {
  const value = input.trim();
  if (!value) return null;
  if (!/^\d+(?:\.\d+)?$/.test(value)) return undefined;
  let [whole, fraction = ""] = value.split(".");
  if (unit === "g") {
    whole = whole.padStart(4, "0");
    fraction = whole.slice(-3) + fraction;
    whole = whole.slice(0, -3);
  }
  whole = whole.replace(/^0+(?=\d)/, "");
  fraction = fraction.replace(/0+$/, "");
  if (whole.length > 6 || fraction.length > 4) return undefined;
  return fraction ? `${whole}.${fraction}` : whole;
}
