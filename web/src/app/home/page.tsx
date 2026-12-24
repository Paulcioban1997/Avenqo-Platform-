import { AppShell } from "@/components/shell/app-shell";
import { WorkspaceHomeView } from "@/components/home/workspace-home-view";

export default function HomeWorkspacePage() {
  return (
    <AppShell>
      <WorkspaceHomeView />
    </AppShell>
  );
}
