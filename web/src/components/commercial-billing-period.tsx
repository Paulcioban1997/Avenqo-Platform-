"use client";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import type { BillingInterval } from "@/lib/commercial-preview";

export function CommercialBillingPeriod({ locale, interval, onChange }: {
  locale: string;
  interval: BillingInterval;
  onChange: (value: BillingInterval) => void;
}) {
  const copy = commercialBillingCopy(locale);
  return (
    <div dir="ltr" style={{ display: "flex", justifyContent: "flex-end", marginBottom: 24 }}>
      <div role="group" aria-label={copy.period} dir="ltr" style={{ display: "inline-flex", padding: 4, gap: 4, border: "1px solid #52617d", background: "#111a2e", borderRadius: 999, maxWidth: "100%" }}>
        {(["month", "year"] as const).map(value => (
          <button key={value} type="button" aria-pressed={interval === value} onClick={() => onChange(value)}
            style={{ border: 0, borderRadius: 999, padding: "9px 14px", fontWeight: 700, cursor: "pointer", background: interval === value ? "#087cf0" : "transparent", color: interval === value ? "#fff" : "#cad5e6", minWidth: 0 }}>
            {value === "month" ? copy.monthly : copy.annual}
          </button>
        ))}
      </div>
    </div>
  );
}
