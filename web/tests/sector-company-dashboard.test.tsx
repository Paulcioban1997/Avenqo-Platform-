import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DashboardView } from "@/components/dashboard/dashboard-view";

const state = vi.hoisted(() => ({
  sector: {
    sector_code: "healthcare_services",
    name_fr: "Services de santé",
    name_en: "Healthcare Services",
    retail_metrics: false,
    enabled_modules: ["crm"],
  } as { sector_code: string; name_fr: string; name_en: string; retail_metrics: boolean; enabled_modules: string[] },
  extraKpis: [
    {
      key: "appointments_completed",
      category: "operations",
      epistemological_tier: "operational_metric",
      label_fr: "Consultations terminées",
      label_en: "Completed Visits",
      unit: "count",
      calculable: true,
      visible: true,
      enabled_by_user: true,
      value: 3,
    },
  ] as Array<Record<string, unknown>>,
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({
    identity: {
      company: { id: "company-1", name: "Clinique Nord" },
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

function retailLeak() {
  return [
    {
      key: "revenue",
      category: "commercial_growth",
      epistemological_tier: "operational_metric",
      label_fr: "Chiffre d'affaires",
      label_en: "Revenue",
      unit: "currency",
      calculable: true,
      visible: true,
      enabled_by_user: true,
      value: 150,
    },
    {
      key: "orders",
      category: "commercial_growth",
      epistemological_tier: "operational_metric",
      label_fr: "Commandes",
      label_en: "Orders",
      unit: "count",
      calculable: true,
      visible: true,
      enabled_by_user: true,
      value: 2,
    },
    {
      key: "top_profitable_products",
      category: "product_intelligence",
      epistemological_tier: "operational_metric",
      label_fr: "Produits rentables",
      label_en: "Profitable Products",
      unit: "count",
      calculable: true,
      visible: true,
      enabled_by_user: true,
      value: 4,
    },
  ];
}

function payload() {
  return {
    company: { currency: "CAD", plan_code: "professional" },
    sector: state.sector,
    kpis: [
      { key: "revenue", value: 150, available: true },
      { key: "orders", value: 2, available: true },
      { key: "average_order_value", value: 75, available: true },
    ],
    visible_kpis: [...retailLeak(), ...state.extraKpis],
    kpi_library: [],
    presets_available: [],
    preferences: {},
    data_date_span: {},
    priorities: [],
    trend: { points: [{ period: "2026-08", revenue: 150, orders: 2 }] },
    category_split: { available: true, items: [{ label: "Soins", revenue: 150, orders: 2, share: 100 }] },
    regional_split: { available: false, items: [] },
    conversion: { available: false, value: null },
  };
}

function expectNoRetailKpis() {
  expect(screen.queryByText(/Chiffre d.affaires/)).not.toBeInTheDocument();
  expect(screen.queryByText("Commandes")).not.toBeInTheDocument();
  expect(screen.queryByText("Produits rentables")).not.toBeInTheDocument();
  expect(screen.queryByText(/Revenus & Commandes/)).not.toBeInTheDocument();
  expect(screen.queryByText(/ventes par catégorie/)).not.toBeInTheDocument();
}

describe("sector company dashboard", () => {
  beforeEach(() => {
    window.localStorage.clear();
    state.sector = {
      sector_code: "healthcare_services",
      name_fr: "Services de santé",
      name_en: "Healthcare Services",
      retail_metrics: false,
      enabled_modules: ["crm"],
    };
    state.extraKpis = [
      {
        key: "appointments_completed",
        category: "operations",
        epistemological_tier: "operational_metric",
        label_fr: "Consultations terminées",
        label_en: "Completed Visits",
        unit: "count",
        calculable: true,
        visible: true,
        enabled_by_user: true,
        value: 3,
      },
    ];
  });

  it("renders a clinic appointment KPI and hides retail sales, orders, and products", async () => {
    render(<DashboardView historicalOnly tenantName="Clinique Nord" />);
    expect(await screen.findByText("Consultations terminées")).toBeInTheDocument();
    expectNoRetailKpis();
  });

  it("renders an explicit empty state for a salon with no supplied KPI", async () => {
    state.sector = {
      sector_code: "hair_barbershop",
      name_fr: "Coiffure et barbershop",
      name_en: "Hair Salon & Barbershop",
      retail_metrics: false,
      enabled_modules: ["crm"],
    };
    state.extraKpis = [];
    render(<DashboardView historicalOnly tenantName="Salon Lumiere" />);
    expect(await screen.findByRole("heading", { name: "Vos priorités apparaîtront ici dès que vos données seront connectées." })).toBeInTheDocument();
    await waitFor(() => expectNoRetailKpis());
  });
});
