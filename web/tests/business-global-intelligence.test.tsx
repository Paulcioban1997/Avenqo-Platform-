import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BusinessGlobalIntelligence } from "@/components/global-intelligence/business-global-intelligence";

const apiFetch = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api-request", () => ({ apiFetch }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/global-intelligence/earth-globe", () => ({
  EarthGlobe: ({ markers, onSelect }: {
    markers: Array<{ id: string; name: string }>;
    onSelect: (marker: unknown) => void;
  }) => (
    <div aria-label="Test globe">
      {markers.map((marker) => (
        <button key={marker.id} type="button" onClick={() => onSelect(marker)}>
          {marker.name}
        </button>
      ))}
    </div>
  ),
}));

describe("BusinessGlobalIntelligence", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_business_only",
        generated_at: "2026-12-05T18:00:00Z",
        workspace: {
          industry: "Transport",
          timezone: "America/Toronto",
          city: "Montreal",
          country: "Canada",
          latitude: 45.5019,
          longitude: -73.5674,
        },
        markers: [
          {
            id: "crm-1",
            kind: "crm_client",
            client_id: "client-1",
            name: "Client réel",
            company_name: "Client Inc.",
            status: "active",
            city: "Toronto",
            country: "Canada",
            latitude: 43.6532,
            longitude: -79.3832,
            total_revenue: 1250,
          },
          {
            id: "live:event-1:origin",
            kind: "live_event",
            client_id: null,
            name: "Livraison Montréal",
            company_name: null,
            status: "validated",
            city: "Montreal",
            country: "Canada",
            latitude: 45.5019,
            longitude: -73.5674,
            total_revenue: 0,
            event_type: "DeliveryCompleted",
            occurred_at: "2026-12-05T17:30:00Z",
            location_role: "origin",
            provenance: "customer_entry",
            precision: "city",
          },
        ],
      }),
    });
  });

  it("keeps CRM and verified Live event counts separate and exposes event provenance", async () => {
    render(<BusinessGlobalIntelligence />);

    expect(await screen.findByText("Clients cartographiés")).toBeInTheDocument();
    expect(screen.getByText("Opérations géolocalisées")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText("1")).toHaveLength(3));

    fireEvent.click(screen.getByRole("button", { name: "Livraison Montréal" }));

    expect(screen.getByText("DeliveryCompleted")).toBeInTheDocument();
    expect(screen.getByText("customer_entry")).toBeInTheDocument();
    expect(screen.getByText("city")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ouvrir la fiche CRM" })).not.toBeInTheDocument();
  });
});
