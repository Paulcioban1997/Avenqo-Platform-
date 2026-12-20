import { Suspense } from "react";
import { AppShell } from "@/components/shell/app-shell";
import { EnterpriseIntelligenceView } from "@/components/enterprise-intelligence/enterprise-intelligence-view";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Intelligence d'entreprise", "Enterprise Intelligence", {
    description: "Sector intelligence, forecasts, anomaly detection and AI recommendations from your authorised data.",
    robots: { index: false, follow: false },
  });
}

export default function EnterpriseIntelligencePage() {
  return (
    <AppShell>
      <Suspense fallback={null}>
        <EnterpriseIntelligenceView />
      </Suspense>
    </AppShell>
  );
}
