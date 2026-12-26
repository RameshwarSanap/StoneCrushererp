import { describe, expect, it } from "vitest";
import { formatDateIN, formatINR, formatQuantity } from "@/utils/format";

describe("Indian formatting helpers", () => {
  it("formats INR with en-IN lakh/crore grouping", () => {
    expect(formatINR("125000.5")).toContain("1,25,000.50");
    expect(formatINR(500)).toContain("₹");
    expect(formatINR("not-a-number")).toBe("₹0.00");
  });

  it("formats industrial quantities accurately", () => {
    expect(formatQuantity("120.5", "MT")).toBe("120.500 MT");
    expect(formatQuantity(50, "L", 2)).toBe("50.00 L");
    expect(formatQuantity("invalid", "MT")).toBe("0 MT");
  });

  it("formats dates in Asia/Kolkata locale", () => {
    expect(formatDateIN("2026-12-26T00:00:00Z")).toContain("2026");
    expect(formatDateIN("invalid-date")).toBe("—");
  });
});
