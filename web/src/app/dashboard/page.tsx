import { AppShell } from "@/components/shell/app-shell";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Tableau de bord", "Dashboard", {
    description: "Vue d'ensemble opérationnelle, métriques de performance en temps réel et synthèses IA multi-agents.",
  });
}

export default function DashboardPage() {
  return (
    <AppShell>
      <IntelligenceWorkspace />
    </AppShell>
  );
}
