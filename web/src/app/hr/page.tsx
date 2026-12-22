import { AppShell } from "@/components/shell/app-shell";
import { HRWorkspace } from "@/components/hr/hr-workspace";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Ressources Humaines", "Human resources", {
    description: "Organigramme, SOPs par industrie, compétences, gestion des congés et Voice Coach.",
    robots: { index: false, follow: false },
  });
}

export default function HRPage() {
  return (
    <AppShell>
      <HRWorkspace />
    </AppShell>
  );
}
