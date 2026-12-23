import React from "react";
import { AppShell } from "@/components/shell/app-shell";
import { ConnectionsView } from "@/components/connections/connections-view";
import { ModulesConnectionsTabs } from "@/components/common/modules-connections-tabs";
import { ModuleKpiStrip } from "@/components/common/module-kpi-strip";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Connexions | Avenqo Enterprise AI",
  description: "Gestion unifiée des sources de données, importations de fichiers et synchronisation e-commerce Avenqo.",
};

export default function ConnectionsPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6">
        <ModulesConnectionsTabs active="connections" />
        <ModuleKpiStrip moduleName="connections" className="mb-2" />
      </div>
      <ConnectionsView />
    </AppShell>
  );
}
