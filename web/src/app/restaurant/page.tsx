import { AppShell } from "@/components/shell/app-shell";
import { RestaurantIntelligenceDashboard } from "@/components/pos/restaurant-intelligence-dashboard";
import { PosConnectionsPanel } from "@/components/pos/pos-connections-panel";

export default function RestaurantPosPage() {
  return (
    <AppShell>
      <div className="mx-auto max-w-[1440px] space-y-6 p-4 sm:p-6">
        <RestaurantIntelligenceDashboard />
        <PosConnectionsPanel />
      </div>
    </AppShell>
  );
}
