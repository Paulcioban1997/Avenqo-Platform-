import Link from "next/link";
import { COMMERCIAL_PREVIEW, formatCommercialCapacity, type BillingInterval } from "@/lib/commercial-preview";
import { commercialModuleCount } from "@/lib/commercial-plan-copy";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";

export function PlanComparison({ locale, interval, country = "CA", currency = "CAD", canSignup = true }: { locale: string; interval: BillingInterval; country?: string; currency?: string; canSignup?: boolean }) {
  const { comparison: c, trial } = commercialBillingCopy(locale);
  const { base, professional, enterprise } = COMMERCIAL_PREVIEW;
  const num = (value: number) => new Intl.NumberFormat(locale).format(value);
  const size = (value: number) => formatCommercialCapacity(value, locale);
  const dbLabel = locale.startsWith("fr") ? "Base de données logique" : locale.startsWith("ro") ? "Bază de date logică" : locale.startsWith("tr") ? "Mantıksal veritabanı" : "Logical database";
  const columns = ["Base", "Professional", "Enterprise"];
  const rows = [
    [c.activeModules, commercialModuleCount(locale, base.modules), commercialModuleCount(locale, professional.modules), commercialModuleCount(locale, enterprise.modules)],
    [c.monthlyCredits, num(base.monthlyCredits), num(professional.monthlyCredits), num(enterprise.monthlyCredits)],
    [c.sites, num(base.sites), num(professional.sites), num(enterprise.sites)],
    [c.totalStorage, size(base.storageQuotaBytes), size(professional.storageQuotaBytes), size(enterprise.storageQuotaBytes)],
    [c.maxFile, size(base.maxFileBytes), size(professional.maxFileBytes), size(enterprise.maxFileBytes)],
    [dbLabel, size(base.logicalDatabaseBytes), size(professional.logicalDatabaseBytes), size(enterprise.logicalDatabaseBytes)],
    [c.dataImportFile, size(base.maxImportBytes), size(professional.maxImportBytes), size(enterprise.maxImportBytes)],
    [c.workspace, c.included, c.included, c.included],
    [c.assistant, c.included, c.included, c.included],
    [c.privacy, c.included, c.included, c.included],
    [c.reports, c.selected, c.selected, c.selected],
  ];

  const signup = `/signup?${new URLSearchParams({ plan: "enterprise", interval, lang: locale, country, currency }).toString()}`;
  return (
    <section className="commercial-comparison" style={{ marginTop: 40 }}>
      <h3 style={{ fontSize: 24, marginBottom: 16 }}>{c.heading}</h3>
      <div className="comparison-desktop" style={{ border: "1px solid var(--border)", borderRadius: 16 }}>
        <table style={{ width: "100%", borderCollapse: "collapse", textAlign: "start", tableLayout: "fixed" }}>
          <thead><tr>{[c.capacity, ...columns].map(label => <th key={label} scope="col" style={{ padding: 16, textAlign: "start" }}>{label}</th>)}</tr></thead>
          <tbody>{rows.map(([label, ...values]) => <tr key={label} style={{ borderTop: "1px solid var(--border)" }}><th scope="row" style={{ padding: 16, textAlign: "start", fontWeight: 500 }}>{label}</th>{values.map((value, i) => <td key={i} style={{ padding: 16, overflowWrap: "anywhere" }}>{value}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="comparison-mobile">
        {rows.map(([label, ...values]) => (
          <section className="comparison-row" key={label}>
            <h4>{label}</h4>
            <dl>{values.map((value, i) => <div key={columns[i]}><dt>{columns[i]}</dt><dd>{value}</dd></div>)}</dl>
          </section>
        ))}
      </div>
      {canSignup && <div style={{ marginTop: 16, padding: 16, border: "1px solid var(--border)", borderRadius: 12 }}>
        <Link href={signup} style={{ fontWeight: 700, color: "var(--blue)", textDecoration: "underline" }}>{trial}</Link>
      </div>}
      <style>{`
        .commercial-comparison .comparison-mobile { display: none; }
        @media (max-width: 760px) {
          .commercial-comparison .comparison-desktop { display: none; }
          .commercial-comparison .comparison-mobile { display: grid; gap: 12px; }
          .commercial-comparison .comparison-row { padding: 16px; border: 1px solid var(--border); border-radius: 12px; min-width: 0; }
          .commercial-comparison .comparison-row h4 { margin: 0 0 12px; font-size: 15px; }
          .commercial-comparison .comparison-row dl { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 0; }
          .commercial-comparison .comparison-row dt { font-weight: 700; font-size: 12px; overflow-wrap: anywhere; }
          .commercial-comparison .comparison-row dd { margin: 4px 0 0; font-size: 14px; overflow-wrap: anywhere; }
        }
      `}</style>
    </section>
  );
}
