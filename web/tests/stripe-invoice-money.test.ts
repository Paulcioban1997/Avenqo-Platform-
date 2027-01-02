import { describe, expect, it } from "vitest";
import { formatStripeInvoiceAmount } from "../src/lib/billing/stripe-invoice-money";

describe("Stripe invoice amount formatting", () => {
  it.each([
    [6999, "CAD", "CAD 69.99"], [123456, "JPY", "JPY 123,456"],
    [123456, "MGA", "MGA 123,456"], [500, "ISK", "ISK 5"],
    [500, "UGX", "UGX 5"], [501, "UGX", "UGX 5.01"],
    [1045, "HUF", "HUF 10.45"], [1045, "TWD", "TWD 10.45"],
  ] as const)("formats %i %s without ISO unit confusion", (raw, currency, expected) => {
    expect(formatStripeInvoiceAmount(raw, currency, "en-US").replace(/\s/g, " ")).toBe(expected);
  });
  it("keeps the invoice currency when locale changes", () => {
    expect(formatStripeInvoiceAmount(251763, "TRY", "tr-TR")).toContain("2.517,63");
    expect(formatStripeInvoiceAmount(251763, "TRY", "ro-RO")).toContain("TRY");
  });
  it("refuses imprecise raw amounts", () => {
    expect(formatStripeInvoiceAmount(Number.MAX_SAFE_INTEGER + 1, "CAD", "en")).toBe("—");
  });
});
