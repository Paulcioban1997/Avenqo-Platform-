import { Metadata } from "next";
import { AppShell } from "@/components/shell/app-shell";
import { CreditUsageView } from "@/components/billing/credit-usage-view";

export const metadata: Metadata = {
  title: "Utilisation des crédits IA | AVENQO",
  description: "Consommation des crédits IA par entreprise, employé, module et période.",
};

export default function CreditUsagePage() {
  return (
    <AppShell>
      <CreditUsageView />
    </AppShell>
  );
}
