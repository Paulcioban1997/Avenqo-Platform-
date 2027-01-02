import { FinanceJournalLink } from "@/components/accounting/finance-journal-view";
import { AppShell } from "@/components/shell/app-shell";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Comptabilité", "Accounting", {
    description: "Gestion financière consolidée, grand livre, flux de trésorerie et détection d'anomalies IA.",
  });
}

export default function AccountingPage() {
  return (
    <AppShell>
      <div className="px-4 pt-4 md:px-6"><FinanceJournalLink/></div>
      <IntelligenceWorkspace accounting />
    </AppShell>
  );
}

