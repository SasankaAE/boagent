import { describe, expect, it } from "vitest";

import { currencyAfterTimezoneChange, suggestCurrency } from "./currency";

describe("suggestCurrency", () => {
  it("suggests LKR only for Asia/Colombo", () => {
    expect(suggestCurrency("Asia/Colombo")).toBe("LKR");
    expect(suggestCurrency("America/New_York")).toBe("USD");
    expect(suggestCurrency("Asia/Kolkata")).toBe("USD");
  });

  it("keeps a currency the person already chose", () => {
    expect(currencyAfterTimezoneChange("America/New_York", "LKR", true)).toBe("LKR");
    expect(currencyAfterTimezoneChange("Asia/Colombo", "USD", false)).toBe("LKR");
  });
});
