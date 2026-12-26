import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { EnterpriseIntelligenceView } from "@/components/enterprise-intelligence/enterprise-intelligence-view";
import { RetailIntelligenceView } from "@/components/retail/retail-intelligence-view";

const search = { value: "" };
const apiFetch = vi.fn();

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search.value),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/enterprise-intelligence",
}));

vi.mock("@/lib/api-request", () => ({
  apiFetch: (...args: unknown[]) => apiFetch(...args),
  ApiRequestError: class ApiRequestError extends Error {
    kind: string;
    status?: number;
    constructor(kind: string, status?: number) {
      super(kind);
      this.kind = kind;
      this.status = status;
    }
  },
}));

vi.mock("@/lib/i18n/locale-context", () => ({
  useLocale: () => ({ locale: "fr", setLocale: vi.fn(), direction: "ltr" }),
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({ identity: null, sourceRevision: 0, sourceSelectionState: "idle" }),
}));

vi.mock("@/components/enterprise-intelligence/assistant-panel", () => ({
  EiAssistantPanel: () => <div data-testid="ei-assistant" />,
}));

vi.mock("@/components/global-intelligence/earth-globe", () => ({
  EarthGlobe: () => <div data-testid="earth-globe" />,
}));

function makeWorkspace(overrides: Record<string, unknown> = {}) {
  return {
    title_fr: "Mon activité",
    title_en: "My Business",
    sector_code: "transport",
    sector_label_fr: "Transport & logistique",
    sector_label_en: "Transport & Logistics",
    subtitle_fr: "Livraisons, flotte et chauffeurs.",
    subtitle_en: "Deliveries, fleet and drivers.",
    source: "catalog",
    config_version: 1,
    ai_credits_consumed: 0,
    source_context: { source_name: null, source_type: "none", currency: "CAD", datasets_count: 0 },
    role_lens: {
      lens_id: "owner_executive",
      label_fr: "Direction / Propriétaire",
      label_en: "Executive / Owner",
      position_title: "Président",
      is_owner_or_admin: true,
      can_configure_sector: true,
      can_view_financials: true,
      restricted_tabs_count: 0,
      permissions_enforced: true,
    },
    active_modules: ["crm", "ocr"],
    main_activities_fr: ["Dispatch"],
    main_activities_en: ["Dispatch"],
    tabs: [
      { id: "overview", label_fr: "Vue d'ensemble", label_en: "Overview", icon: "layout-dashboard", kind: "overview", description_fr: "Ops", description_en: "Ops", data_source_binding: "proactive_and_kpis" },
      { id: "deliveries", label_fr: "Livraisons", label_en: "Deliveries", icon: "truck", kind: "transport_ops", description_fr: "Missions", description_en: "Dispatches", data_source_binding: "transport_dispatches", target_route: "/workspace/transport" },
      { id: "fleet", label_fr: "Flotte", label_en: "Fleet", icon: "shield", kind: "transport_ops", description_fr: "Véhicules", description_en: "Vehicles", data_source_binding: "transport_fleet", target_route: "/workspace/transport" },
      { id: "profitability", label_fr: "Rentabilité", label_en: "Profitability", icon: "dollar-sign", kind: "financial_profitability", description_fr: "Marges", description_en: "Margins", data_source_binding: "analytics_financials" },
    ],
    kpis: [
      { key: "active_dispatches", label_fr: "Missions actives", label_en: "Active dispatches", formula: "COUNT", source_binding: "transport_active_dispatches", unit: "count", value: 3, formatted_value: "3", status: "measured" },
    ],
    business_objects: [{ id: "dispatches", label_fr: "Missions", label_en: "Dispatches", icon: "truck", module_route: "/workspace/transport" }],
    daily_processes: [{ id: "assign", label_fr: "Assigner une mission", label_en: "Assign dispatch", target_route: "/workspace/transport" }],
    compatible_connectors: [{ id: "samsara", label: "Samsara", category: "transport", status: "configuration_required" }],
    recommended_modules: ["crm"],
    automations_fr: [],
    automations_en: [],
    capabilities_fr: [],
    capabilities_en: [],
    limitations_fr: ["Samsara exige une clé API."],
    limitations_en: ["Samsara requires an API key."],
    proactive_items: [],
    sector_data: { transport: { dispatches: [], eld: [], documents: [] } },
    ...overrides,
  };
}

describe("My Business adaptive sector workspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    search.value = "";
  });

  it("renders Transport tabs instead of Retail tabs for a Transport company", async () => {
    apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/api/v1/my-business/workspace")) {
        return new Response(JSON.stringify(makeWorkspace()), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<EnterpriseIntelligenceView />);
    expect(await screen.findByRole("heading", { name: "Mon activité" })).toBeInTheDocument();
    expect(await screen.findByTestId("my-business-sector-badge")).toHaveTextContent("Transport & logistique");
    expect(screen.getByRole("tab", { name: /Livraisons/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Flotte/i })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Produits/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId("my-business-configure-btn")).not.toBeInTheDocument();
  });

  it("hides configure button and profitability tab for a Driver role lens", async () => {
    const driverWs = makeWorkspace({
      role_lens: {
        lens_id: "driver_field",
        label_fr: "Terrain / Chauffeur",
        label_en: "Field / Driver",
        position_title: "Chauffeur",
        is_owner_or_admin: false,
        can_configure_sector: false,
        can_view_financials: false,
        restricted_tabs_count: 2,
        permissions_enforced: true,
      },
      tabs: [
        { id: "overview", label_fr: "Vue d'ensemble", label_en: "Overview", icon: "layout-dashboard", kind: "overview", description_fr: "Ops", description_en: "Ops", data_source_binding: "proactive_and_kpis" },
        { id: "deliveries", label_fr: "Livraisons", label_en: "Deliveries", icon: "truck", kind: "transport_ops", description_fr: "Missions", description_en: "Dispatches", data_source_binding: "transport_dispatches" },
      ],
    });
    apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/api/v1/my-business/workspace")) {
        return new Response(JSON.stringify(driverWs), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<EnterpriseIntelligenceView />);
    expect(await screen.findByTestId("my-business-role-badge")).toHaveTextContent("Terrain / Chauffeur");
    expect(screen.queryByRole("tab", { name: /Rentabilité/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId("my-business-configure-btn")).not.toBeInTheDocument();
  });

  it("hides RetailIntelligenceView inner tab bar when hideInnerTabs is true", async () => {
    apiFetch.mockImplementation(async () => new Response(JSON.stringify({ is_connected: false }), { status: 200 }));
    const { container } = render(<RetailIntelligenceView defaultTab="sales" hideInnerTabs />);
    await waitFor(() => expect(container.querySelector("nav")).toBeNull());
  });
});
