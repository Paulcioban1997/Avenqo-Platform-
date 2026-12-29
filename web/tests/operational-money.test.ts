import { describe, expect, it } from "vitest";
import { formatOperationalAmount, formatOperationDate, formatReceiptMinor, normalizeOperationalCurrency, summarizeReceiptPayments } from "../src/lib/operational-money";

describe("operational amounts and timestamps", () => {
  it("keeps source currency, never substitutes CAD for missing or invalid currency", () => {
    expect(normalizeOperationalCurrency(undefined)).toBeNull();
    expect(normalizeOperationalCurrency("XXX")).toBeNull();
    expect(normalizeOperationalCurrency("zzz")).toBeNull();
    expect(normalizeOperationalCurrency(" try ")).toBe("TRY");
    expect(formatOperationalAmount(98500, "JPY", "ja")).toContain("JPY");
    expect(formatOperationalAmount(19.99, null, "fr")).toContain("Devise non confirmée");
    expect(formatOperationalAmount(19.99, null, "tr")).not.toContain("CAD");
    expect(formatOperationalAmount(19.99, "RON", "ro")).toContain("RON");
    expect(formatOperationalAmount(19.99, "TRY", "tr")).toContain("TRY");
  });
  it("formats existing receipt minor units according to their persistence contract", () => {
    for (const [minor, currency, locale, numeral] of [
      [1999, "CAD", "fr", "19,99"],
      [1999, "USD", "en", "19.99"],
      [1999, "EUR", "fr-FR", "19,99"],
      [9000, "JPY", "ja", "9,000"],
      [1999, "RON", "ro", "19,99"],
    ] as const) {
      expect(formatReceiptMinor(minor, currency, locale)).toContain(numeral);
      expect(formatReceiptMinor(minor, currency, locale)).toContain(currency);
    }
    expect(formatReceiptMinor(1999, "XXX", "fr")).toBe("Devise non confirmée");
  });
  it("requires reconciliation rather than summing different payment currencies", () => {
    const payment = (amount_minor: number, currency: string, payment_status = "received") => ({ amount_minor, currency, payment_status });
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(700, "CAD"), payment(300, "CAD")])).toEqual({ received: 1000, balance: 0 });
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(700, "CAD"), payment(30000, "JPY")])).toBeNull();
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(1000, "EUR")])).toBeNull();
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(300, "CAD"), payment(300, "USD", "pending")])).toEqual({ received: 300, balance: 700 });
  });
  it("uses location timezone for actual instants, including seasonal changes; never invents a zone", () => {
    expect(formatOperationDate("2026-01-15T15:00:00Z", "America/Toronto", "en")).toContain("10:00");
    expect(formatOperationDate("2026-07-15T15:00:00Z", "America/Toronto", "en")).toContain("11:00");
    expect(formatOperationDate("2026-01-15T15:00:00Z", "Asia/Tokyo", "en")).toContain("12:00");
    expect(formatOperationDate("2026-01-15T15:00:00Z", null, "en")).toContain("UTC");
    expect(formatOperationDate("2026-01-15T15:00:00Z", "Invalid/Zone", "en")).toContain("UTC");
    expect(formatOperationDate("2026-01-15T15:00:00", "Asia/Tokyo", "en")).toBe("2026-01-15T15:00:00");
  });
});
