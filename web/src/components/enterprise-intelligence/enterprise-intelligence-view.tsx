"use client";

import { useCallback, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  Boxes,
  Compass,
  LayoutDashboard,
  Lightbulb,
  MessageSquare,
  Package,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ShoppingCart,
  Sparkles,
  TrendingUp,
  Users,
} from "lucide-react";
import { anomalyCounts } from "@/lib/enterprise-intelligence/model";
import type { ForecastHorizon } from "@/lib/enterprise-intelligence/types";
import { useEiCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text, officialSpaceLabel } from "@/lib/i18n/global-v3-copy";
import { useEnterpriseIntelligenceData } from "@/lib/enterprise-intelligence/use-enterprise-intelligence-data";
import { RetailIntelligenceView } from "@/components/retail/retail-intelligence-view";
import { EiPlate, EiRoot, EiSegmented } from "./cosmic-primitives";
import { EiAssistantPanel } from "./assistant-panel";
import { ForecastSection } from "./ei-forecast-section";
import { AnomaliesSection, RecommendationsSection } from "./ei-lists-section";
import { OverviewSection } from "./ei-overview-section";
import { SectorSection } from "./ei-sector-section";

export type EiTab =
  | "overview"
  | "sales"
  | "products"
  | "customers"
  | "inventory"
  | "sector"
  | "forecasts"
  | "anomalies"
  | "recommendations";

const TABS: EiTab[] = [
  "overview",
  "sales",
  "products",
  "customers",
  "inventory",
  "sector",
  "forecasts",
  "anomalies",
  "recommendations",
];

export function parseEiTab(value: string | null | undefined): EiTab {
  return TABS.includes(value as EiTab) ? (value as EiTab) : "overview";
}

export function EnterpriseIntelligenceView() {
  const { c, shared } = useEiCopy();
  const { locale } = useLocale();
  const enterpriseTitle = officialSpaceLabel(locale, "enterprise");
  const predictiveTitle = officialSpaceLabel(locale, "predictive");
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = parseEiTab(searchParams?.get("tab"));
  const [horizon, setHorizon] = useState<ForecastHorizon>("30d");
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [desktopAssistantOpen, setDesktopAssistantOpen] = useState(true);
  const data = useEnterpriseIntelligenceData(horizon, { includeBreakdown: true });

  const selectTab = useCallback(
    (next: EiTab) => {
      const params = new URLSearchParams(searchParams?.toString() ?? "");
      if (next === "overview") params.delete("tab");
      else params.set("tab", next);
      const query = params.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  const alertCount = data.inventory.state === "ready" ? anomalyCounts(data.inventory.data?.anomalies ?? []).total : null;
  const recommendationCount = data.recommendations.state === "ready" ? (data.recommendations.data?.recommendations.length ?? 0) : null;

  return (
    <EiRoot data-testid="enterprise-intelligence">
      <div className="ei-layout" data-assistant={desktopAssistantOpen ? "true" : "false"}>
        <div className="ei-main">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
            <div className="flex min-w-0 flex-1 basis-80 items-start gap-3.5">
              <EiPlate icon={Sparkles} tone="blue" />
              <div className="min-w-0">
                <h1 className="m-0 text-2xl font-extrabold leading-tight tracking-tight sm:text-[1.7rem]" style={{ color: "var(--ei-text)" }}>
                  {enterpriseTitle}
                </h1>
                <p className="m-0 mt-1 max-w-3xl text-sm ei-muted" style={{ lineHeight: 1.5 }}>
                  {c.subtitle}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="ei-btn hidden xl:inline-flex"
                onClick={() => setDesktopAssistantOpen((v) => !v)}
                aria-expanded={desktopAssistantOpen}
                data-testid="ei-assistant-toggle"
              >
                {desktopAssistantOpen ? <PanelRightClose className="h-4 w-4" aria-hidden="true" /> : <PanelRightOpen className="h-4 w-4" aria-hidden="true" />}
                {desktopAssistantOpen
                  ? globalV3Text(locale, "Masquer l'assistant", "Hide assistant")
                  : globalV3Text(locale, "Avenqo IA", "Avenqo AI")}
              </button>
              <button type="button" className="ei-btn" onClick={data.reload} disabled={data.refreshing} aria-busy={data.refreshing}>
                <RefreshCw className={`h-4 w-4 ${data.refreshing ? "animate-spin" : ""}`} aria-hidden="true" />
                {shared.refresh}
              </button>
            </div>
          </div>

          <EiSegmented
            idPrefix="ei-tab"
            ariaLabel={enterpriseTitle}
            value={tab}
            onChange={selectTab}
            items={[
              { id: "overview", label: shared.overview, icon: LayoutDashboard },
              { id: "sales", label: globalV3Text(locale, "Ventes & commandes", "Sales & orders"), icon: ShoppingCart },
              { id: "products", label: globalV3Text(locale, "Produits", "Products"), icon: Package },
              { id: "customers", label: globalV3Text(locale, "Clients", "Customers"), icon: Users },
              { id: "inventory", label: globalV3Text(locale, "Inventaire", "Inventory"), icon: Boxes },
              { id: "forecasts", label: predictiveTitle, icon: TrendingUp },
              { id: "anomalies", label: shared.anomalies, icon: AlertTriangle, count: alertCount },
              { id: "recommendations", label: shared.recommendations, icon: Lightbulb, count: recommendationCount },
              { id: "sector", label: c.tabSector, icon: Compass },
            ]}
          />

          <div role="tabpanel" id="ei-tab-panel" aria-labelledby={`ei-tab-${tab}`} tabIndex={-1} className="flex flex-col gap-4" data-testid={`ei-panel-${tab}`}>
            {tab === "overview" ? <OverviewSection data={data} horizon={horizon} onHorizon={setHorizon} /> : null}
            {tab === "sales" ? <RetailIntelligenceView defaultTab="sales" /> : null}
            {tab === "products" ? <RetailIntelligenceView defaultTab="products" /> : null}
            {tab === "customers" ? <RetailIntelligenceView defaultTab="customers" /> : null}
            {tab === "inventory" ? <RetailIntelligenceView defaultTab="inventory" /> : null}
            {tab === "sector" ? <SectorSection data={data} /> : null}
            {tab === "forecasts" ? <ForecastSection data={data} horizon={horizon} onHorizon={setHorizon} full /> : null}
            {tab === "anomalies" ? <AnomaliesSection data={data} full /> : null}
            {tab === "recommendations" ? <RecommendationsSection data={data} full /> : null}
          </div>
        </div>

        {desktopAssistantOpen ? (
          <div className="hidden xl:block">
            <EiAssistantPanel pageContext="/enterprise-intelligence" onClose={() => setDesktopAssistantOpen(false)} />
          </div>
        ) : null}
      </div>

      <div className="xl:hidden">
        {assistantOpen ? (
          <div className="ei-assistant-sheet">
            <EiAssistantPanel pageContext="/enterprise-intelligence" onClose={() => setAssistantOpen(false)} />
          </div>
        ) : (
          <button type="button" className="ei-btn ei-fab" data-variant="primary" onClick={() => setAssistantOpen(true)} style={{ minHeight: "2.75rem" }}>
            <MessageSquare className="h-4 w-4" aria-hidden="true" />
            {c.openAssistant}
          </button>
        )}
      </div>
    </EiRoot>
  );
}
