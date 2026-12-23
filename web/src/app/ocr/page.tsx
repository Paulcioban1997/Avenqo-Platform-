import { AppShell } from "@/components/shell/app-shell";
import { DocumentWorkspace } from "@/components/workspace/document-workspace";
import { ModuleKpiStrip } from "@/components/common/module-kpi-strip";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "OCR AI | Avenqo",
  description: "Téléversement sécurisé et extraction réelle de documents d'entreprise.",
};

export default function OcrPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 pt-4 sm:px-6">
        <ModuleKpiStrip moduleName="ocr" />
      </div>
      <DocumentWorkspace kind="ocr" titleFr="OCR AI" titleEn="OCR AI" />
    </AppShell>
  );
}
