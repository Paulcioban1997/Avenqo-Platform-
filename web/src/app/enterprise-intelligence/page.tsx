import { Suspense } from "react";
import type { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import { EnterpriseIntelligenceView } from "@/components/enterprise-intelligence/enterprise-intelligence-view";

export const metadata: Metadata = {
  title: "Enterprise Intelligence | AVENQO",
  description: "Sector intelligence, forecasts, anomaly detection and AI recommendations from your authorised data.",
  robots: { index: false, follow: false },
};

export default function EnterpriseIntelligencePage() {
  return (
    <AppShell>
      <Suspense fallback={null}>
        <EnterpriseIntelligenceView />
      </Suspense>
    </AppShell>
  );
}
