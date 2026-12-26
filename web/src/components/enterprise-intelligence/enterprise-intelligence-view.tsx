"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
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
  SlidersHorizontal,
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
import { apiFetch } from "@/lib/api-request";
import { RetailIntelligenceView, type RetailSubTab } from "@/components/retail/retail-intelligence-view";
import { EiPlate, EiRoot, EiSegmented } from "./cosmic-primitives";
import { EiAssistantPanel } from "./assistant-panel";
import { ForecastSection } from "./ei-forecast-section";
import { AnomaliesSection, RecommendationsSection } from "./ei-lists-section";
import { OverviewSection } from "./ei-overview-section";
import { SectorSection } from "./ei-sector-section";
import {
  MyBusinessSectorTab,
  sectorIcon,
  type MyBusinessTabDef,
  type MyBusinessWorkspacePayload,
} from "./my-business-sector-tab";
import { MyBusinessSectorConfigModal } from "./my-business-sector-config-modal";

export type EiTab =
  | "overview"
  | "sales"
  | "products"
  | "customers"
  | "inventory"
  | "sector"
  | "forecasts"
  | "anomalies"
  | "recommendations"
  | string;

const FALLBACK_TABS: EiTab[] = [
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

export function parseEiTab(value: string | null | undefined, allowedIds?: string[]): EiTab {
  if (!value) return "overview";
  const pool = allowedIds && allowedIds.length > 0 ? allowedIds : FALLBACK_TABS;
  return pool.includes(value) ? value : pool[0] || "overview";
}

function isValidWorkspacePayload(data: unknown): data is MyBusinessWorkspacePayload {
  if (!data || typeof data !== "object") return false;
  const candidate = data as Partial<MyBusinessWorkspacePayload>;
  return Array.isArray(candidate.tabs) && candidate.tabs.length > 0 && Boolean(candidate.role_lens);
}

export function EnterpriseIntelligenceView() {
  const { c, shared } = useEiCopy();
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const enterpriseTitle = officialSpaceLabel(locale, "enterprise");
  const predictiveTitle = officialSpaceLabel(locale, "predictive");
  const searchParams = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const [horizon, setHorizon] = useState<ForecastHorizon>("30d");
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [desktopAssistantOpen, setDesktopAssistantOpen] = useState(true);
  const [configOpen, setConfigOpen] = useState(false);
  const [workspace, setWorkspace] = useState<MyBusinessWorkspacePayload | null>(null);
  const data = useEnterpriseIntelligenceData(horizon, { includeBreakdown: true });

  const loadWorkspace = useCallback(async () => {
    try {
      const res = await apiFetch("/api/v1/my-business/workspace");
      if (!res.ok) return;
      const body = await res.json();
      if (isValidWorkspacePayload(body)) {
        setWorkspace(body);
      }
    } catch {
      // Fallback cleanly to default tabs when endpoint is unavailable (e.g. unit test mocks)
    }
  }, []);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const alertCount = data.inventory.state === "ready" ? anomalyCounts(data.inventory.data?.anomalies ?? []).total : null;
  const recommendationCount = data.recommendations.state === "ready" ? (data.recommendations.data?.recommendations.length ?? 0) : null;

  const navItems = useMemo(() => {
    if (workspace) {
      return workspace.tabs.map((t) => ({
        id: t.id,
        label: isFr ? t.label_fr : t.label_en,
        icon: sectorIcon(t.icon),
        count: t.kind === "alerts_proactive" ? (workspace.proactive_items?.length || alertCount) : undefined,
      }));
    }
    return [
      { id: "overview", label: shared.overview, icon: LayoutDashboard },
      { id: "sales", label: globalV3Text(locale, "Ventes & commandes", "Sales & orders"), icon: ShoppingCart },
      { id: "products", label: globalV3Text(locale, "Produits", "Products"), icon: Package },
      { id: "customers", label: globalV3Text(locale, "Clients", "Customers"), icon: Users },
      { id: "inventory", label: globalV3Text(locale, "Inventaire", "Inventory"), icon: Boxes },
      { id: "forecasts", label: predictiveTitle, icon: TrendingUp },
      { id: "anomalies", label: shared.anomalies, icon: AlertTriangle, count: alertCount },
      { id: "recommendations", label: shared.recommendations, icon: Lightbulb, count: recommendationCount },
      { id: "sector", label: c.tabSector, icon: Compass },
    ];
  }, [workspace, isFr, shared, locale, predictiveTitle, alertCount, recommendationCount, c.tabSector]);

  const allowedIds = useMemo(() => navItems.map((item) => item.id), [navItems]);
  const tab = parseEiTab(searchParams?.get("tab"), allowedIds);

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

  const activeTabDef: MyBusinessTabDef | null = workspace
    ? workspace.tabs.find((t) => t.id === tab) ?? workspace.tabs[0] ?? null
    : null;

  const isRetailSector = !workspace || workspace.sector_code === "retail" || workspace.sector_code === "wholesale";

  const handleRefresh = () => {
    data.reload();
    void loadWorkspace();
  };

  return (
    <EiRoot data-testid="enterprise-intelligence">
      <div className="ei-layout" data-assistant={desktopAssistantOpen ? "true" : "false"}>
        <div className="ei-main">
          <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
            <div className="flex min-w-0 flex-1 basis-80 items-start gap-3.5">
              <EiPlate icon={Sparkles} tone="blue" />
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="m-0 text-2xl font-extrabold leading-tight tracking-tight sm:text-[1.7rem]" style={{ color: "var(--ei-text)" }}>
                    {enterpriseTitle}
                  </h1>
                  {workspace && (
                    <span className="inline-flex items-center rounded-full border border-cyan-400/30 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-bold text-[#0076FF] dark:text-cyan-200" data-testid="my-business-sector-badge">
                      {isFr ? workspace.sector_label_fr : workspace.sector_label_en}
                    </span>
                  )}
                  {workspace && (
                    <span className="inline-flex items-center rounded-full border border-violet-400/30 bg-violet-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-violet-700 dark:text-violet-200" data-testid="my-business-role-badge">
                      {isFr ? workspace.role_lens.label_fr : workspace.role_lens.label_en}
                    </span>
                  )}
                </div>
                <p className="m-0 mt-1 max-w-3xl text-sm ei-muted" style={{ lineHeight: 1.5 }}>
                  {workspace ? (isFr ? workspace.subtitle_fr : workspace.subtitle_en) : c.subtitle}
                </p>
                {workspace && (
                  <p className="m-0 mt-1 text-[11px] font-medium text-slate-500 dark:text-slate-400">
                    {isFr
                      ? `Source : ${workspace.source_context.source_name || "Aucune source active"} · Configuration v${workspace.config_version} · 0 crédit IA à l'ouverture`
                      : `Source: ${workspace.source_context.source_name || "No active source"} · Config v${workspace.config_version} · 0 AI credits on load`}
                  </p>
                )}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {workspace?.role_lens.can_configure_sector && (
                <button
                  type="button"
                  className="ei-btn"
                  onClick={() => setConfigOpen(true)}
                  data-testid="my-business-configure-btn"
                >
                  <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
                  {globalV3Text(locale, "Configurer mon secteur", "Configure my sector")}
                </button>
              )}
              <button
                type="button"
                className="ei-btn hidden! xl:inline-flex!"
                onClick={() => setDesktopAssistantOpen((v) => !v)}
                aria-expanded={desktopAssistantOpen}
                data-testid="ei-assistant-toggle"
              >
                {desktopAssistantOpen ? <PanelRightClose className="h-4 w-4" aria-hidden="true" /> : <PanelRightOpen className="h-4 w-4" aria-hidden="true" />}
                {desktopAssistantOpen
                  ? globalV3Text(locale, "Masquer l'assistant", "Hide assistant")
                  : globalV3Text(locale, "Avenqo IA", "Avenqo AI")}
              </button>
              <button type="button" className="ei-btn" onClick={handleRefresh} disabled={data.refreshing} aria-busy={data.refreshing}>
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
            items={navItems}
          />

          <div role="tabpanel" id="ei-tab-panel" aria-labelledby={`ei-tab-${tab}`} tabIndex={-1} className="flex flex-col gap-4" data-testid={`ei-panel-${tab}`}>
            {activeTabDef ? (
              activeTabDef.kind === "overview" && isRetailSector ? (
                <OverviewSection data={data} horizon={horizon} onHorizon={setHorizon} />
              ) : activeTabDef.kind === "retail_commerce" && activeTabDef.retail_subtab ? (
                <RetailIntelligenceView defaultTab={activeTabDef.retail_subtab as RetailSubTab} hideInnerTabs />
              ) : activeTabDef.kind === "forecasts" ? (
                <ForecastSection data={data} horizon={horizon} onHorizon={setHorizon} full />
              ) : activeTabDef.kind === "alerts_proactive" && isRetailSector ? (
                <div className="space-y-4">
                  <AnomaliesSection data={data} full />
                  <RecommendationsSection data={data} full />
                </div>
              ) : (
                <MyBusinessSectorTab
                  workspace={workspace!}
                  tab={activeTabDef}
                  onOpenConfigure={workspace!.role_lens.can_configure_sector ? () => setConfigOpen(true) : undefined}
                />
              )
            ) : (
              <>
                {tab === "overview" ? <OverviewSection data={data} horizon={horizon} onHorizon={setHorizon} /> : null}
                {tab === "sales" ? <RetailIntelligenceView defaultTab="sales" hideInnerTabs /> : null}
                {tab === "products" ? <RetailIntelligenceView defaultTab="products" hideInnerTabs /> : null}
                {tab === "customers" ? <RetailIntelligenceView defaultTab="customers" hideInnerTabs /> : null}
                {tab === "inventory" ? <RetailIntelligenceView defaultTab="inventory" hideInnerTabs /> : null}
                {tab === "sector" ? <SectorSection data={data} /> : null}
                {tab === "forecasts" ? <ForecastSection data={data} horizon={horizon} onHorizon={setHorizon} full /> : null}
                {tab === "anomalies" ? <AnomaliesSection data={data} full /> : null}
                {tab === "recommendations" ? <RecommendationsSection data={data} full /> : null}
              </>
            )}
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

      {workspace && (
        <MyBusinessSectorConfigModal
          open={configOpen}
          currentSectorCode={workspace.sector_code}
          onClose={() => setConfigOpen(false)}
          onApplied={(updated) => {
            setWorkspace(updated);
            selectTab("overview");
          }}
        />
      )}
    </EiRoot>
  );
}
