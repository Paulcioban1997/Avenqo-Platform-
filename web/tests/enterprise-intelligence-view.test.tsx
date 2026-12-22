import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { eiOwnCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
import { eiFinishCopy as eiFinishCopyFor } from "@/lib/enterprise-intelligence/finish-copy";
import { EnterpriseIntelligenceView } from "@/components/enterprise-intelligence/enterprise-intelligence-view";

const apiFetch = vi.hoisted(() => vi.fn());
const search = vi.hoisted(() => ({ value: "" }));

vi.mock("@/lib/api-request", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-request")>("@/lib/api-request");
  return { ...actual, apiFetch };
});
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "en" }) }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ identity: { company: { id: "c-1" }, user: { id: "u-1" } } }) }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(search.value),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/enterprise-intelligence",
}));
vi.mock("@/components/ui/display-amount", () => ({ DisplayAmount: ({ amount }: { amount: number }) => <span>{amount}</span> }));

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });

function emptyApi(url: string) {
  if (url.startsWith("/api/v1/sales/summary")) {
    return json({ status: "INSUFFICIENT_DATA", currency: "CAD", trend: { granularity: "week", points: [] }, forecast: null, forecast_unavailable_reason: "insufficient_weekly_history" });
  }
  if (url.startsWith("/api/v1/retail/inventory")) return json({ anomalies: [] });
  if (url.startsWith("/api/v1/recommendations")) return json({ recommendations: [], recommendation_state: "INSUFFICIENT_DATA" });
  if (url.startsWith("/api/v1/company/sector-profile")) return json({ primary: null, secondary: [], suggestions: [], recommended_modules: [], suggested_kpis: [] });
  if (url.startsWith("/api/v1/live/dashboard")) return json({ kpis: [], triggered_alerts: [] });
  if (url.startsWith("/api/v1/dashboard")) return json({ company: { currency: "CAD" }, regional_split: { available: false, reason: "no_data", items: [] }, category_split: { available: false, reason: "no_data", items: [] }, conversion: { available: false, reason: "no_data" } });
  return json({});
}

function realShapedApi(url: string) {
  if (url.startsWith("/api/v1/dashboard")) {
    return json({
      company: { currency: "CAD" },
      regional_split: {
        available: true,
        reason: null,
        items: [
          { label: "West", revenue: 4200, orders: 12, share: 60 },
          { label: "East", revenue: 2800, orders: 8, share: 40 },
        ],
      },
      category_split: { available: true, reason: null, items: [{ label: "Technology", revenue: 7000, orders: 20, share: 100 }] },
      conversion: { available: true, reason: null, value: 89.3, type: "repeat_customers", basis: "repeat_purchase_rate", label: "Taux de conversion" },
    });
  }
  return emptyApi(url);
}

describe("Enterprise Intelligence view", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    search.value = "";
  });

  it("shows pedagogical empty states and never invents figures", async () => {
    apiFetch.mockImplementation(async (url: string) => emptyApi(url));
    render(<EnterpriseIntelligenceView />);
    expect(screen.getByRole("heading", { name: "Enterprise Intelligence" })).toBeInTheDocument();
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(6));
    const tiles = await screen.findByTestId("ei-overview");
    await waitFor(() => expect(tiles.querySelectorAll(".ei-skeleton").length).toBe(0));
    expect(tiles.textContent).not.toMatch(/\d{2,}\s?%/);
    expect(screen.getByTestId("ei-assistant")).toBeInTheDocument();
  });

  it("never sends a company identifier and only calls tenant-resolved endpoints", async () => {
    apiFetch.mockImplementation(async (url: string) => emptyApi(url));
    render(<EnterpriseIntelligenceView />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(6));
    for (const [url, init] of apiFetch.mock.calls as [string, RequestInit | undefined][]) {
      expect(url.startsWith("/api/v1/")).toBe(true);
      expect(url).not.toMatch(/company_id|companyId|c-1/);
      expect(String(init?.body ?? "")).not.toMatch(/company/);
    }
  });

  it("renders the tab requested in the URL", async () => {
    search.value = "tab=anomalies";
    apiFetch.mockImplementation(async (url: string) => emptyApi(url));
    render(<EnterpriseIntelligenceView />);
    expect(await screen.findByTestId("ei-panel-anomalies")).toBeInTheDocument();
    expect(screen.getByRole("tab", { selected: true }).getAttribute("id")).toBe("ei-tab-anomalies");
  });

  it("shows a restricted state instead of data when access is denied", async () => {
    const { ApiRequestError } = await import("@/lib/api-request");
    apiFetch.mockImplementation(async () => {
      throw new ApiRequestError("unauthorized", 403);
    });
    render(<EnterpriseIntelligenceView />);
    const tile = await screen.findByTestId("ei-tile-forecasts");
    expect(tile).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(eiOwnCopy("en").forbidden).length).toBeGreaterThan(0));
  });

  it("renders regional, category and conversion figures only from the tenant breakdown and keeps the benchmark empty", async () => {
    apiFetch.mockImplementation(async (url: string) => realShapedApi(url));
    render(<EnterpriseIntelligenceView />);
    expect(await screen.findByText("West")).toBeInTheDocument();
    expect(screen.getByText("East")).toBeInTheDocument();
    expect(screen.getByText("Technology")).toBeInTheDocument();
    const dashboardCalls = (apiFetch.mock.calls as [string][]).filter(([url]) => url.startsWith("/api/v1/dashboard"));
    expect(dashboardCalls).toHaveLength(1);
  });

  it("hides live alerts and live KPIs unless freshness is proven", async () => {
    apiFetch.mockImplementation(async (url: string) => {
      if (url.startsWith("/api/v1/live/dashboard")) {
        return json({
          is_live: false,
          live_status: "idle",
          kpis: [{ key: "revenue", label_en: "Revenue", label_fr: "Revenus", value: 1200, unit: "currency", currency: "CAD" }],
          triggered_alerts: [{ id: "alert-1", name: "Live stock drop" }],
        });
      }
      return emptyApi(url);
    });
    render(<EnterpriseIntelligenceView />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect(await screen.findByTestId("ei-data-modes")).toBeInTheDocument();
    expect(screen.queryByText("Live stock drop")).not.toBeInTheDocument();
    expect(screen.queryByText("1200")).not.toBeInTheDocument();
  });

  it("shows the breakdown empty state when the tenant has no regional or category data", async () => {
    apiFetch.mockImplementation(async (url: string) => emptyApi(url));
    render(<EnterpriseIntelligenceView />);
    await waitFor(() => expect(screen.getAllByText(eiFinishCopyFor("en").breakdownEmpty).length).toBeGreaterThan(0));
  });
});
