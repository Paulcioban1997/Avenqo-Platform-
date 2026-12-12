import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PlatformConsole } from "@/components/admin/platform-console";
import {
  availabilitySummary,
  parseAvailability,
  parseIncidents,
  parseMrrHistory,
  parseStats,
} from "@/components/admin/mission-control/pmc-metrics";
import { buildPlanetMap } from "@/components/admin/mission-control/procedural-planet";
import {
  buildOverview,
  catalog,
  metricsAvailability,
  metricsIncidents,
  metricsMrrHistory,
  metricsStats,
  notifications,
} from "../scripts/pmc-fixture.mjs";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => <button>Thème</button> }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => vi.unstubAllGlobals());

interface Stub {
  metrics?: "ready" | "empty" | "missing";
  themes?: { put?: (body: string) => Response };
}

function stubApi({ metrics = "ready", themes }: Stub = {}) {
  const empty = metrics === "empty";
  const calls: string[] = [];
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${input}`);
    if (input.includes("/platform/metrics/")) {
      if (metrics === "missing") return Response.json({ detail: "not found" }, { status: 404 });
      if (input.includes("/mrr-history")) return Response.json(metricsMrrHistory({ empty }));
      if (input.includes("/availability")) return Response.json(metricsAvailability({ empty }));
      if (input.includes("/incidents")) return Response.json(metricsIncidents({ empty }));
      return Response.json(metricsStats("commercial", { empty }));
    }
    if (input.includes("/theme-preferences")) {
      if (init?.method === "PUT") return themes?.put?.(String(init.body)) ?? Response.json({ theme_id: JSON.parse(String(init.body)).theme_id });
      return Response.json({ theme_id: null });
    }
    if (input.includes("/platform/notifications")) return Response.json(notifications);
    if (input.includes("/platform/catalog")) return Response.json(catalog);
    return Response.json(buildOverview());
  });
  vi.stubGlobal("fetch", fetch);
  return { fetch, calls };
}

describe("PMC metrics API client", () => {
  it("parses the MRR history per currency and keeps only valid points", () => {
    const parsed = parseMrrHistory(metricsMrrHistory());
    expect(parsed?.views.commercial?.status).toBe("stored");
    expect(parsed?.views.commercial?.series.every((point) => point.currency === "CAD")).toBe(true);
    expect(parsed?.views.commercial?.current[0]).toMatchObject({ currency: "CAD", mrrMinor: 32993, arrMinor: 32993 * 12 });
    expect(parseMrrHistory({ ...metricsMrrHistory(), scope: "company" })).toBeNull();
    expect(parseMrrHistory(buildOverview())).toBeNull();
  });

  it("never turns missing measurements into 100 % availability", () => {
    const empty = parseAvailability(metricsAvailability({ empty: true }));
    expect(empty?.evaluated).toBe(false);
    expect(empty?.components.every((component) => !component.measured && component.uptimePercent === null && component.daily.length === 0)).toBe(true);
    expect(availabilitySummary({ state: "ready", data: empty! })).toBeNull();
    expect(availabilitySummary({ state: "unavailable" })).toBeNull();
    const measured = parseAvailability(metricsAvailability());
    expect(availabilitySummary({ state: "ready", data: measured! })?.percent).toBe(99.93);
  });

  it("parses probe-derived incidents and AI credit history", () => {
    expect(parseIncidents(metricsIncidents())?.incidents[0]).toMatchObject({ component: "api", severity: "major", ongoing: false });
    expect(parseIncidents(metricsIncidents({ empty: true }))?.incidents).toEqual([]);
    expect(parseStats(metricsStats())?.aiHistory.map((entry) => entry.period)).toEqual(["2026-10", "2026-11", "2026-12"]);
    expect(parseStats(metricsStats("commercial", { empty: true }))?.aiHistory).toEqual([]);
  });
});

describe("procedural planet", () => {
  it("is deterministic and carries real variation", () => {
    const first = buildPlanetMap(64, 32);
    const second = buildPlanetMap(64, 32);
    expect(Array.from(first.lights)).toEqual(Array.from(second.lights));
    expect(new Set(first.lights).size).toBeGreaterThan(10);
    expect(Array.from(buildPlanetMap(64, 32, 7).lights)).not.toEqual(Array.from(first.lights));
  });
});

describe("PMC Mission Control interactive metrics", () => {
  it("shows the real MRR history with a keyboard-reachable tooltip", async () => {
    stubApi();
    render(<PlatformConsole />);
    const panel = await screen.findByTestId("mission-revenue");
    fireEvent.click(within(panel).getByRole("tab", { name: "MRR · ARR" }));
    const chart = await screen.findByTestId("mission-mrr-chart");
    chart.focus();
    fireEvent.focus(chart);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("MRR");
    fireEvent.keyDown(chart, { key: "ArrowLeft" });
    fireEvent.keyDown(chart, { key: "Home" });
    expect(screen.getByRole("tooltip")).toHaveTextContent(/2026/);
    fireEvent.keyDown(chart, { key: "Escape" });
    expect(screen.queryByRole("tooltip")).toBeNull();
    fireEvent.click(within(panel).getByRole("button", { name: "6 mois" }));
    expect(within(panel).getByRole("button", { name: "6 mois" })).toHaveAttribute("aria-pressed", "true");
  });

  it("offers histograms and series toggles without a mouse", async () => {
    stubApi();
    render(<PlatformConsole />);
    const panel = await screen.findByTestId("mission-revenue");
    fireEvent.click(within(panel).getByRole("tab", { name: "Mouvements MRR" }));
    const chart = await screen.findByTestId("mission-mrr-movements-chart");
    fireEvent.keyDown(chart, { key: "End" });
    expect(screen.getByRole("tooltip")).toHaveTextContent(/Nouveau/);
    const toggle = within(panel).getByRole("button", { name: /Nouveau/ });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");
  });

  it("renders the measured availability, the incident history and the footer from the API", async () => {
    stubApi();
    render(<PlatformConsole />);
    const health = await screen.findByTestId("mission-health");
    await waitFor(() => expect(within(health).getByTestId("mission-availability")).toHaveTextContent("99,93 %"));
    expect(within(health).getByTestId("mission-availability-strip")).toBeInTheDocument();
    expect(within(health).getByTestId("mission-incident-history")).toHaveTextContent("API");
    await waitFor(() => expect(screen.getByTestId("footer-availability")).toHaveTextContent("99,93 %"));
  });

  it("shows Non évalué, never 100 %, when nothing is measured", async () => {
    stubApi({ metrics: "empty" });
    render(<PlatformConsole />);
    const health = await screen.findByTestId("mission-health");
    await waitFor(() => expect(within(health).getByTestId("mission-availability")).toHaveTextContent("Non évalué"));
    expect(within(health).queryByTestId("mission-availability-strip")).toBeNull();
    expect(screen.getByTestId("footer-availability")).toHaveTextContent("Non évalué");
    expect(screen.getByTestId("footer-availability")).not.toHaveTextContent(/100/);
  });

  it("keeps the dashboard honest when the metrics API is unreachable", async () => {
    stubApi({ metrics: "missing" });
    render(<PlatformConsole />);
    const panel = await screen.findByTestId("mission-revenue");
    fireEvent.click(within(panel).getByRole("tab", { name: "MRR · ARR" }));
    await waitFor(() => expect(within(panel).getByRole("status")).toHaveTextContent("Historique MRR non enregistré"));
    expect(screen.getByTestId("kpi-mrr")).not.toHaveTextContent(/%/);
    expect(screen.getByTestId("footer-availability")).toHaveTextContent("Non évalué");
  });

  it("switches the plan mix to the real module histogram and highlights donut slices", async () => {
    stubApi();
    render(<PlatformConsole />);
    const panel = await screen.findByTestId("mission-plan-mix");
    const items = within(panel).getAllByRole("listitem").filter((item) => item.tabIndex === 0);
    fireEvent.focus(items[0]);
    expect(items[0]).toHaveAttribute("data-active", "true");
    fireEvent.click(within(panel).getByRole("tab", { name: "Modules" }));
    expect(within(panel).getByTestId("mission-modules-histogram")).toBeInTheDocument();
  });

  it("shows AI credit history only for recorded months", async () => {
    stubApi();
    render(<PlatformConsole />);
    const panel = await screen.findByTestId("mission-ai-credits");
    fireEvent.click(within(panel).getByRole("tab", { name: "Historique" }));
    expect(await screen.findByTestId("mission-ai-history-chart")).toBeInTheDocument();
  });
});

describe("PMC top bar theme picker", () => {
  it("lists the 30 themes, persists a choice and supports the keyboard", async () => {
    const { calls } = stubApi();
    render(<PlatformConsole />);
    fireEvent.click(await screen.findByTestId("mission-theme-trigger"));
    const menu = await screen.findByTestId("mission-theme-menu");
    const options = within(menu).getAllByRole("option");
    expect(options).toHaveLength(30);
    options[2].focus();
    fireEvent.keyDown(menu, { key: "ArrowRight" });
    fireEvent.click(options[4]);
    await waitFor(() => expect(calls.some((call) => call.startsWith("PUT") && call.includes("/theme-preferences"))).toBe(true));
    await waitFor(() => expect(options[4]).toHaveAttribute("aria-selected", "true"));
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(screen.queryByTestId("mission-theme-menu")).toBeNull();
  });

  it("rolls back and reports when saving the theme fails", async () => {
    stubApi({ themes: { put: () => Response.json({ detail: "boom" }, { status: 500 }) } });
    render(<PlatformConsole />);
    fireEvent.click(await screen.findByTestId("mission-theme-trigger"));
    const menu = await screen.findByTestId("mission-theme-menu");
    const options = within(menu).getAllByRole("option");
    fireEvent.click(options[5]);
    await waitFor(() => expect(options[5]).toHaveAttribute("aria-selected", "false"));
    expect(within(menu).getByRole("status").textContent).not.toBe("");
  });

  it("reaches the settings page from the picker", async () => {
    stubApi();
    render(<PlatformConsole />);
    fireEvent.click(await screen.findByTestId("mission-theme-trigger"));
    fireEvent.click(await screen.findByRole("button", { name: "Tous les réglages de thème" }));
    expect(screen.queryByTestId("mission-theme-menu")).toBeNull();
  });
});
