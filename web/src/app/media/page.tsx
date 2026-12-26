import { AppShell } from "@/components/shell/app-shell";
import { MediaView } from "@/components/media/media-view";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Médias", "Media", {
    description: "Création et historique des contenus texte et campagnes à partir des données autorisées de votre entreprise.",
  });
}

export default function MediaPage() {
  return (
    <AppShell>
      <MediaView />
    </AppShell>
  );
}
