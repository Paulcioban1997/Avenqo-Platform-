import React from "react";
import { AppShell } from "@/components/shell/app-shell";
import { SettingsView } from "@/components/settings/settings-view";
import { LiveDataModeLink } from "@/components/dashboard/live-sector-settings";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Paramètres", "Settings", {
    description: "Configuration de l'organisation, gestion des droits et activation des modules Avenqo.",
  });
}

export default function SettingsPage() {
  return (
    <AppShell>
      <LiveDataModeLink placement="settings" />
      <SettingsView />
    </AppShell>
  );
}
