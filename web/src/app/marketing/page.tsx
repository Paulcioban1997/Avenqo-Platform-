import { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import { ModuleGuard } from "@/components/common/module-guard";
import { MarketingView } from "@/components/marketing/marketing-view";
import { ModuleKpiStrip } from "@/components/common/module-kpi-strip";

export const metadata: Metadata = {
  title: "Marketing & Croissance IA | AVENQO",
  description: "Génération de campagnes automatisées, segmentation prédictive et optimisation du ROI.",
};

export default function MarketingPage() {
  return (
    <AppShell>
      <ModuleGuard module="marketing" probe="/api/v1/ads/status">
        <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6">
          <ModuleKpiStrip moduleName="marketing" />
        </div>
        <MarketingView />
      </ModuleGuard>
    </AppShell>
  );
}
