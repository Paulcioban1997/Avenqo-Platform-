import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardView } from "@/components/dashboard/dashboard-view";
import { dashboardMatchesSelection } from "@/lib/dashboard-source-scope";

type Source = "superstore" | "delivery";

const state = vi.hoisted(() => ({
  session: {
    sourceRevision: 1,
    sourceSelectionState: null as "pending" | "unconfirmed" | null,
    sourceContext: { state: "READY", source_type: "dataset", source_id: "ds-superstore", sources: [] } as {
      state: string;
      source_type: string | null;
      source_id: string | null;
      sources: unknown[];
    },
  },
  serverSources: [] as Source[],
  dashboardCalls: 0,
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    identity: {
      company: { id: "company-ero", name: "Produits Ero" },
      user: { id: "user-francis", first_name: "Francis", role: "owner", is_platform_admin: false, permissions: [] },
    },
    ...state.session,
  }),
}));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/api-request", () => {
  class ApiRequestError extends Error {
    category: string;
    constructor(category: string) {
      super(category);
      this.category = category;
    }
  }
  return {
    ApiRequestError,
    apiFetch: async (input: string) => {
      if (!String(input).startsWith("/api/v1/dashboard")) return { ok: false, json: async () => ({}) };
      state.dashboardCalls += 1;
      const source = state.serverSources.length > 1 ? state.serverSources.shift()! : state.serverSources[0];
      return { ok: true, json: async () => payloadFor(source) };
    },
  };
});

function tile(key: string, label_fr: string, unit: string, value: number) {
  return {
    key,
    category: "operations",
    epistemological_tier: "operational_metric",
    label_fr,
    label_en: label_fr,
    unit,
    calculable: true,
    visible: true,
    enabled_by_user: true,
    value,
    currency: unit === "currency" ? "CAD" : null,
  };
}

function payloadFor(source: Source) {
  const retail = source === "superstore";
  return {
    company: { currency: "CAD", plan_code: "professional" },
    sector: {
      sector_code: retail ? "retail" : "transport_logistics",
      name_fr: retail ? "Commerce de détail" : "Transport et logistique",
      name_en: retail ? "Retail" : "Transport & Logistics",
      retail_metrics: retail,
      enabled_modules: ["crm", "accounting"],
    },
    source_scope: {
      mode: "single",
      source_type: "dataset",
      source_id: retail ? "ds-superstore" : "ds-delivery",
      dataset_ids: [retail ? "ds-superstore" : "ds-delivery"],
    },
    kpis: [],
    visible_kpis: retail
      ? [tile("revenue", "Chiffre d'affaires", "currency", 1988.47), tile("data_quality_score", "Qualité des données", "score", 20)]
      : [
          tile("deliveries_completed", "Livraisons complétées", "count", 2),
          tile("active_drivers", "Chauffeurs actifs", "count", 2),
          tile("distance_total_km", "Distance parcourue", "km", 72),
          tile("data_quality_score", "Qualité des données", "score", 99.9),
        ],
    kpi_library: [],
    presets_available: [],
    preferences: {},
    data_date_span: {},
    priorities: [],
    trend: { points: retail ? [{ period: "2017-01", revenue: 1988.47, orders: 3 }] : [] },
    category_split: { available: false, items: [] },
    regional_split: { available: false, items: [] },
    conversion: { available: false, value: null },
  };
}

function selectContext(source: Source) {
  state.session = {
    ...state.session,
    sourceContext: { state: "READY", source_type: "dataset", source_id: `ds-${source}`, sources: [] },
  };
}

describe("dashboard source switching", () => {
  beforeEach(() => {
    window.localStorage.clear();
    state.dashboardCalls = 0;
    state.serverSources = ["superstore"];
    state.session = {
      sourceRevision: 1,
      sourceSelectionState: null,
      sourceContext: { state: "READY", source_type: "dataset", source_id: "ds-superstore", sources: [] },
    };
  });

  it("recomputes tiles for the newly selected file and never shows the previous file's figures", async () => {
    const view = render(<DashboardView historicalOnly tenantName="Produits Ero" />);
    expect(await screen.findByText("Chiffre d'affaires")).toBeInTheDocument();
    expect(screen.getAllByText("Évolution temporelle de la source sélectionnée", { exact: false }).length).toBeGreaterThan(0);
    expect(screen.queryByText("Évolution temporelle consolidée multi-sources", { exact: false })).not.toBeInTheDocument();
    expect(screen.queryByText("Chauffeurs actifs")).not.toBeInTheDocument();

    const callsBeforeSwitch = state.dashboardCalls;
    state.session = { ...state.session, sourceSelectionState: "pending", sourceContext: { ...state.session.sourceContext, state: "PENDING" }, sourceRevision: 2 };
    view.rerender(<DashboardView historicalOnly tenantName="Produits Ero" />);
    await waitFor(() => expect(screen.queryByText("Chiffre d'affaires")).not.toBeInTheDocument());
    expect(state.dashboardCalls).toBe(callsBeforeSwitch);

    state.serverSources = ["delivery"];
    selectContext("delivery");
    state.session = { ...state.session, sourceSelectionState: null, sourceRevision: 3 };
    view.rerender(<DashboardView historicalOnly tenantName="Produits Ero" />);
    expect(await screen.findByText("Chauffeurs actifs")).toBeInTheDocument();
    expect(screen.getByText("72 km")).toBeInTheDocument();
    expect(screen.getByText("99,9 / 100")).toBeInTheDocument();
    expect(screen.queryByText("Chiffre d'affaires")).not.toBeInTheDocument();
    expect(screen.queryByText("Taux de conversion commerciale")).not.toBeInTheDocument();
  });

  it("refetches when the response was computed for a source other than the selected one", async () => {
    selectContext("delivery");
    state.serverSources = ["superstore", "delivery"];
    render(<DashboardView historicalOnly tenantName="Produits Ero" />);
    expect(await screen.findByText("Chauffeurs actifs")).toBeInTheDocument();
    expect(screen.queryByText("Chiffre d'affaires")).not.toBeInTheDocument();
    expect(state.serverSources).toEqual(["delivery"]);
    expect(state.dashboardCalls).toBeGreaterThanOrEqual(2);
  });
});

describe("dashboardMatchesSelection", () => {
  const ready = (source_type: string, source_id: string | null) => ({ state: "READY", source_type, source_id });

  it("accepts a response for the selected file and rejects one for another file", () => {
    const scope = { mode: "single", source_type: "dataset", source_id: "a" };
    expect(dashboardMatchesSelection(scope, ready("dataset", "a"))).toBe(true);
    expect(dashboardMatchesSelection(scope, ready("dataset", "b"))).toBe(false);
    expect(dashboardMatchesSelection(scope, ready("connector", "a"))).toBe(false);
  });

  it("requires the consolidated mode when all active sources are selected", () => {
    expect(dashboardMatchesSelection({ mode: "all" }, ready("all", null))).toBe(true);
    expect(dashboardMatchesSelection({ mode: "single", source_type: "dataset", source_id: "a" }, ready("all", null))).toBe(false);
    expect(dashboardMatchesSelection({ mode: "all" }, ready("dataset", "a"))).toBe(false);
  });

  it("never rejects when the selection is unknown or not confirmed", () => {
    expect(dashboardMatchesSelection({ mode: "single" }, null)).toBe(true);
    expect(dashboardMatchesSelection(undefined, ready("dataset", "a"))).toBe(true);
    expect(dashboardMatchesSelection({ mode: "all" }, { state: "SOURCE_UNAVAILABLE", source_type: "dataset", source_id: "a" })).toBe(true);
  });
});
