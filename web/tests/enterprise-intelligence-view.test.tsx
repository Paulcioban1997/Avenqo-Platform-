import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { eiOwnCopy } from "@/lib/enterprise-intelligence/use-ei-copy";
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
  return json({});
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
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(5));
    const tiles = await screen.findByTestId("ei-overview");
    await waitFor(() => expect(tiles.querySelectorAll(".ei-skeleton").length).toBe(0));
    expect(tiles.textContent).not.toMatch(/\d{2,}\s?%/);
    expect(screen.getByTestId("ei-assistant")).toBeInTheDocument();
  });

  it("never sends a company identifier and only calls tenant-resolved endpoints", async () => {
    apiFetch.mockImplementation(async (url: string) => emptyApi(url));
    render(<EnterpriseIntelligenceView />);
    await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(5));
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
});
