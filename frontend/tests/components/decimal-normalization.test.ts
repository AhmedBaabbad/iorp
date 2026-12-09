import { describe, expect, it } from "vitest";
import { normalizeDecimals, trimDecimal } from "@/lib/api-client";

describe("numbers are shown as entered", () => {
  it("trims trailing zeros of a plain decimal only", () => {
    expect(trimDecimal("5.000")).toBe("5");
    expect(trimDecimal("120.50")).toBe("120.5");
    expect(trimDecimal("0.350")).toBe("0.35");
    expect(trimDecimal("5.25")).toBe("5.25");
    expect(trimDecimal("50")).toBe("50");
  });

  it("touches numeric fields and leaves codes, references and text as typed", () => {
    const data = normalizeDecimals({
      quantity: "50.000", width_mm: "5.000", unit_price: "100.00", gate_weight_kg: "1200.500",
      lines: [{ allocated_quantity: "10.000", thickness_mm: "0.350" }],
      spec_json: { width: "5.000" },
      shipment_no: "10.100", customer_reference: "12.50", phone: "0500.000", notes: "1.50", name: "2.0",
    });
    expect(data).toEqual({
      quantity: "50", width_mm: "5", unit_price: "100", gate_weight_kg: "1200.5",
      lines: [{ allocated_quantity: "10", thickness_mm: "0.35" }],
      spec_json: { width: "5" },
      shipment_no: "10.100", customer_reference: "12.50", phone: "0500.000", notes: "1.50", name: "2.0",
    });
  });
});
