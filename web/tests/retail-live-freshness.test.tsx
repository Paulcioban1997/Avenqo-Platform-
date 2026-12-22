import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RetailIntelligenceView } from "@/components/retail/retail-intelligence-view";
import { LocaleProvider } from "@/lib/i18n/locale-context";

vi.mock("next/navigation", () => ({ usePathname: () => "/retail" }));

function retailStatus(overrides: Record<string, unknown> = {}) {
  return {
    is_connected: true,
    provider: "shopify",
    store_url: null,
    status: "READY",
    last_synced_at: "2026-12-22T14:00:00Z",
    records_count: 1,
    product_count: 1,
    order_count: 1,
    customer_count: 1,
    ...overrides,
  };
}

function stubRetail(status: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/retail/status")) return Response.json(status);
    if (url.includes("/retail/products")) return Response.json({ products: [] });
    if (url.includes("/retail/orders")) return Response.json({ orders: [] });
    if (url.includes("/retail/customers")) return Response.json({ customers: [] });
    if (url.includes("/retail/inventory")) return Response.json({ inventory: [], anomalies: [] });
    if (url.includes("/sales/summary")) return Response.json({ currency: "CAD", summary: null, forecast: null });
    if (url.endsWith("/recommendations")) return Response.json({ recommendation_state: "INSUFFICIENT_DATA", recommendations: [] });
    if (url.includes("/global-intelligence/snapshot")) return Response.json({ markers: [] });
    return Response.json({});
  }));
}

describe("Retail live freshness", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("does not treat a connected store as Live without proven freshness", async () => {
    stubRetail(retailStatus());
    render(<LocaleProvider><RetailIntelligenceView /></LocaleProvider>);
    expect(await screen.findByText("Connecté — fraîcheur non prouvée")).toBeInTheDocument();
    expect(screen.queryByText("Connecté et synchronisé")).not.toBeInTheDocument();
  });

  it("shows synchronized only when freshness is proven", async () => {
    stubRetail(retailStatus({ data_freshness: { freshness_status: "SYNCED" } }));
    render(<LocaleProvider><RetailIntelligenceView /></LocaleProvider>);
    expect(await screen.findByText("Connecté et synchronisé")).toBeInTheDocument();
  });

  it("keeps a stale connector out of the Live synchronized badge", async () => {
    stubRetail(retailStatus({ data_freshness: { freshness_status: "STALE" } }));
    render(<LocaleProvider><RetailIntelligenceView /></LocaleProvider>);
    expect(await screen.findByText("Données périmées")).toBeInTheDocument();
    expect(screen.queryByText("Données périmées (Historique CSV)")).not.toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByText("Connecté et synchronisé")).not.toBeInTheDocument();
    });
  });
});
