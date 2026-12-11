import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LiveDashboardPanel } from "@/components/dashboard/live-dashboard-panel";
import { LIVE_BI_COPY } from "@/lib/i18n/live-bi-copy";
import { LOCALES } from "@/lib/i18n/locales";

const { sessionIdentity } = vi.hoisted(() => ({
  sessionIdentity: { company: { id: "test-company" }, user: { id: "test-user" } },
}));

vi.mock("@/lib/session-context", () => ({
  useSession: () => ({ identity: sessionIdentity }),
}));

describe("LiveDashboardPanel (Mode Live BI + Offline Queue + 44 Locales)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders live sector KPIs, financial funnel, honest idle status, and direct operation submission", async () => {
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
          return Response.json({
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
            active_sectors: [{ sector_code: "transport_logistics", name_fr: "Transport et logistique", name_en: "Transport & Logistics" }],
            primary_sector: {
              sector_code: "transport_logistics",
              name_fr: "Transport et logistique",
              name_en: "Transport & Logistics",
              default_event_types: ["DeliveryCompleted", "SaleCreated", "PaymentSettled"],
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
            series: [],
            recent_events: [],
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
            open_dead_letters_count: 0,
            metrics: { avg_ingestion_latency_ms: 18.4, duplicates_prevented: 1, active_sse_connections: 1 },
          });
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);

    await screen.findByText("Moteur d'Intelligence Temps Réel");
    expect(screen.getAllByText(/En attente d'opérations réelles \(non Live\)/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Livraisons complétées")).toBeInTheDocument();
    expect(screen.queryByText("Ventes enregistrées")).not.toBeInTheDocument();
    expect(screen.queryByText("Recorded Sales")).not.toBeInTheDocument();
    expect(screen.getByText("+40% vs N-1")).toBeInTheDocument();
    expect(screen.getByText(/Chaîne de vérité financière/i)).toBeInTheDocument();
    const refreshButton = screen.getByRole("button", { name: "Actualiser" });
    await waitFor(() => expect(refreshButton).toBeEnabled());
    holdRefresh = true;
    fireEvent.click(refreshButton);
    expect(refreshButton).toBeDisabled();
    expect(refreshButton).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("status")).toHaveTextContent("Actualisation en cours");
    holdRefresh = false;
    releaseRefresh?.();
    await waitFor(() => expect(refreshButton).toBeEnabled());
    expect(screen.getByRole("status")).toHaveTextContent(/Données actualisées à.*Requête/);
    expect(screen.queryByText(/18.4 ms/)).not.toBeInTheDocument();
    // A failed refresh must finish visibly and preserve the previously read KPIs.
    failRefresh = true;
    fireEvent.click(refreshButton);
    await screen.findByText("Test unavailable");
    expect(refreshButton).toBeEnabled();
    expect(screen.getByText("Livraisons complétées")).toBeInTheDocument();
    failRefresh = false;

    // Direct Mode C submission
    fireEvent.change(screen.getByPlaceholderText(/Service \/ Livraison/i), { target: { value: "Livraison #88" } });
    fireEvent.change(screen.getByPlaceholderText(/Montant \(optionnel\)/i), { target: { value: "350" } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer l'opération Live/i }));

    await waitFor(() => {
      expect(postBodies).toHaveLength(1);
      expect(postBodies[0].product_or_service).toBe("Livraison #88");
      expect(postBodies[0].amount).toBe(350);
      expect(postBodies[0].expected_company_id).toBe(sessionIdentity.company.id);
      expect(postBodies[0].expected_user_id).toBe(sessionIdentity.user.id);
    });
  });

  it("does not label a historical row as a live event", async () => {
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
          return Response.json({
            company_id: sessionIdentity.company.id,
            actor_user_id: sessionIdentity.user.id,
            company_name: "Archive QC",
            currency: "CAD",
            window_days: 30,
            latest_seq_id: 2,
            live_status: "idle",
            is_live: false,
            freshness_label_fr: "Importation historique statique (non Live)",
            freshness_label_en: "Static historical import (not Live)",
            active_sectors: [{ sector_code: "retail", name_fr: "Commerce", name_en: "Retail" }],
            primary_sector: { sector_code: "retail", name_fr: "Commerce", name_en: "Retail", default_event_types: ["SaleCreated"] },
            kpis: [],
            financial_lifecycle: {
              operations_count: 0, sales_recorded: 0, invoices_issued: 0, payment_authorized: 0,
              payment_received: 0, confirmed_bank_settlement: 0, refunds: 0, expenses: 0,
            },
            series: [],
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
            establishments: [],
            triggered_alerts: [],
            open_dead_letters_count: 0,
            metrics: { avg_ingestion_latency_ms: 0, duplicates_prevented: 0, active_sse_connections: 0 },
          });
        }
        return Response.json({});
      }),
    );

    render(<LiveDashboardPanel locale="fr" />);
    expect(await screen.findByText("Grand livre 2019")).toBeInTheDocument();
    expect(screen.getByText("historical_import")).toBeInTheDocument();
    expect(screen.getByText("Livraison du jour")).toBeInTheDocument();
    expect(screen.queryByText("Archive 2019")).not.toBeInTheDocument();
    expect(screen.queryByText("LIVE")).not.toBeInTheDocument();
  });

  it("provides full 44-locale coverage for LiveBiCopy", () => {
    expect(LOCALES).toHaveLength(44);
    for (const loc of LOCALES) {
      const copy = LIVE_BI_COPY[loc.code];
      expect(copy).toBeDefined();
      expect(copy.liveModeBtn.trim().length).toBeGreaterThan(2);
      expect(copy.liveHeaderTitle.trim().length).toBeGreaterThan(3);
    }
  });
});
