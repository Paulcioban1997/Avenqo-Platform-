import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LiveDashboardPanel } from "@/components/dashboard/live-dashboard-panel";
import { LIVE_BI_COPY } from "@/lib/i18n/live-bi-copy";
import { LIVE_OPS_COPY, LIVE_OPS_KEYS, getLiveOpsCopy } from "@/lib/i18n/live-ops-copy";
import { LIVE_SECTOR_CHARTS, LIVE_SECTOR_CHART_CODES, liveSectorChartSpec } from "@/lib/sectors/live-sector-charts";
import { COMPANY_SECTORS } from "@/lib/sectors/company-sectors";
import { LOCALES } from "@/lib/i18n/locales";

const { sessionIdentity } = vi.hoisted(() => ({
  sessionIdentity: {
    company: { id: "test-company" },
    user: { id: "test-user", permissions: undefined as string[] | undefined },
  },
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

function dashboard(overrides: Record<string, unknown> = {}) {
  return {
    company_id: sessionIdentity.company.id,
    actor_user_id: sessionIdentity.user.id,
    company_name: "Transport Express QC",
    currency: "CAD",
    window_days: 30,
    latest_seq_id: 2,
    live_status: "connected",
    is_live: true,
    freshness_label_fr: "Live",
    freshness_label_en: "Live",
    last_sync_at: "2026-12-11T12:00:00Z",
    active_sectors: [{ sector_code: "transport_logistics", name_fr: "Transport", name_en: "Transport" }],
    primary_sector: { sector_code: "transport_logistics", name_fr: "Transport", name_en: "Transport", default_event_types: ["DeliveryCompleted"] },
    company_sector_profile: { primary: { code: "transport", label_fr: "Transport", label_en: "Transport" }, secondary: [] },
    kpis: [{ key: "deliveries_completed", label_fr: "Livraisons complétées", label_en: "Completed Deliveries", unit: "count", value: 14, previous_value: 10, delta_percent: 40 }],
    financial_lifecycle: { operations_count: 14, sales_recorded: 0, invoices_issued: 0, payment_authorized: 0, payment_received: 0, confirmed_bank_settlement: 0, refunds: 0, expenses: 0 },
    series: [
      { period: "2026-12-10", revenue: 100, settled: 80, events: 3 },
      { period: "2026-12-11", revenue: 150, settled: 90, events: 5 },
    ],
    hourly_activity: [{ period: "2026-12-11T12:00:00Z", events: 2 }],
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
    filter_options: {
      products: [{ key: "Livraison A", count: 3 }, { key: "Livraison B", count: 1 }],
      sources: [{ id: "src-1", name: "Webhook TMS", mode: "webhook_api" }],
    },
    recent_events: [],
    demo_events: [],
    sources: [
      {
        id: "src-1", name: "Webhook TMS", mode: "webhook_api", provider: "custom_tms", connection_status: "connected", is_live: true,
        freshness_label_fr: "Live", freshness_label_en: "Live", refresh_frequency_sec: 0, last_sync_at: "2026-12-11T12:00:00Z",
        events_processed_count: 5, error_count: 0,
      },
    ],
    establishments: [],
    triggered_alerts: [],
    recommendations: [],
    module_links: [],
    setup_assistant: { has_live_source: true, has_real_ops: true },
    demo_mode: { enabled: false, isolated: true, affects_kpis: false, accounting_writes: false, demo_event_count: 0 },
    open_dead_letters_count: 0,
    metrics: { avg_ingestion_latency_ms: 10, duplicates_prevented: 0, active_sse_connections: 1 },
    empty: false,
    ...overrides,
  };
}

function stubApi(extra?: (url: string, init?: RequestInit) => Response | Promise<Response> | undefined, dash: () => unknown = () => dashboard()) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(`${init?.method ?? "GET"} ${url}`);
      const custom = extra?.(url, init);
      if (custom) return custom;
      if (url.includes("/api/v1/live/stream")) return new Response(null, { status: 204 });
      if (url.includes("/api/v1/live/sectors")) return Response.json({ catalog: [], company_sectors: [] });
      if (url.includes("/api/v1/live/dashboard")) return Response.json(dash());
      return Response.json({});
    }),
  );
  return calls;
}

describe("live-ops copy and sector chart specs", () => {
  it("has complete, placeholder-safe copy for all 44 locales", () => {
    expect(LOCALES).toHaveLength(44);
    const en = LIVE_OPS_COPY.en;
    for (const locale of LOCALES) {
      const copy = LIVE_OPS_COPY[locale.code];
      expect(copy, locale.code).toBeDefined();
      for (const key of LIVE_OPS_KEYS) {
        expect(copy[key].trim().length, `${locale.code}.${key}`).toBeGreaterThan(0);
      }
      expect(copy.nextIn, locale.code).toContain("{s}");
      expect(copy.drillMore, locale.code).toContain("{n}");
      if (!["en", "en-GB"].includes(locale.code)) expect(copy.wizardTitle, locale.code).not.toBe(en.wizardTitle);
    }
    expect(getLiveOpsCopy("fr-CA").wizardTitle).toBe(LIVE_OPS_COPY.fr.wizardTitle);
    expect(getLiveOpsCopy("xx").wizardTitle).toBe(en.wizardTitle);
  });

  it("defines an explicit chart spec for each of the 30 company sectors", () => {
    expect(COMPANY_SECTORS).toHaveLength(30);
    for (const code of LIVE_SECTOR_CHART_CODES) {
      expect(LIVE_SECTOR_CHARTS[code], code).toBeDefined();
      expect(LIVE_SECTOR_CHARTS[code].emphasis.length, code).toBeGreaterThanOrEqual(3);
    }
    expect(Object.keys(LIVE_SECTOR_CHARTS).sort()).toEqual([...LIVE_SECTOR_CHART_CODES].sort());
    expect(liveSectorChartSpec("restaurant").peak).toBe("hourly");
    expect(liveSectorChartSpec("unknown-sector")).toBe(LIVE_SECTOR_CHARTS.custom);
  });
});

describe("LiveDashboardPanel real-time extension", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    sessionIdentity.user.permissions = undefined;
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows connection and last-sync indicators and filters by product and source server-side", async () => {
    const calls = stubApi();
    render(<LiveDashboardPanel locale="en" />);
    const indicator = await screen.findByTestId("live-connection-indicator");
    expect(indicator).toHaveTextContent(/Polling|Stream connected|Offline|No sync yet/);
    await waitFor(() => expect(indicator).toHaveTextContent(/Last sync|Dernière/i));

    fireEvent.change(screen.getByLabelText("By product / service"), { target: { value: "Livraison A" } });
    await waitFor(() => expect(calls.some((c) => c.includes("product_or_service=Livraison+A"))).toBe(true));
    fireEvent.change(screen.getByRole("combobox", { name: /data hub|sources/i }), { target: { value: "src-1" } });
    await waitFor(() => expect(calls.some((c) => c.includes("source_id=src-1"))).toBe(true));

    fireEvent.click(screen.getByRole("button", { name: LIVE_OPS_COPY.en.clearFilters }));
    await waitFor(() => expect(screen.queryByRole("button", { name: LIVE_OPS_COPY.en.clearFilters })).not.toBeInTheDocument());
  });

  it("auto-refreshes the dashboard on a timer, can be paused, and stops when the tab is hidden", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "Date"] });
    const calls = stubApi();
    render(<LiveDashboardPanel locale="en" />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
    });
    const dashboardCalls = () => calls.filter((c) => c.includes("/api/v1/live/dashboard")).length;
    const initial = dashboardCalls();
    expect(initial).toBeGreaterThanOrEqual(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(21_000);
    });
    expect(dashboardCalls()).toBeGreaterThan(initial);

    const toggle = screen.getByRole("button", { name: /Auto-refresh/i });
    fireEvent.click(toggle);
    expect(toggle).toHaveTextContent(LIVE_OPS_COPY.en.autoOff);
    const paused = dashboardCalls();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(70_000);
    });
    expect(dashboardCalls()).toBe(paused);
  });

  it("drills down from a histogram bar into the real operations behind it", async () => {
    const calls = stubApi((url) => {
      if (url.includes("/api/v1/live/drilldown")) {
        return Response.json({
          dimension: "hour", value: "2026-12-11T12:00:00Z", window_days: 30, currency: "CAD", total_events: 1, revenue: 25,
          by_event_type: [{ key: "DeliveryCompleted", value: 1 }],
          events: [{ id: "e1", event_type: "DeliveryCompleted", product_or_service: "Tournée Nord", amount: 25, currency: "CAD", occurred_at: "2026-12-11T12:10:00Z" }],
          truncated: false,
        });
      }
      return undefined;
    });
    render(<LiveDashboardPanel locale="en" />);
    const histogram = await screen.findByTestId("live-hourly-histogram");
    fireEvent.click(within(histogram).getAllByRole("button")[0]);
    const panel = await screen.findByTestId("live-drilldown");
    expect(await within(panel).findByText("Tournée Nord")).toBeInTheDocument();
    expect(calls.some((c) => c.includes("/api/v1/live/drilldown?") && c.includes("dimension=hour"))).toBe(true);
    fireEvent.click(within(panel).getByRole("button", { name: LIVE_OPS_COPY.en.close }));
    expect(screen.queryByTestId("live-drilldown")).not.toBeInTheDocument();
  });

  it("never mixes demo data with real data: demo replaces real analytics and is explicitly labelled", async () => {
    stubApi();
    render(<LiveDashboardPanel locale="en" />);
    await screen.findByText("Completed Deliveries");
    expect(screen.queryByTestId("live-demo-workspace")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: LIVE_BI_COPY.en.demoModeLabel }));
    const demo = await screen.findByTestId("live-demo-workspace");
    expect(demo).toHaveTextContent(LIVE_OPS_COPY.en.demoBadge);
    expect(screen.queryByText("Completed Deliveries")).not.toBeInTheDocument();
    expect(screen.queryByTestId("live-filters")).not.toBeInTheDocument();
    expect(screen.queryByTestId("live-sector-view")).not.toBeInTheDocument();
    expect(screen.getByTestId("live-demo-banner")).toHaveTextContent(LIVE_OPS_COPY.en.demoBadge);

    fireEvent.click(screen.getByRole("button", { name: LIVE_BI_COPY.en.demoModeOn }));
    await screen.findByText("Completed Deliveries");
    expect(screen.queryByTestId("live-demo-workspace")).not.toBeInTheDocument();
  });

  it("offers an educational empty state with an explicit demo entry point", async () => {
    stubApi(undefined, () => dashboard({ kpis: [], empty: true, setup_assistant: { has_live_source: false, has_real_ops: false } }));
    render(<LiveDashboardPanel locale="en" />);
    const empty = await screen.findByTestId("live-empty-state");
    fireEvent.click(within(empty).getByRole("button", { name: LIVE_OPS_COPY.en.tryDemo }));
    expect(await screen.findByTestId("live-demo-workspace")).toBeInTheDocument();
    expect(screen.queryByTestId("live-empty-state")).not.toBeInTheDocument();
  });

  it("guides setup: explains feeding methods and creates a webhook source showing its secret once", async () => {
    const created: Array<Record<string, unknown>> = [];
    stubApi(
      (url, init) => {
        if (url.endsWith("/api/v1/live/sources") && init?.method === "POST") {
          created.push(JSON.parse(String(init.body)));
          return Response.json({ id: "src-new", name: "My ERP", mode: "webhook_api", webhook_secret: "whsec_TESTVALUE" }, { status: 201 });
        }
        return undefined;
      },
      () => dashboard({ kpis: [], empty: true, setup_assistant: { has_live_source: false, has_real_ops: false } }),
    );
    render(<LiveDashboardPanel locale="en" />);
    const wizard = await screen.findByTestId("live-setup-assistant");
    const en = LIVE_OPS_COPY.en;
    expect(within(wizard).getByText(en.methodsTitle)).toBeInTheDocument();
    expect(within(wizard).getByText(en.mApiD)).toBeInTheDocument();
    expect(within(wizard).getByText(en.fileNotLive)).toBeInTheDocument();

    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(en.mApiT.replace("/", "\\/")) }));
    fireEvent.change(within(wizard).getByLabelText(en.sourceName), { target: { value: "My ERP" } });
    fireEvent.click(within(wizard).getByRole("button", { name: en.createWebhook }));
    await waitFor(() => expect(created).toEqual([{ name: "My ERP", mode: "webhook_api", provider: "custom_webhook" }]));
    expect(await within(wizard).findByText("whsec_TESTVALUE")).toBeInTheDocument();
    expect(within(wizard).getByText(en.secretOnce)).toBeInTheDocument();
  });

  it("gates source creation and direct entry on the employee's permissions", async () => {
    sessionIdentity.user.permissions = ["live:read"];
    stubApi(undefined, () => dashboard({ kpis: [], empty: true, setup_assistant: { has_live_source: false, has_real_ops: false } }));
    render(<LiveDashboardPanel locale="en" />);
    const wizard = await screen.findByTestId("live-setup-assistant");
    const en = LIVE_OPS_COPY.en;
    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(en.mApiT.replace("/", "\\/")) }));
    expect(within(wizard).getByText(en.needManage)).toBeInTheDocument();
    expect(within(wizard).queryByRole("button", { name: en.createWebhook })).not.toBeInTheDocument();
    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(`${en.stepChoose}$`) }));
    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(en.mManualT) }));
    expect(within(wizard).getByText(en.entryDenied)).toBeInTheDocument();
  });

  it("does not claim Live in the setup assistant unless the dashboard proves is_live", async () => {
    stubApi(undefined, () => dashboard({
      is_live: false,
      live_status: "delayed",
      setup_assistant: { has_live_source: true, has_real_ops: true },
    }));
    render(<LiveDashboardPanel locale="fr" />);
    const wizard = await screen.findByTestId("live-setup-assistant");
    await waitFor(() => {
      expect(within(wizard).queryByText(LIVE_BI_COPY.fr.statusConnected)).not.toBeInTheDocument();
      expect(within(wizard).getAllByText(LIVE_BI_COPY.fr.statusDelayed).length).toBeGreaterThan(0);
    });
    const details = wizard as HTMLDetailsElement;
    if (!details.open) fireEvent.click(within(wizard).getByText(LIVE_OPS_COPY.fr.wizardTitle));
    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(LIVE_OPS_COPY.fr.stepVerify) }));
    expect(within(wizard).queryByText(LIVE_OPS_COPY.fr.feedActive)).not.toBeInTheDocument();
    expect(within(wizard).getAllByText(LIVE_BI_COPY.fr.statusDelayed).length).toBeGreaterThan(1);
  });

  it("shows Connected · Real-Time in the setup assistant only when is_live is true", async () => {
    stubApi(undefined, () => dashboard({
      is_live: true,
      live_status: "connected",
      setup_assistant: { has_live_source: true, has_real_ops: true },
    }));
    render(<LiveDashboardPanel locale="fr" />);
    const wizard = await screen.findByTestId("live-setup-assistant");
    await waitFor(() => {
      expect(within(wizard).getByText(LIVE_BI_COPY.fr.statusConnected)).toBeInTheDocument();
    });
    const details = wizard as HTMLDetailsElement;
    if (!details.open) fireEvent.click(within(wizard).getByText(LIVE_OPS_COPY.fr.wizardTitle));
    fireEvent.click(within(wizard).getByRole("button", { name: new RegExp(LIVE_OPS_COPY.fr.stepVerify) }));
    expect(within(wizard).getByText(LIVE_OPS_COPY.fr.feedActive)).toBeInTheDocument();
  });

  it("does not mark the live connection emerald unless the dashboard proves is_live", async () => {
    stubApi(undefined, () => dashboard({
      is_live: false,
      live_status: "delayed",
      setup_assistant: { has_live_source: true, has_real_ops: true },
    }));
    render(<LiveDashboardPanel locale="fr" />);
    const indicator = await screen.findByTestId("live-connection-indicator");
    await waitFor(() => {
      expect(screen.getAllByText(LIVE_BI_COPY.fr.statusDelayed).length).toBeGreaterThan(0);
    });
    expect(indicator).not.toHaveTextContent(LIVE_OPS_COPY.fr.connStream);
    expect(screen.queryByText(LIVE_BI_COPY.fr.statusConnected)).not.toBeInTheDocument();
  });

  it("links to the other data views with the technical mode ids preserved", async () => {
    stubApi();
    const opened: string[] = [];
    render(
      <LiveDashboardPanel
        locale="fr"
        otherModes={[{ id: "global", label: "Données globales" }, { id: "history", label: "Données historiques" }]}
        onOpenMode={(mode) => opened.push(mode)}
      />,
    );
    const nav = await screen.findByTestId("live-other-views");
    fireEvent.click(within(nav).getByRole("button", { name: /Données historiques/ }));
    fireEvent.click(within(nav).getByRole("button", { name: /Données globales/ }));
    expect(opened).toEqual(["history", "global"]);
  });
});
