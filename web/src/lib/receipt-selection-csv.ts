/** Export only the displayed, authorized selection; protect spreadsheet consumers from formulas. */
type ReceiptCsvRow = {
  invoice_number: string; occurred_at?: string | null; customer_name?: string | null; source_provider: string;
  channel: string; currency: string; subtotal_minor: number; tax_total_minor: number;
  total_minor: number; refunded_minor: number; status: string;
};

function textCell(value: string): string {
  const safe = /^[\s\uFEFF]*[=+\-@]/.test(value) || /^[\t\r\n]/.test(value) ? "'" + value : value;
  return '"' + safe.replace(/"/g, '""') + '"';
}

function moneyCell(value: number): string {
  return Number.isSafeInteger(value) ? String(value) : "";
}

export function serializeReceiptSelection(rows: readonly ReceiptCsvRow[]): string {
  const header = "invoice_number,date,customer,channel,currency,subtotal_minor,tax_minor,total_minor,refunded_minor,status";
  const lines = rows.map(s => [
    textCell(s.invoice_number), textCell(s.occurred_at?.slice(0, 10) ?? ""),
    textCell(s.customer_name || s.source_provider), textCell(s.channel), textCell(s.currency),
    moneyCell(s.subtotal_minor), moneyCell(s.tax_total_minor), moneyCell(s.total_minor),
    moneyCell(s.refunded_minor), textCell(s.status),
  ].join(","));
  return [header, ...lines].join("\r\n");
}

