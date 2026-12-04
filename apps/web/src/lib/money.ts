const scales: Record<string, number> = { LKR: 2, USD: 2 };

export function parseMinorUnits(value: string): number | null {
  const match = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(value.trim());
  if (match === null) {
    return null;
  }
  const whole = Number(match[1]);
  const fraction = Number((match[2] ?? "").padEnd(2, "0"));
  if (!Number.isInteger(whole) || !Number.isInteger(fraction)) {
    return null;
  }
  return whole * 100 + fraction;
}

export function formatSavingsRate(basisPoints: number): string {
  if (!Number.isInteger(basisPoints)) {
    throw new Error("savings rate must be an integer number of basis points");
  }
  const sign = basisPoints < 0 ? "-" : "";
  const absolute = Math.abs(basisPoints);
  const whole = Math.trunc(absolute / 100);
  const tenth = Math.trunc((absolute % 100) / 10);
  return `${sign}${whole}.${tenth}%`;
}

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
