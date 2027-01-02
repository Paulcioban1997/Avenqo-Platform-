import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BusinessGlobalIntelligence } from "@/components/global-intelligence/business-global-intelligence";

const apiFetch = vi.hoisted(() => vi.fn());

vi.mock("@/lib/api-request", () => ({ apiFetch }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
const capturedFocusTargets: Array<unknown> = [];

vi.mock("@/components/global-intelligence/earth-globe", () => ({
  EarthGlobe: ({ markers, onSelect, emptyMessage, focusTarget }: {
    markers: Array<{ id: string; name: string }>;
    onSelect?: (marker: unknown) => void;
    emptyMessage: string;
    focusTarget?: unknown;
  }) => {
    capturedFocusTargets.push(focusTarget ?? null);
    return (
      <div data-testid="test-earth-globe" aria-label="Test globe">
        {markers.length === 0 && <p>{emptyMessage}</p>}
        {markers.map((marker) => (
          <button key={marker.id} type="button" onClick={() => onSelect?.(marker)}>
            {marker.name}
          </button>
        ))}
      </div>
    );
  },
}));
vi.mock("@/components/global-intelligence/urban-satellite-view", () => ({
  UrbanSatelliteView: ({ city, country, onBackToWorld }: {
    city: string | null;
    country: string;
    onBackToWorld: () => void;
  }) => (
    <div data-testid="urban-satellite-view">
      <span>{city} / {country}</span>
      <button type="button" onClick={onBackToWorld}>Retour au monde</button>
    </div>
  ),
}));

describe("Unified Cosmic Global Intelligence (Maquettes A/B/C)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    capturedFocusTargets.length = 0;
  });

  it("renders exactly two tabs, no second TenantActivityMap, and exclusive dataset selector", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_authorized_geography",
        generated_at: "2026-12-23T06:00:00Z",
        workspace: { industry: "Transport", timezone: "America/Toronto", city: "Montréal", country: "CA" },
        available_datasets: [
          { id: "ds-jl", name: "delivery_jl.csv", rows_count: 31415, status: "ready", dataset_kind: "delivery" },
          { id: "ds-ss", name: "Superstore-utf8.csv", rows_count: 9994, status: "ready", dataset_kind: "commerce" },
        ],
        selected_dataset: {
          id: "ds-jl",
          name: "delivery_jl.csv",
          rows_count: 31415,
          valid_coords_count: 31415,
          dataset_kind: "delivery",
        },
        summary_kpis: [
          { key: "rows_imported", label: "Lignes importées", value: 31415, kind: "count" },
          { key: "valid_coords", label: "Coordonnées valides", value: 31415, kind: "count" },
          { key: "source_type", label: "Source", value: "Fichier importé", kind: "text" },
          { key: "period_span", label: "Période", value: "À confirmer", kind: "text" },
        ],
        markers: [{
          id: "ds:ds-jl:deliveries:CN:jilin",
          name: "Jilin",
          city: "Jilin",
          country: "Chine",
          region: "Jilin",
          timezone: "Asia/Shanghai",
          latitude: 43.84,
          longitude: 126.55,
          layer: "deliveries",
          operations_count: 31415,
          source_dataset: "delivery_jl.csv",
        }],
        operations: {
          items: [{
            id: "op-1",
            reference: "DLV-8F3A21",
            occurred_at: "2024-12-28T10:14:00Z",
            city: "Jilin",
            country: "Chine",
            timezone: "Asia/Shanghai",
            status: "Livrée",
            operation_type: "Livraison (historique)",
            amount: null,
            currency: null,
            latitude: 43.84,
            longitude: 126.55,
          }],
          total: 31415,
          page: 1,
          page_size: 20,
          has_more: true,
        },
      }),
    });

    render(<BusinessGlobalIntelligence />);

    const historyTab = await screen.findByTestId("global-tab-history");
    const liveTab = screen.getByTestId("global-tab-live");
    expect(historyTab).toHaveAttribute("aria-pressed", "true");
    expect(liveTab).toHaveAttribute("aria-pressed", "false");

    // Second redundant map is permanently deleted
    expect(screen.queryByLabelText("Carte interactive des activités autorisées")).not.toBeInTheDocument();

    // Jilin is Chine / Asia/Shanghai — NEVER Canada
    expect(await screen.findByText("Jilin · Chine")).toBeInTheDocument();
    expect(screen.getAllByText("Asia/Shanghai").length).toBeGreaterThan(0);

    // Click marker -> transitions IN-PLACE to UrbanSatelliteView with Back to world
    fireEvent.click(within(screen.getByTestId("test-earth-globe")).getByRole("button", { name: "Jilin" }));
    expect(await screen.findByTestId("urban-satellite-view")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retour au monde/i }));
    expect(await screen.findByTestId("test-earth-globe")).toBeInTheDocument();
  });

  it("explores a new geographic location without injecting business events", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_authorized_geography",
        generated_at: "2026-12-23T06:00:00Z",
        workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montreal", country: "Canada" },
        source_state: { state: "READY", freshness: "STALE", is_live: false },
        available_connectors: [], markers: [],
        operations: { items: [], total: 0, page: 1, page_size: 20, has_more: false },
      }),
    });
    render(<BusinessGlobalIntelligence />);
    const explorer = await screen.findByTestId("world-place-explorer");
    fireEvent.change(within(explorer).getByLabelText("Latitude"), {target: {value: "-33.45"}});
    fireEvent.change(within(explorer).getByLabelText("Longitude"), {target: {value: "-70.66"}});
    fireEvent.click(within(explorer).getByRole("button", {name: /Aller aux coordonn/}));
    const inspector = await screen.findByTestId("world-exploration-inspector");
    expect(inspector).toHaveTextContent("-33.45000, -70.66000");
    expect(screen.getByTestId("urban-satellite-view")).toBeInTheDocument();
    expect(apiFetch.mock.calls.some(([url]) => String(url).includes("/places/search"))).toBe(false);
    fireEvent.click(within(inspector).getByRole("button", {name: "Retour au monde"}));
    expect(screen.queryByTestId("world-exploration-inspector")).not.toBeInTheDocument();
    expect(screen.getByTestId("test-earth-globe")).toBeInTheDocument();
  });

  it("shows honest non-live banner in Real-time tab when no connector stream is connected", async () => {
    apiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        scope: "tenant_authorized_geography",
        generated_at: "2026-12-23T06:00:00Z",
        workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
        source_state: { state: "READY", freshness: "STALE", is_live: false },
        available_connectors: [],
        markers: [],
        operations: { items: [], total: 0, page: 1, page_size: 20, has_more: false },
      }),
    });

    render(<BusinessGlobalIntelligence />);
    fireEvent.click(await screen.findByTestId("global-tab-live"));
    expect(await screen.findByTestId("live-honest-banner")).toHaveTextContent(/Aucun flux temps réel connecté/);
  });

  it("opens the in-place Company Location modal instead of redirecting to legal-profile", async () => {
    apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/company-location")) {
        return {
          ok: true,
          json: async () => ({
            company_name: "Demo Co",
            street: null,
            city: null,
            province_state: null,
            postal_code: null,
            country: "Canada",
            latitude: null,
            longitude: null,
            timezone: "America/Toronto",
            location_precision: null,
            geocoding_source: null,
            geolocation_status: "saved",
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          scope: "tenant_authorized_geography",
          generated_at: "2026-12-23T06:00:00Z",
          workspace: { industry: "Retail", timezone: "America/Toronto", city: null, country: "Canada" },
          markers: [],
          operations: { items: [], total: 0, page: 1, page_size: 20, has_more: false },
        }),
      };
    });

    render(<BusinessGlobalIntelligence />);
    const openBtn = await screen.findByTestId("open-company-location-btn");
    fireEvent.click(openBtn);
    expect(await screen.findByTestId("company-location-modal")).toBeInTheDocument();
    await waitFor(() => expect(apiFetch).toHaveBeenCalledWith("/api/v1/global-intelligence/company-location", expect.anything()));
  });

  it("synchronously updates Live KPIs and Flux des opérations on incoming SSE events", async () => {
    const encoder = new TextEncoder();
    const ssePayload = [
      'id: 42',
      'event: activity',
      `data: ${JSON.stringify({
        id: "sse-evt-tokyo-1",
        seq_id: 42,
        event_type: "PaymentReceived",
        wave_kind: "payment",
        amount: 985,
        currency: "USD",
        status: "validated",
        provenance: "shopify_webhook",
        occurred_at: "2026-12-23T07:45:00Z",
        payload: { reference: "ORD-TOKYO-42" },
        geo: { city: "Tokyo", country: "Japon", timezone: "Asia/Tokyo", latitude: 35.6762, longitude: 139.6503 },
      })}`,
      "",
      "",
    ].join("\n");

    apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/stream")) {
        return {
          ok: true,
          body: new ReadableStream({
            start(controller) {
              controller.enqueue(encoder.encode(ssePayload));
              controller.close();
            },
          }),
        };
      }
      return {
        ok: true,
        json: async () => ({
          scope: "tenant_authorized_geography",
          generated_at: "2026-12-23T07:40:00Z",
          workspace: { industry: "Retail", timezone: "America/Toronto", city: "Montréal", country: "Canada" },
          source_state: { state: "READY", freshness: "LIVE", is_live: true },
          summary_kpis: [
            { key: "orders", label: "Commandes", value: 0, kind: "count" },
            { key: "deliveries", label: "Livraisons en cours", value: 0, kind: "count" },
            { key: "payments", label: "Paiements confirmés", value: 0, kind: "count" },
            { key: "last_event", label: "Dernier événement", value: null, kind: "timestamp" },
          ],
          markers: [],
          operations: { items: [], total: 0, page: 1, page_size: 20, has_more: false },
        }),
      };
    });

    render(<BusinessGlobalIntelligence />);
    fireEvent.click(await screen.findByTestId("global-tab-live"));
    expect(await screen.findByText("ORD-TOKYO-42")).toBeInTheDocument();
    expect(screen.getByText("1 lignes")).toBeInTheDocument();
    const paymentsCard = screen.getByText("Paiements confirmés").closest("div")?.parentElement;
    expect(paymentsCard).toHaveTextContent("1");
    // Incoming SSE activity must NEVER hijack the globe camera / re-issue focusTarget
    expect(capturedFocusTargets.every((target) => target === null)).toBe(true);
  });
});

