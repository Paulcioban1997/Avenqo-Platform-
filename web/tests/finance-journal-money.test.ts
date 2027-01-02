import { describe, expect, it } from "vitest";
import { formatJournalMinor } from "../src/lib/finance-journal-money";
import { FINANCE_JOURNAL_COPY } from "../src/lib/i18n/finance-journal-copy";
import { FINANCE_CASH_COPY } from "../src/lib/i18n/finance-cash-copy";
import { getAccountingUiCopy } from "../src/lib/i18n/accounting-ui-copy";

describe("persistent finance journal display", () => {
  it("preserves minor units beyond IEEE-754 precision", () => {
    expect(formatJournalMinor("9007199254740993123", "CAD", "en-CA", 2)).toBe("CAD\u00a090,071,992,547,409,931.23");
  });
  it("keeps the sign of amounts smaller than one major unit", () => {
    expect(formatJournalMinor("-1", "EUR", "fr-FR", 2)).toContain("-0,01");
  });
  it("uses zero and three decimal currency units", () => {
    expect(formatJournalMinor("127", "JPY", "en-US", 0)).toBe("JPY\u00a0127");
    expect(formatJournalMinor("1001", "KWD", "en-US", 3)).toBe("KWD\u00a01.001");
  });
  it("uses the persisted ISO exponent rather than Intl defaults", () => {
    expect(formatJournalMinor("1001", "IQD", "en-US", 3)).toContain("1.001");
    expect(formatJournalMinor("1001", "AFN", "en-US", 2)).toContain("10.01");
    expect(() => formatJournalMinor("1001", "CAD", "en-US", -1)).toThrow();
  });
  it("rejects ambiguous minor amounts", () => {
    expect(() => formatJournalMinor("1.23", "CAD", "en-CA", 2)).toThrow();
    expect(() => formatJournalMinor("1e4", "CAD", "en-CA", 2)).toThrow();
  });
  it("defines all 44 journal locale entries and uses the translated sales tab", () => {
    expect(Object.keys(FINANCE_JOURNAL_COPY)).toHaveLength(44);
    for (const [locale, copy] of Object.entries(FINANCE_JOURNAL_COPY)) {
      expect(copy).toHaveLength(15);
      expect(copy.every(word => word.trim().length > 0)).toBe(true);
      expect(getAccountingUiCopy(locale).tabRecords).toBe(copy[10]);
    }
    expect(getAccountingUiCopy("tr").tabRecords).not.toBe("Ventes et reçus");
    expect(getAccountingUiCopy("ro").tabRecords).not.toBe("Ventes et reçus");
    expect(Object.keys(FINANCE_CASH_COPY).sort()).toEqual(Object.keys(FINANCE_JOURNAL_COPY).sort());
    for (const copy of Object.values(FINANCE_CASH_COPY)) {
      expect(copy).toHaveLength(11);
      expect(copy.every(word=>word.trim().length>0)).toBe(true);
    }
  });
});
