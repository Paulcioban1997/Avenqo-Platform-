import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LiveDashboardPanel } from "@/components/dashboard/live-dashboard-panel";
import { LIVE_BI_COPY } from "@/lib/i18n/live-bi-copy";
import { LIVE_LABELS, liveEventLabel, liveStatusLabel } from "@/lib/i18n/live-labels";
import { LOCALES } from "@/lib/i18n/locales";

const { sessionIdentity } = vi.hoisted(() => ({
  sessionIdentity: { company: { id: "test-company" }, user: { id: "test-user" } },
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({ identity: sessionIdentity }),
}));

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: { children: React.ReactNode; href: string }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/components/global-intelligence/earth-globe", () => ({
  EarthGlobe: ({ markers, emptyMessage }: { markers: Array<{ name: string }>; emptyMessage: string }) => (
    <div data-testid="live-retail-globe">
      {markers.length === 0 ? emptyMessage : markers.map((marker) => <span key={marker.name}>{marker.name}</span>)}
    </div>
  ),
}));

function baseDashboard(overrides: Record<string, unknown> = {}) {
  return {
    company_id: sessionIdentity.company.id,
    actor_user_id: sessionIdentity.user.id,
    company_name: "Transport Express QC",
    currency: "CAD",
    window_days: 30,
    latest_seq_id: 2,
    live_status: "idle",
    is_live: false,
    freshness_label_fr: "En attente d'opérations réelles (non Live)",
    freshness_label_en: "Waiting for real operations (not Live)",
    last_sync_at: null,
    active_sectors: [{ sector_code: "transport_logistics", name_fr: "Transport et logistique", name_en: "Transport & Logistics" }],
    primary_sector: {
      sector_code: "transport_logistics",
      name_fr: "Transport et logistique",
      name_en: "Transport & Logistics",
      default_event_types: ["DeliveryCompleted", "SaleCreated", "PaymentSettled"],
    },
    company_sector_profile: {
      primary: { code: "transport", label_fr: "Transport", label_en: "Transport" },
      secondary: [{ code: "retail", label_fr: "Commerce", label_en: "Retail" }],
      recommended_modules: ["crm", "voice"],
      needs_confirmation: false,
    },
    kpis: [
      {
        key: "deliveries_completed",
        label_fr: "Livraisons complétées",
        label_en: "Completed Deliveries",
        unit: "count",
        value: 14,
        previous_value: 10,
        delta_percent: 40,
      },
    ],
    financial_lifecycle: {
      operations_count: 14,
      sales_recorded: 4200,
      invoices_issued: 3500,
      payment_authorized: 1000,
      payment_received: 1200,
      confirmed_bank_settlement: 2800,
      refunds: 0,
      expenses: 500,
    },
    series: [{ period: "2026-03-10", revenue: 100, settled: 80, events: 3 }],
    hourly_activity: [{ period: "2026-03-10T12:00:00Z", events: 2 }],
    comparisons: {
      hour: { events: 1, previous_events: 0, events_delta_percent: null, revenue: 10, previous_revenue: 0, revenue_delta_percent: null },
      day: { events: 4, previous_events: 2, events_delta_percent: 100, revenue: 40, previous_revenue: 20, revenue_delta_percent: 100 },
      week: { events: 14, previous_events: 10, events_delta_percent: 40, revenue: 400, previous_revenue: 300, revenue_delta_percent: 33.33 },
      month: { events: 40, previous_events: 30, events_delta_percent: 33.33, revenue: 1200, previous_revenue: 900, revenue_delta_percent: 33.33 },
    },
    distributions: {
      by_product_or_service: [{ key: "Livraison A", value: 3 }],
      by_event_type: [{ key: "DeliveryCompleted", value: 3 }],
      by_site: [{ key: "Montreal", value: 2 }],
      by_category: [{ key: "transport_logistics", value: 3 }],
    },
    recent_events: [],
    demo_events: [],
    sources: [
      {
        id: "s1",
        name: "Webhook TMS",
        mode: "webhook_api",
        provider: "custom_tms",
        connection_status: "waiting_events",
        is_live: false,
        freshness_label_fr: "En attente d'opérations réelles (non Live)",
        freshness_label_en: "Waiting for real events (not Live)",
        refresh_frequency_sec: 0,
        events_processed_count: 0,
        error_count: 0,
      },
    ],
    establishments: [],
    triggered_alerts: [],
    recommendations: [{ id: "r1", severity: "info", code: "no_real_ops", href: "/connections" }],
    module_links: [
      { module: "crm", href: "/crm" },
      { module: "connections", href: "/connections" },
    ],
    setup_assistant: { has_live_source: true, has_real_ops: false },
    demo_mode: { enabled: false, isolated: true, affects_kpis: false, accounting_writes: false, demo_event_count: 0 },
    open_dead_letters_count: 0,
    metrics: { avg_ingestion_latency_ms: 18.4, duplicates_prevented: 1, active_sse_connections: 1 },
    empty: false,
    ...overrides,
  };
}

describe("LiveDashboardPanel (professional live BI + offline queue + 44 locales)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders sector KPIs, charts, setup assistant, translated labels, and direct operation submission", async () => {
    const postBodies: Array<Record<string, unknown>> = [];
    let releaseRefresh: (() => void) | undefined;
    let holdRefresh = false;
    let failRefresh = false;

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input, options) => {
        const url = String(input);
        if (url.includes("/api/v1/live/stream")) {
          return new Response(null, { status: 204 });
        }
        if (url.includes("/api/v1/live/sectors")) {
          return Response.json({
            catalog: [
              { sector_code: "transport_logistics", name_fr: "Transport et logistique", name_en: "Transport & Logistics" },
              { sector_code: "hair_barbershop", name_fr: "Coiffure et barbershop", name_en: "Hair Salon & Barbershop" },
            ],
            company_sectors: [],
          });
        }
        if (url.includes("/api/v1/live/events") && options?.method === "POST") {
          postBodies.push(JSON.parse(String(options.body)));
          return Response.json({ duplicate: false, event: { id: "e1", seq_id: 1 } }, { status: 201 });
        }
        if (url.includes("/api/v1/live/dashboard")) {
          if (holdRefresh) await new Promise<void>((resolve) => { releaseRefresh = resolve; });
          if (failRefresh) return Response.json({ detail: "Test unavailable" }, { status: 503 });
          return Response.json(baseDashboard());
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);

    await screen.findByText("Données en temps réel");
    expect(screen.getByTestId("live-setup-assistant")).toBeInTheDocument();
    expect(screen.getByText("Livraisons complétées")).toBeInTheDocument();
    expect(screen.queryByText("Ventes enregistrées")).not.toBeInTheDocument();
    expect(screen.getByText(/\+40% vs période/i)).toBeInTheDocument();
    expect(screen.getByText(/Parcours financier/i)).toBeInTheDocument();
    expect(screen.getAllByText(liveEventLabel("DeliveryCompleted", "fr")).length).toBeGreaterThan(0);

    const refreshButton = screen.getByRole("button", { name: "Actualiser" });
    await waitFor(() => expect(refreshButton).toBeEnabled());
    holdRefresh = true;
    fireEvent.click(refreshButton);
    expect(refreshButton).toBeDisabled();
    expect(refreshButton).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("status")).toHaveTextContent("Actualisation");
    holdRefresh = false;
    releaseRefresh?.();
    await waitFor(() => expect(refreshButton).toBeEnabled());
    expect(screen.getByRole("status")).toHaveTextContent(/Actualisé à/);
    expect(screen.queryByText(/18.4 ms/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Retardé \(> 5 min\)/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Actualisation auto:/)).not.toBeInTheDocument();

    failRefresh = true;
    fireEvent.click(refreshButton);
    await screen.findByText("Test unavailable");
    expect(refreshButton).toBeEnabled();
    expect(screen.getByText("Livraisons complétées")).toBeInTheDocument();
    failRefresh = false;

    fireEvent.change(screen.getByPlaceholderText(/Service \/ Livraison/i), { target: { value: "Livraison #88" } });
    fireEvent.change(screen.getByPlaceholderText(/Montant \(optionnel\)/i), { target: { value: "350" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer l'opération/i }));

    await waitFor(() => {
      expect(postBodies).toHaveLength(1);
      expect(postBodies[0].product_or_service).toBe("Livraison #88");
      expect(postBodies[0].amount).toBe(350);
      expect(postBodies[0].expected_company_id).toBe(sessionIdentity.company.id);
      expect(postBodies[0].expected_user_id).toBe(sessionIdentity.user.id);
      expect(postBodies[0].is_demo).toBe(false);
    });
  });

  it("does not label a historical row as a live event and translates historical_import", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
        if (url.includes("/api/v1/live/sectors")) {
          return Response.json({
            catalog: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
            company_sectors: [],
          });
        }
        if (url.includes("/api/v1/live/dashboard")) {
          return Response.json(
            baseDashboard({
              company_name: "Archive QC",
              primary_sector: { sector_code: "retail", name_fr: "Commerce", name_en: "Retail", default_event_types: ["SaleCreated"] },
              active_sectors: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
              kpis: [],
              recent_events: [
                {
                  id: "hist-1",
                  seq_id: 1,
                  event_type: "SaleCreated",
                  sector_code: "retail",
                  source_mode: "file_import",
                  product_or_service: "Archive 2019",
                  occurred_at: "2019-06-01T12:00:00Z",
                  amount: 40,
                  currency: "CAD",
                  status: "validated",
                  out_of_order: false,
                  provenance: "historical_import",
                },
                {
                  id: "live-1",
                  seq_id: 2,
                  event_type: "SaleCreated",
                  sector_code: "retail",
                  source_mode: "direct_entry",
                  product_or_service: "Livraison du jour",
                  occurred_at: "2026-12-11T12:00:00Z",
                  amount: 20,
                  currency: "CAD",
                  status: "validated",
                  out_of_order: false,
                  provenance: "authenticated_direct_entry",
                },
              ],
              sources: [
                {
                  id: "dataset:1",
                  name: "Grand livre 2019",
                  mode: "file_import",
                  provider: "dataset_import",
                  connection_status: "historical_import",
                  is_live: true,
                  freshness_label_fr: "Importation historique statique (non Live)",
                  freshness_label_en: "Static historical import (not Live)",
                  refresh_frequency_sec: 0,
                  events_processed_count: 12,
                  error_count: 0,
                },
              ],
              empty: false,
            }),
          );
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByText("Grand livre 2019")).toBeInTheDocument();
    expect(screen.getByText(liveStatusLabel("historical_import", "fr"))).toBeInTheDocument();
    expect(screen.queryByText("historical_import")).not.toBeInTheDocument();
    expect(screen.getByText("Livraison du jour")).toBeInTheDocument();
    expect(screen.queryByText("Archive 2019")).not.toBeInTheDocument();
    expect(screen.queryByText(liveStatusLabel("LIVE", "fr"))).not.toBeInTheDocument();
  });

  it("shows empty-state configuration actions and isolates demo mode", async () => {
    const postBodies: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input, options) => {
        const url = String(input);
        if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
        if (url.includes("/api/v1/live/sectors")) {
          return Response.json({ catalog: [], company_sectors: [] });
        }
        if (url.includes("/api/v1/live/events") && options?.method === "POST") {
          postBodies.push(JSON.parse(String(options.body)));
          return Response.json({ duplicate: false, event: { id: "demo-1", seq_id: 9 } }, { status: 201 });
        }
        if (url.includes("/api/v1/live/dashboard")) {
          return Response.json(
            baseDashboard({
              kpis: [],
              recent_events: [],
              empty: true,
              setup_assistant: { has_live_source: false, has_real_ops: false },
              recommendations: [{ id: "r1", severity: "info", code: "no_live_source", href: "/connections" }],
            }),
          );
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByTestId("live-empty-state")).toBeInTheDocument();
    expect(screen.getByText(/Configurer les sources/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Mode démo/i }));
    expect(screen.getByTestId("live-demo-banner")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Service \/ Livraison/i), { target: { value: "Demo SKU" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer l'opération/i }));

    await waitFor(() => {
      expect(postBodies).toHaveLength(1);
      expect(postBodies[0].is_demo).toBe(true);
    });
  });

  it("keeps diagnostics (SSE / seq / ms) in a secondary section", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
        if (url.includes("/api/v1/live/sectors")) return Response.json({ catalog: [], company_sectors: [] });
        if (url.includes("/api/v1/live/dashboard")) return Response.json(baseDashboard());
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    await screen.findByText("Données en temps réel");
    expect(screen.queryByText(/seq #2/)).not.toBeInTheDocument();
    const diagnostics = screen.getByText(/Diagnostics techniques/i).closest("details");
    expect(diagnostics).toBeTruthy();
    fireEvent.click(within(diagnostics as HTMLElement).getByText(/Diagnostics techniques/i));
    expect(await screen.findByText("#2")).toBeInTheDocument();
  });

  it("hides live retail globe markers unless snapshot freshness is proven", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
      if (url.includes("/api/v1/live/sectors")) {
        return Response.json({
          catalog: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
          company_sectors: [],
        });
      }
      if (url.includes("/api/v1/live/dashboard")) {
        return Response.json(
          baseDashboard({
            is_live: true,
            empty: false,
            primary_sector: { sector_code: "retail", name_fr: "Commerce", name_en: "Retail", default_event_types: ["SaleCreated"] },
            active_sectors: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
            company_sector_profile: {
              primary: { code: "retail", label_fr: "Commerce", label_en: "Retail" },
              secondary: [],
              recommended_modules: ["retail"],
              needs_confirmation: false,
            },
            kpis: [],
          }),
        );
      }
      if (url.includes("/api/v1/global-intelligence/snapshot")) {
        expect(url).toContain("mode=live");
        expect(url).not.toContain("mode=global");
        return Response.json({
          source_state: { freshness: "STALE" },
          markers: [{ id: "site-1", name: "Boutique stale", latitude: 45.5, longitude: -73.6 }],
        });
      }
      return Response.json({});
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByTestId("live-retail-view")).toBeInTheDocument();
    expect(await screen.findByText("Aucun établissement n’a de coordonnées enregistrées.")).toBeInTheDocument();
    expect(screen.queryByText("Boutique stale")).not.toBeInTheDocument();
  });

  it("shows live retail globe markers when snapshot freshness is SYNCED", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
        if (url.includes("/api/v1/live/sectors")) {
          return Response.json({
            catalog: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
            company_sectors: [],
          });
        }
        if (url.includes("/api/v1/live/dashboard")) {
          return Response.json(
            baseDashboard({
              is_live: true,
              empty: false,
              primary_sector: { sector_code: "retail", name_fr: "Commerce", name_en: "Retail", default_event_types: ["SaleCreated"] },
              active_sectors: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
              kpis: [],
            }),
          );
        }
        if (url.includes("/api/v1/global-intelligence/snapshot")) {
          return Response.json({
            source_state: { freshness: "SYNCED" },
            markers: [{ id: "site-1", name: "Boutique fraîche", latitude: 45.5, longitude: -73.6 }],
          });
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByText("Boutique fraîche")).toBeInTheDocument();
  });

  it("provides full 44-locale coverage for LiveBiCopy and LiveLabels", () => {
    expect(LOCALES).toHaveLength(44);
    for (const loc of LOCALES) {
      const copy = LIVE_BI_COPY[loc.code];
      expect(copy).toBeDefined();
      expect(copy.liveModeBtn.trim().length).toBeGreaterThan(1);
      expect(copy.liveHeaderTitle.trim().length).toBeGreaterThan(2);
      expect(copy.setupAssistantTitle.trim().length).toBeGreaterThan(3);
      expect(copy.demoBanner.trim().length).toBeGreaterThan(10);
      const labels = LIVE_LABELS[loc.code];
      expect(labels).toBeDefined();
      expect(labels.SaleCreated.trim().length).toBeGreaterThan(2);
      expect(labels.historical_import.trim().length).toBeGreaterThan(2);
      expect(labels.LIVE.trim().length).toBeGreaterThan(1);
    }
  });

  it("clearly distinguishes Paiements reçus from Encaisse bancaire confirmée in the financial funnel", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/v1/live/dashboard")) {
          return Response.json(
            baseDashboard({
              financial_lifecycle: {
                operations_count: 14,
                sales_recorded: 4200,
                invoices_issued: 3500,
                payment_authorized: 1000,
                payment_received: 985,
                confirmed_bank_settlement: 0,
                refunds: 0,
                expenses: 500,
              },
            }),
          );
        }
        return Response.json({ source_state: { freshness: "SYNCED" }, markers: [] });
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByText("Paiements reçus")).toBeInTheDocument();
    expect(screen.getByText("Encaisse bancaire confirmée")).toBeInTheDocument();
    expect(screen.getByText(/985/)).toBeInTheDocument();
    expect(screen.getByText(/événements de paiement transmis/i)).toBeInTheDocument();
  });
});
