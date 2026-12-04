import { describe, expect, it } from "vitest";

import { formatAmount } from "./money";

describe("formatAmount", () => {
  it("formats LKR and USD with two fraction digits", () => {
    expect(formatAmount(100_000, "LKR")).toBe("LKR 1,000.00");
    expect(formatAmount(1_000, "USD")).toBe("USD 10.00");
  });

  it("keeps a leading minus for a negative amount", () => {
    expect(formatAmount(-150, "USD")).toBe("-USD 1.50");
  });

  it("rejects a non-integer amount", () => {
    expect(() => formatAmount(1.5, "USD")).toThrow(/integer/);
  });
});
