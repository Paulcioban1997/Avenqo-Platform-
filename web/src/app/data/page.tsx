import { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import { DocumentStorageCenter } from "@/components/documents/document-storage-center";

export const metadata: Metadata = {
  title: "Documents & Données | AVENQO",
  description: "Centre unifié Documents & Données Avenqo : coffre documentaire, jeux de données importés, nettoyage et qualité.",
};

export default function DataPage() {
  return (
    <AppShell>
      <DocumentStorageCenter initialTab="dataset" />
    </AppShell>
  );
}
