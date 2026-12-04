import { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";

export const metadata: Metadata = {
  title: "Comptabilité & Finance IA | AVENQO",
  description: "Gestion financière consolidée, grand livre, flux de trésorerie et détection d'anomalies IA.",
};

export default function AccountingPage() {
  return (
    <AppShell>
      <IntelligenceWorkspace accounting />
    </AppShell>
  );
}
