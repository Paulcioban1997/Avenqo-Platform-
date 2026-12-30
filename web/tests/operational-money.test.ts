import { describe, expect, it } from "vitest";
import {
  formatOperationalAmount,
  formatOperationDate,
  formatReceiptMinor,
  normalizeOperationalCurrency,
  summarizeReceiptPayments,
} from "../src/lib/operational-money";

describe("operational amounts and timestamps", () => {
  it("formats confirmed international currencies unambiguously without noisy technical tags", () => {
    expect(normalizeOperationalCurrency(undefined)).toBeNull();
    expect(normalizeOperationalCurrency("XXX")).toBeNull();
    expect(normalizeOperationalCurrency("zzz")).toBeNull();
    expect(normalizeOperationalCurrency(" try ")).toBe("TRY");

    const norm = (s: string) => s.replace(/[\u00a0\u202f]/g, " ");
    expect(norm(formatOperationalAmount(2297200.86, "CAD", "fr"))).toBe("2 297 200,86 $ CA");
    expect(norm(formatOperationalAmount(2297200.86, "USD", "fr"))).toBe("2 297 200,86 $ US");
    expect(norm(formatOperationalAmount(2297200.86, "EUR", "fr"))).toBe("2 297 200,86 €");
    expect(norm(formatOperationalAmount(2297200.86, "RON", "ro"))).toContain("lei");
    expect(norm(formatOperationalAmount(2297200.86, "TRY", "tr"))).toContain("₺");
    expect(formatOperationalAmount(2297201, "JPY", "ja")).toBe("¥2,297,201");

    // When currency is unknown, show clean number ONLY — never "Devise non confirmée", never invent CAD/$
    const unknown = formatOperationalAmount(19.99, null, "fr");
    expect(unknown).not.toContain("Devise non confirmée");
    expect(unknown).not.toContain("CAD");
    expect(unknown).not.toContain("$");
    expect(norm(unknown)).toBe("19,99");
  });

  it("formats existing receipt minor units according to their persistence contract", () => {
    expect(formatReceiptMinor(1999, "CAD", "fr").replace(/[\u00a0\u202f]/g, " ")).toBe("19,99 $ CA");
    expect(formatReceiptMinor(1999, "USD", "en")).toBe("US$19.99");
    expect(formatReceiptMinor(1999, "EUR", "fr-FR").replace(/[\u00a0\u202f]/g, " ")).toBe("19,99 €");
    expect(formatReceiptMinor(9000, "JPY", "ja")).toBe("¥9,000");
    expect(formatReceiptMinor(1999, "RON", "ro")).toContain("lei");
    expect(formatReceiptMinor(1999, "XXX", "fr")).toBe("—");
  });

  it("requires conversion rather than summing different payment currencies", () => {
    const payment = (amount_minor: number, currency: string, payment_status = "received") => ({
      amount_minor,
      currency,
      payment_status,
    });
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(700, "CAD"), payment(300, "CAD")])).toEqual({
      received: 1000,
      balance: 0,
    });
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(700, "CAD"), payment(30000, "JPY")])).toBeNull();
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(1000, "EUR")])).toBeNull();
    expect(summarizeReceiptPayments(1000, 0, "CAD", [payment(300, "CAD"), payment(300, "USD", "pending")])).toEqual({
      received: 300,
      balance: 700,
    });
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
