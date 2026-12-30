// AI-001c: AI amounts (the cost cap, spent, reserved, a request's cost) are kept to six decimal places, and shown with
// all of them: the shared number formatter stops at three, which turned 0.000499 into 0 (Codex N-01 on PR #62).
// Trailing zeros are dropped. The UI language picks the separators; the digits stay Latin, as everywhere in IORP.
const DIGITS = 6;

export function formatAmount(value: string | number, locale: string): string {
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number)) return String(value);
  return new Intl.NumberFormat(locale, { numberingSystem: "latn", minimumFractionDigits: 0, maximumFractionDigits: DIGITS })
    .format(number);
}
