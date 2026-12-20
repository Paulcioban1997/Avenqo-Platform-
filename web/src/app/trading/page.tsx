import { AppShell } from "@/components/shell/app-shell";
import { TradingView } from "@/components/trading/trading-view";
import { localizedPageMetadata } from "@/lib/i18n/page-metadata";

export async function generateMetadata() {
  return localizedPageMetadata("Trading", "Trading", {
    description: "Cours crypto publics Binance et Coinbase. Aucun ordre et aucun conseil d'investissement.",
  });
}

export default function TradingPage() {
  return (
    <AppShell>
      <TradingView />
    </AppShell>
  );
}
