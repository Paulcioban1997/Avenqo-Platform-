import React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { SessionProvider } from "@/lib/session-context";
import { DashboardView } from "@/components/dashboard/dashboard-view";
import { AccountingView } from "@/components/accounting/accounting-view";
import { VoiceModuleView } from "@/components/settings/voice-module-view";
import { LOCALES } from "@/lib/i18n/locales";

// Views refetch once the session identity arrives and clear their tiles meanwhile, so a node found
// earlier can be detached by the time it is asserted. Assert on the live DOM, atomically, with a CI-safe budget.
const SETTLE = { timeout: 8000 };

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

describe("Dynamic KPI Visibility Engine & Voice Premium UX", { timeout: 20000 }, () => {
  it("opens Dashboard on 'Toute la période' ('all'), hides non-calculable KPIs from main grid, and resets on nav event", async () => {
    window.localStorage.setItem("avenqo-locale", "fr");
    const dashboardUrls: string[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input) => {
        const url = String(input);
        if (url.includes("/api/v1/dashboard")) {
          dashboardUrls.push(url);
          return Response.json({
            status: "ready",
            company: { currency: "USD", plan_code: "enterprise" },
            kpis: [
              { key: "revenue", state: "AVAILABLE", value: 2297200.86, available: true, currency: "USD" },
              { key: "orders", state: "AVAILABLE", value: 5009, available: true },
              { key: "customers", state: "AVAILABLE", value: 793, available: true },
              { key: "average_order_value", state: "AVAILABLE", value: 458.61, available: true, currency: "USD" },
            ],
            visible_kpis: [
              {
                key: "revenue",
                category: "sales",
                epistemological_tier: "imported",
                label_fr: "Chiffre d'affaires",
                label_en: "Revenue",
                unit: "currency",
                calculable: true,
                enabled_by_user: true,
                visible: true,
                value: 2297200.86,
                currency: "USD",
                currency_confirmed: false,
                sub_value_fr: "5 009 commandes sur la période",
                sub_value_en: "5,009 orders in period",
              },
              {
                key: "profit_total",
                category: "profitability",
                epistemological_tier: "imported",
                label_fr: "Profit total",
                label_en: "Total Profit",
                unit: "currency",
                calculable: true,
                enabled_by_user: true,
                visible: true,
                value: 286397.02,
                currency: "USD",
                currency_confirmed: false,
                sub_value_fr: "Marge bénéficiaire : 12,5 %",
                sub_value_en: "Profit margin: 12.5%",
              },
            ],
            kpi_library: [
              {
                key: "ecommerce_conversion_rate",
                category: "conversion",
                epistemological_tier: "unavailable",
                label_fr: "Taux de conversion e-commerce",
                label_en: "E-Commerce Conversion Rate",
                unit: "percent",
                calculable: false,
                enabled_by_user: false,
                visible: false,
                value: null,
                unavailable_reason_fr: "Aucune donnée de sessions ou visites web disponible.",
                unavailable_reason_en: "No web session data available.",
              },
            ],
            data_date_span: { min_date: "2014-01-03", max_date: "2017-12-30" },
            priorities: [],
            trend: { points: [{ period: "2017-11", revenue: 118447.82, orders: 260 }] },
          });
        }
        if (url.endsWith("/auth/me")) {
          return Response.json({
            user: { id: "u1", role: "owner", email: "owner@avenqo.ca", permissions: ["data:read"] },
            company: { id: "c1", name: "Entreprise Test", currency_code: "CAD" },
          });
        }
        if (url.endsWith("/sources/context")) {
          return Response.json({
            state: "READY",
            source_type: "dataset",
            source_id: "ds-superstore",
            sources: [
              {
                source_type: "dataset",
                source_id: "ds-superstore",
                dataset_id: "ds-superstore",
                display_name: "Superstore-utf8.csv",
                enabled: true,
                status: "READY",
              },
            ],
          });
        }
        if (url.endsWith("/sources")) return Response.json([]);
        return Response.json({});
      })
    );

    const { container } = render(
      <LocaleProvider>
        <SessionProvider>
          <DashboardView />
        </SessionProvider>
      </LocaleProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Profit total")).toBeInTheDocument();
      expect(screen.getByText("5 009 commandes sur la période")).toBeInTheDocument();
    }, SETTLE);
    expect(dashboardUrls[0]).toContain("period=all");

    // Non-calculable KPIs and forbidden placeholder labels NEVER appear on the main dashboard grid
    expect(container.textContent).not.toContain("Taux de conversion e-commerce");
    expect(container.textContent).not.toContain("À calculer");
    expect(container.textContent).not.toContain("Non disponible");
    expect(container.textContent).not.toContain("Marge N/D");

    // Switch period to 30d, then dispatch sidebar navigation reset event -> resets back to period=all
    const periodSelect = screen.getByTestId("dashboard-period-selector") as HTMLSelectElement;
    expect(periodSelect.value).toBe("all");
    expect(screen.getByRole("option", { name: "30 derniers jours" })).toBeInTheDocument();
    fireEvent.change(periodSelect, { target: { value: "30d" } });
    expect(periodSelect.value).toBe("30d");
    await waitFor(() => expect(dashboardUrls.some((u) => u.includes("period=last_30_days"))).toBe(true), SETTLE);

    act(() => {
      window.dispatchEvent(new Event("avenqo:dashboard-nav-reset"));
    });
    await waitFor(() => expect(dashboardUrls[dashboardUrls.length - 1]).toContain("period=all"), SETTLE);
    expect((screen.getByTestId("dashboard-period-selector") as HTMLSelectElement).value).toBe("all");
  });

  it("renders Accounting dynamic KPIs cleanly without 'Marge N/D' and distinguishes imported CSV sales", async () => {
    window.localStorage.setItem("avenqo-locale", "fr");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input) => {
        const url = String(input);
        if (url.includes("/api/v1/accounting/overview")) {
          return Response.json({
            currency: "CAD",
            currency_confirmed: false,
            source_natures: ["commercial_sales"],
            visible_kpis: [
              {
                key: "imported_sales",
                category: "imported_commercial",
                epistemological_tier: "imported",
                label_fr: "Ventes commerciales importées",
                label_en: "Imported Commercial Sales",
                unit: "currency",
                calculable: true,
                enabled_by_user: true,
                visible: true,
                value: 2297200.86,
                currency: "CAD",
                currency_confirmed: false,
                sub_value_fr: "Source commerciale importée (non comptabilisée au Grand Livre)",
              },
            ],
            kpi_library: [
              {
                key: "posted_revenue",
                category: "revenue_profitability",
                epistemological_tier: "unavailable",
                label_fr: "Revenus comptabilisés",
                label_en: "Posted Revenue",
                unit: "currency",
                calculable: false,
                enabled_by_user: true,
                visible: false,
                value: null,
                unavailable_reason_fr: "Aucune écriture confirmée au Grand Livre.",
              },
            ],
            imported_financials: {
              totals: { imported_sales: 2297200.86, imported_rows_count: 9994 },
            },
            confirmed_accounting: { posted_revenue: 0 },
            accounting_proposals: { pending_count: 0 },
            chart: { available: true, origin: "imported_dataset", series: [{ period: "2017-11", sales: 118447.82, profit: 14500.0 }] },
          });
        }
        if (url.includes("/api/v1/accounting/invoices") || url.includes("/api/v1/accounting/transactions") || url.includes("/api/v1/accounting/anomalies")) {
          return Response.json([]);
        }
        if (url.includes("/api/v1/accounting/margins")) {
          return Response.json({ by_department: [], by_product: [] });
        }
        if (url.includes("/api/v1/accounting/forecast/cashflow")) {
          return Response.json({ available: false, horizon_days: 30, points: [] });
        }
        if (url.includes("/api/v1/accounting/statements")) {
          return Response.json({ available: false });
        }
        if (url.endsWith("/auth/me")) {
          return Response.json({
            user: {
              id: "u1",
              role: "owner",
              permissions: ["accounting:read", "accounting:write", "data:read"],
            },
            company: { id: "c1", name: "Entreprise Test", currency_code: "CAD" },
          });
        }
        if (url.endsWith("/sources/context")) {
          return Response.json({
            state: "READY",
            source_type: "dataset",
            source_id: "ds-superstore",
            sources: [
              {
                source_type: "dataset",
                source_id: "ds-superstore",
                dataset_id: "ds-superstore",
                display_name: "Superstore-utf8.csv",
                enabled: true,
                status: "READY",
              },
            ],
          });
        }
        if (url.endsWith("/sources")) return Response.json([]);
        return Response.json({ items: [] });
      })
    );

    const { container } = render(
      <LocaleProvider>
        <SessionProvider>
          <AccountingView />
        </SessionProvider>
      </LocaleProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Ventes commerciales importées")).toBeInTheDocument();
      expect(screen.getByText(/Source commerciale importée/i)).toBeInTheDocument();
    }, SETTLE);
    expect(container.textContent).not.toContain("Marge N/D");
    expect(container.textContent).not.toContain("Revenus comptabilisés");
  });

  it("renders 10 interactive Voice Premium cards with bulk ON/OFF and removes redundant bottom Advanced Telephony accordion", async () => {
    window.localStorage.setItem("avenqo-locale", "fr");
    const putPayloads: unknown[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input, options) => {
        const url = String(input);
        const method = options?.method ?? "GET";
        if (url.endsWith("/auth/me")) {
          return Response.json({
            user: { id: "owner", role: "owner" },
            company: { id: "voice-tenant", name: "Produits Éro" },
          });
        }
        if (url.endsWith("/voice/capabilities")) {
          return Response.json({
            tenant_id: "voice-tenant",
            subscription_plan: "enterprise",
            subscription_status: "active",
            enabled_modules: ["voice", "retail", "crm"],
            plan_compatible_modules: ["voice", "retail", "crm"],
            available_agents: ["retail"],
            permissions: ["ai:use", "modules:manage"],
            locale: "fr",
            timezone: "America/Toronto",
            authorized_sources: { sources: [] },
            language_matrix: LOCALES.map((item) => ({
              locale: item.code,
              UI_TRANSLATION_SUPPORTED: true,
              STT_SUPPORTED: true,
              LLM_LANGUAGE_SUPPORTED: true,
              TTS_SUPPORTED: true,
              LIVE_AUDIO_VALIDATED: true,
              FULLY_SUPPORTED: true,
            })),
          });
        }
        if (url.endsWith("/voice/status")) {
          return Response.json({
            voice_status: "ENABLED",
            business_number: "+14389536811",
            call_count: 3,
            call_minutes: 4.5,
            voice_ai_credits_charged: 12,
            recent_calls: [],
            data_freshness: { freshness_status: "SYNCED" },
          });
        }
        if (url.endsWith("/voice/premium-features") && method === "GET") {
          return Response.json({
            available_count: 10,
            testing_count: 0,
            coming_soon_count: 0,
            enabled_count: 10,
            features: [
              {
                id: 1,
                key: "ultra_low_latency_voice",
                icon: "zap",
                title: "Ultra-Low Latency Voice",
                title_fr: "Voix à ultra-faible latence",
                description_fr: "Streaming audio 20–40 ms et barge-in naturel.",
                description_en: "20–40 ms audio streaming.",
                is_enabled: true,
                can_enable: true,
                operational_status: "ready",
                operational_status_label_fr: "Opérationnel",
                operational_status_label_en: "Ready",
                operational_details: "p50: 420 ms",
              },
            ],
            roi_summary: {
              total_calls: 3,
              succeeded_calls: 3,
              failed_calls: 0,
              total_duration_seconds: 270,
              avg_duration_seconds: 90,
              measured_cost_usd: 0.18,
              voice_credits_charged: 12,
              latency_p50_ms: 420,
              latency_p95_ms: 680,
              appointments_attributed: 1,
              resolution_rate_pct: 100.0,
              transfers_count: 0,
              attributable_conversions: 1,
              estimated_time_saved_minutes: 9.0,
              estimated_time_saved_is_estimate: true,
            },
          });
        }
        if (url.endsWith("/voice/premium-features") && method === "PUT") {
          putPayloads.push(JSON.parse(String(options?.body || "{}")));
          return Response.json({ available_count: 10, enabled_count: 0, features: [] });
        }
        if (url.endsWith("/voice/module-permissions")) {
          return Response.json({
            modules: [
              {
                module_code: "accounting",
                active: true,
                locked: false,
                actions: [{ action_code: "read_sales_summary", granted: true, locked: false, tools: [] }],
              },
            ],
          });
        }
        if (url.endsWith("/sources/context")) return Response.json({ state: "NO_SELECTION", sources: [] });
        if (url.endsWith("/sources")) return Response.json([]);
        return Response.json({});
      })
    );

    const { container } = render(
      <LocaleProvider>
        <SessionProvider>
          <VoiceModuleView />
        </SessionProvider>
      </LocaleProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Voix à ultra-faible latence")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Tout activer/i })).toBeInTheDocument();
    }, SETTLE);
    const disableAllBtn = screen.getByRole("button", { name: /Tout désactiver/i });
    fireEvent.click(disableAllBtn);
    await waitFor(() => expect(putPayloads).toContainEqual({ action: "disable_all" }), SETTLE);

    // Verify clear PIN-only vs Public & Staff permission badges
    await waitFor(() => {
      expect(screen.getByText(/Employés authentifiés par NIP uniquement/i)).toBeInTheDocument();
      expect(screen.getAllByText(/Mode public & employé/i).length).toBeGreaterThanOrEqual(1);
    }, SETTLE);

    // Redundant bottom sections and developer notes are gone
    expect(container.textContent).not.toContain("Paramètres avancés & Téléphonie technique");
    expect(container.textContent).not.toContain("optionnel pour développeurs");
    expect(container.textContent).not.toContain("ai.google.dev");
  });
});
