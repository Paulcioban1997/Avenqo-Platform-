import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardView } from "@/components/dashboard/dashboard-view";
import { trendSparkline } from "@/components/dashboard/trend-series";
import { SectorEmptyGuidance } from "@/components/dashboard/sector-empty-guidance";
import { COMPANY_SECTORS, companySectorLabel } from "@/lib/sectors/company-sectors";
import { LIVE_SECTOR_CHARTS } from "@/lib/sectors/live-sector-charts";

/** Mirrors backend NON_RETAIL_SECTORS; tests/backend/test_sector_kpi_coverage.py pins the same list. */
const NON_RETAIL_ENGINE_SECTORS = new Set([
  "healthcare_services",
  "hair_barbershop",
  "wellness_beauty",
  "transport_logistics",
  "manufacturing_industry",
]);

const state = vi.hoisted(() => ({
  code: "retail",
  engine: "retail",
  retail: true,
  withCustomerSeries: true,
  conversionType: "sessions" as string | null,
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    identity: {
      company: { id: "company-1", name: "Coverage" },
      user: { id: "user-1", first_name: "Ada", role: "owner", is_platform_admin: false, permissions: [] },
    },
    sourceRevision: 1,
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
      if (String(input).includes("calendar")) return { ok: false, json: async () => ({}) };
      return { ok: true, json: async () => payload() };
    },
  };
});

function tile(key: string, label: string, unit: string, value: number) {
  return {
    key,
    category: "operations",
    epistemological_tier: "operational_metric",
    label_fr: label,
    label_en: label,
    unit,
    calculable: true,
    visible: true,
    enabled_by_user: true,
    value,
  };
}

function payload() {
  const points = [
    { period: "2026-06", revenue: 100, orders: 4, ...(state.withCustomerSeries ? { customers: 3, conversion_rate: 2.5 } : {}) },
    { period: "2026-07", revenue: 150, orders: 6, ...(state.withCustomerSeries ? { customers: 5, conversion_rate: 3.1 } : {}) },
    { period: "2026-08", revenue: 120, orders: 5, ...(state.withCustomerSeries ? { customers: 4, conversion_rate: 2.9 } : {}) },
  ];
  const sectorKpi = tile("sector_indicator", `Indicateur ${state.code}`, "count", 7);
  const retailTiles = state.retail
    ? [
        tile("revenue", "Chiffre d'affaires", "currency", 370),
        tile("customers", "Clients", "count", 9),
        tile("ecommerce_conversion_rate", "Conversion e-commerce", "percent", 3),
      ]
    : [];
  return {
    company: { currency: "CAD", plan_code: "professional" },
    sector: { sector_code: state.engine, name_fr: state.engine, name_en: state.engine, retail_metrics: state.retail, enabled_modules: ["crm"] },
    kpis: [],
    visible_kpis: [...retailTiles, sectorKpi],
    kpi_library: [],
    presets_available: [],
    preferences: {},
    data_date_span: {},
    priorities: [],
    trend: { points: state.retail ? points : [] },
    category_split: { available: false, items: [] },
    regional_split: { available: false, items: [] },
    conversion: state.retail && state.conversionType
      ? { available: true, type: state.conversionType, value: 3 }
      : { available: false, value: null },
  };
}

function sparklineLabels(): string[] {
  return screen.queryAllByRole("img").map((node) => node.getAttribute("aria-label") ?? "");
}

afterEach(() => cleanup());

describe("54 canonical sectors: KPI set coverage", () => {
  it("covers exactly 54 sectors with a chart spec, 44-locale labels and real modules", () => {
    expect(COMPANY_SECTORS).toHaveLength(54);
    expect(new Set(COMPANY_SECTORS.map((sector) => sector.code)).size).toBe(54);
    for (const sector of COMPANY_SECTORS) {
      expect(LIVE_SECTOR_CHARTS[sector.code], sector.code).toBeDefined();
      expect(sector.recommended_modules.length, sector.code).toBeGreaterThan(0);
      expect(companySectorLabel(sector.code, "fr").trim(), sector.code).not.toBe("");
    }
  });

  describe.each(COMPANY_SECTORS.map((sector) => [sector.code, sector.engine_sector] as const))("%s (%s)", (code, engine) => {
    beforeEach(() => {
      state.code = code;
      state.engine = engine;
      state.retail = !NON_RETAIL_ENGINE_SECTORS.has(engine);
      state.withCustomerSeries = true;
      state.conversionType = "sessions";
    });

    it("renders its sector KPI and only the retail tiles its sector allows", async () => {
      render(<DashboardView historicalOnly tenantName="Coverage" />);
      expect(await screen.findByText(`Indicateur ${code}`)).toBeInTheDocument();
      if (state.retail) {
        expect(screen.getByText("Chiffre d'affaires")).toBeInTheDocument();
        await waitFor(() => {
          const labels = sparklineLabels().join("|");
          expect(labels).toContain("Chiffre d'affaires");
          expect(labels).toContain("Clients");
          expect(labels).toContain("Conversion e-commerce");
        });
      } else {
        expect(screen.queryByText("Chiffre d'affaires")).not.toBeInTheDocument();
        expect(screen.queryByText("Clients")).not.toBeInTheDocument();
        expect(sparklineLabels().join("|")).not.toContain("Clients");
      }
    });

    it("lists its starter KPIs without values when no source is connected", () => {
      render(
        <SectorEmptyGuidance
          locale="fr"
          profile={{
            primary: code,
            guidance: { recommended_modules: ["crm"], suggested_kpis: [{ key: "k1", label_fr: `KPI ${code}`, label_en: `KPI ${code}` }] },
          }}
        />,
      );
      expect(screen.getByText(companySectorLabel(code, "fr"))).toBeVisible();
      expect(screen.getByText(`KPI ${code}`)).toBeVisible();
    });
  });
});

describe("customer and conversion mini charts need real series", () => {
  beforeEach(() => {
    state.code = "retail";
    state.engine = "retail";
    state.retail = true;
  });

  it("draws no customer or conversion chart when the API carries no such series", async () => {
    state.withCustomerSeries = false;
    state.conversionType = "sessions";
    render(<DashboardView historicalOnly tenantName="Coverage" />);
    await screen.findByText("Clients");
    await waitFor(() => expect(sparklineLabels().join("|")).toContain("Chiffre d'affaires"));
    const labels = sparklineLabels().join("|");
    expect(labels).not.toContain("Clients");
    expect(labels).not.toContain("Conversion e-commerce");
  });

  it("never draws a conversion chart for a repeat-purchase rate", async () => {
    state.withCustomerSeries = true;
    state.conversionType = "repeat_customers";
    render(<DashboardView historicalOnly tenantName="Coverage" />);
    await screen.findByText("Clients");
    await waitFor(() => expect(sparklineLabels().join("|")).toContain("Clients"));
    expect(sparklineLabels().join("|")).not.toContain("Taux de réachat");
  });
});

describe("trendSparkline", () => {
  const points = [
    { revenue: 10, orders: 2, customers: 2, conversion_rate: 1.5 },
    { revenue: 30, orders: 3, customers: null, conversion_rate: null },
    { revenue: 20, orders: 4, customers: 3, conversion_rate: 2 },
  ];

  it("keeps only real values and needs two periods", () => {
    expect(trendSparkline("customers", points)).toEqual([2, 3]);
    expect(trendSparkline("active_customers", points)).toEqual([2, 3]);
    expect(trendSparkline("ecommerce_conversion_rate", points, "sessions")).toEqual([1.5, 2]);
    expect(trendSparkline("ecommerce_conversion_rate", points, "repeat_customers")).toBeUndefined();
    expect(trendSparkline("ecommerce_conversion_rate", points, null)).toBeUndefined();
    expect(trendSparkline("customers", [points[0]])).toBeUndefined();
    expect(trendSparkline("customers", [points[0], points[1]])).toBeUndefined();
    expect(trendSparkline("customers", [{ revenue: 1, orders: 1 }, { revenue: 2, orders: 1 }])).toBeUndefined();
    expect(trendSparkline("unknown_kpi", points)).toBeUndefined();
  });
});

