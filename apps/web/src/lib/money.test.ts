import { describe, expect, it } from "vitest";

import { formatAmount, parseMinorUnits } from "./money";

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

describe("parseMinorUnits", () => {
  it("reads whole minor units from a decimal string", () => {
    expect(parseMinorUnits("10.50")).toBe(1050);
    expect(parseMinorUnits("10.5")).toBe(1050);
    expect(parseMinorUnits("0")).toBe(0);
  });

  it("rejects values that are not a scale-2 decimal", () => {
    expect(parseMinorUnits("1.234")).toBeNull();
    expect(parseMinorUnits("10.5.0")).toBeNull();
  });
});
