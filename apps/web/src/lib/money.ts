const scales: Record<string, number> = { LKR: 2, USD: 2 };

export function formatAmount(amountMinor: number, currency: string): string {
  if (!Number.isInteger(amountMinor)) {
    throw new Error("amount must be an integer minor-unit value");
  }
  const digits = scales[currency];
  if (digits === undefined) {
    throw new Error(`unsupported currency: ${currency}`);
  }
  const sign = amountMinor < 0 ? "-" : "";
  const absolute = Math.abs(amountMinor);
  const factor = 10 ** digits;
  const whole = Math.trunc(absolute / factor);
  const fraction = absolute % factor;
  const grouped = whole.toLocaleString("en-US");
  return `${sign}${currency} ${grouped}.${fraction.toString().padStart(digits, "0")}`;
}
