import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith(expect.stringContaining("/api/v1/global-intelligence/stream"), expect.anything()));
    fireEvent.click(await screen.findByRole("button", { name: "Atelier Montréal" }));
    expect(screen.getAllByText("Canada").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Montréal").length).toBeGreaterThan(0);
    expect(screen.getByText("America/Toronto")).toBeInTheDocument();
    expect(screen.getByText("Heure locale")).toBeInTheDocument();
    expect(screen.getByText("Fuseau horaire")).toBeInTheDocument();
  });

  it("selects the authorized site, shows day or night and opens its real-time or historical data", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_company_sites",
        generated_at: "2026-12-05T18:00:00Z",
        workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
        source_state: { state: "READY", freshness: "LIVE" },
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
    const onOpenMode = vi.fn();
    render(<BusinessGlobalIntelligence onOpenMode={onOpenMode} />);

    expect(await screen.findByText("America/Toronto")).toBeInTheDocument();
    expect(screen.getByText("Jour / nuit")).toBeInTheDocument();
    expect(screen.getAllByText(/^(Jour|Nuit)$/).length).toBeGreaterThan(0);
    const siteData = screen.getByRole("navigation", { name: "Données de ce site" });
    fireEvent.click(within(siteData).getByRole("button", { name: "Ouvrir les données en temps réel" }));
    expect(onOpenMode).toHaveBeenLastCalledWith("live");
    fireEvent.click(within(siteData).getByRole("button", { name: "Ouvrir les données historiques" }));
    expect(onOpenMode).toHaveBeenLastCalledWith("history");
  });

  it("hides live markers until a fresh connection is proven", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_company_sites",
        generated_at: "2026-12-05T18:00:00Z",
        workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
        source_state: { state: "READY", freshness: "STALE" },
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
    fireEvent.click(await screen.findByRole("button", { name: "Données en temps réel" }));
    expect(await screen.findByText(/aucune connexion fraîche/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Atelier Montréal" })).not.toBeInTheDocument();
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
    expect(screen.getAllByText(/Aucun marqueur fictif/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Atelier Montréal" })).not.toBeInTheDocument();
    expect(screen.getByText("Sites enregistrés").parentElement?.parentElement).toHaveTextContent("0");
  });

  it("renders the 3D Earth globe before the 2D activity map as the hero centerpiece", async () => {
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
        arcs: [{
          id: "arc-1",
          fromLat: 45.5017,
          fromLng: -73.5673,
          toLat: 43.6532,
          toLng: -79.3832,
          kind: "delivery",
        }],
      }),
    });

    render(<BusinessGlobalIntelligence />);

    const globe = await screen.findByLabelText("Test globe");
    const flatMap = screen.getByLabelText("Carte interactive des activités autorisées");
    expect(globe.compareDocumentPosition(flatMap) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
