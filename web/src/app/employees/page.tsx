import { AppShell } from "@/components/shell/app-shell";
import { TeamWorkspace } from "@/components/workspace/team-workspace";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Équipe & Responsabilités", "Team & Responsibilities", {
    robots: { index: false, follow: false },
  });
}

export default function EmployeesPage() {
  return (
    <AppShell>
      <TeamWorkspace />
    </AppShell>
  );
}
