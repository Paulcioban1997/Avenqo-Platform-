import React from "react";
import { AppShell } from "@/components/shell/app-shell";
import { ContractsView } from "@/components/settings/contracts-view";
import { ModuleKpiStrip } from "@/components/common/module-kpi-strip";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Documents Juridiques & Contrats | Avenqo Enterprise AI",
  description: "Consultation, signature électronique et gestion des contrats d'entreprise (NDA, abonnement, licence, DPA).",
};

export default function ContractsPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6">
        <ModuleKpiStrip moduleName="contracts" />
      </div>
      <ContractsView />
    </AppShell>
  );
}

