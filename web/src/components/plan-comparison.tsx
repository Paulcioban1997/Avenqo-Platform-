import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";

export function PlanComparison({ locale }: { locale: string }) {
  const fr = locale.startsWith("fr");
  const { base, professional } = COMMERCIAL_PREVIEW;
  const num = (value: number) => new Intl.NumberFormat(locale).format(value);
  const custom = fr ? "Personnalisé" : "Custom";
  const rows = [
    [fr ? "Modules actifs (par entreprise)" : "Active modules (per company)", base.modules, professional.modules, fr ? "Sans plafond" : "Unlimited"],
    [fr ? "Utilisateurs inclus" : "Included users", base.maxUsers, professional.maxUsers, custom],
    [fr ? "Crédits IA / mois" : "AI credits / month", num(base.monthlyCredits), num(professional.monthlyCredits), custom],
    [fr ? "Emplacements professionnels" : "Business locations", base.sites, professional.sites, custom],
    [fr ? "Stockage" : "Storage", fr ? base.storageLabelFr : base.storageLabelEn, fr ? professional.storageLabelFr : professional.storageLabelEn, fr ? "Sur devis, jusqu’à 100 To" : "Quoted, up to 100 TB"],
  ];
  return (
    <section style={{ marginTop: 40 }}>
      <h3 style={{ fontSize: 24, marginBottom: 16 }}>{fr ? "Comparer les forfaits" : "Compare plans"}</h3>
      <div style={{ overflowX: "auto", border: "1px solid var(--border)", borderRadius: 16 }}>
        <table style={{ width: "100%", minWidth: 580, borderCollapse: "collapse", textAlign: "start" }}>
          <thead><tr>{[fr ? "Capacité" : "Capacity", "Base", "Professional", "Enterprise"].map(label => <th key={label} scope="col" style={{ padding: 16, textAlign: "start" }}>{label}</th>)}</tr></thead>
          <tbody>{rows.map(([label, ...values]) => <tr key={label} style={{ borderTop: "1px solid var(--border)" }}><th scope="row" style={{ padding: 16, textAlign: "start", fontWeight: 500 }}>{label}</th>{values.map((value, i) => <td key={i} style={{ padding: 16 }}>{value}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <p style={{ marginTop: 16, color: "var(--muted)" }}>{fr ? "La sécurité, la confidentialité et la gestion des accès sont communes à tous les forfaits. Les fonctions métier dépendent des modules activés et des permissions. Les limites sont identiques en mensuel et en annuel. Options supplémentaires uniquement lorsqu’elles sont disponibles et souscrites." : "Security, privacy, and access management apply to every plan. Business features depend on activated modules and permissions. Monthly and annual plans have the same limits. Add-ons apply only when available and subscribed."}</p>
    </section>
  );
}
