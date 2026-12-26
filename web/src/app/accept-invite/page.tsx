import { Suspense } from "react";
import { JoinWorkspaceView } from "@/components/auth/join-workspace-view";

export default function AcceptInvitePage() {
  return (
    <Suspense fallback={null}>
      <JoinWorkspaceView />
    </Suspense>
  );
}
