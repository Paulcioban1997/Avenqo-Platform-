import { Suspense } from "react";
import { AppShell } from "@/components/shell/app-shell";
import { EnterpriseIntelligenceView } from "@/components/enterprise-intelligence/enterprise-intelligence-view";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Mon activité", "My Business", {
    description: "Adaptive sector intelligence, operational KPIs, anomaly detection and AI recommendations tailored to your business and role.",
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
