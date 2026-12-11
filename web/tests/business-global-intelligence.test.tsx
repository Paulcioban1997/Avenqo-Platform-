import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BusinessGlobalIntelligence } from "@/components/global-intelligence/business-global-intelligence";

const apiFetch = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api-request", () => ({ apiFetch }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/global-intelligence/earth-globe", () => ({
  EarthGlobe: ({ markers, onSelect, emptyMessage }: {
    markers: Array<{ id: string; name: string }>;
    onSelect: (marker: unknown) => void;
    emptyMessage: string;
  }) => (
    <div aria-label="Test globe">
      {markers.length === 0 && <p>{emptyMessage}</p>}
      {markers.map((marker) => (
        <button key={marker.id} type="button" onClick={() => onSelect(marker)}>
          {marker.name}
        </button>
      ))}
    </div>
  ),
}));

describe("company site globe", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows country, city, timezone, and local time for a stored site", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_company_sites",
        generated_at: "2026-12-05T18:00:00Z",
        workspace: {
          industry: "Retail",
          timezone: "America/Toronto",
          city: "Montréal",
          country: "Canada",
        },
        markers: [{
          id: "company-1",
          name: "Atelier Montréal",
          city: "Montréal",
          country: "Canada",
          timezone: "America/Toronto",
          latitude: 45.5017,
          longitude: -73.5673,
        }],
      }),
    });

    render(<BusinessGlobalIntelligence />);

    fireEvent.click(await screen.findByRole("button", { name: "Atelier Montréal" }));
    expect(screen.getByText("Canada")).toBeInTheDocument();
    expect(screen.getAllByText("Montréal").length).toBeGreaterThan(0);
    expect(screen.getByText("America/Toronto")).toBeInTheDocument();
    expect(screen.getByText("Heure locale")).toBeInTheDocument();
    expect(screen.getByText("Fuseau horaire")).toBeInTheDocument();
  });

  it("shows no marker when the company has no stored site", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_company_sites",
        generated_at: "2026-12-05T18:00:00Z",
        workspace: {
          industry: "Retail",
          timezone: "America/Toronto",
          city: null,
          country: "Canada",
        },
        markers: [],
      }),
    });

    render(<BusinessGlobalIntelligence />);

    expect(await screen.findByText(/Retail/)).toBeInTheDocument();
    expect(screen.getByText(/Aucun marqueur fictif/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Atelier Montréal" })).not.toBeInTheDocument();
    expect(screen.getByText("Sites enregistrés").parentElement?.parentElement).toHaveTextContent("0");
  });
});
