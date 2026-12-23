import { AppShell } from "@/components/shell/app-shell";
import { HRWorkspace } from "@/components/hr/hr-workspace";
import { ModuleKpiStrip } from "@/components/common/module-kpi-strip";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Ressources Humaines", "Human resources", {
    description: "Équipe, SOPs par industrie, compétences, gestion des congés et Voice Coach.",
    robots: { index: false, follow: false },
  });
}

export default function HRPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6">
        <ModuleKpiStrip moduleName="hr" />
      </div>
      <HRWorkspace />
    </AppShell>
  );
}
