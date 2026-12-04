export type CurrencyCode = "LKR" | "USD";

export function suggestCurrency(timeZone: string): CurrencyCode {
  return timeZone === "Asia/Colombo" ? "LKR" : "USD";
}

export function currencyAfterTimezoneChange(
  timeZone: string,
  currency: CurrencyCode,
  currencyTouched: boolean,
): CurrencyCode {
  if (currencyTouched) {
    return currency;
  }
  return suggestCurrency(timeZone);
}

export function detectedTimeZone(): string {
  const resolved = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return resolved || "UTC";
}
