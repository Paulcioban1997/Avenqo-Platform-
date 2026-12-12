import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PlatformConsole } from "@/components/admin/platform-console";
import { buildOverview, catalog, notifications } from "../scripts/pmc-fixture.mjs";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => <button>Thème</button> }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => vi.unstubAllGlobals());

type Payload = Record<string, unknown>;

function stubApi(overview: Payload) {
  const fetch = vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications") ? notifications
      : input.includes("/platform/catalog") ? catalog
      : overview,
  ));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const PRIVATE_MARKERS = /owner@example\.test|Client secret|Ligne privée|Document confidentiel|Transaction privée|cus_private/;

describe("PMC Mission Control", () => {
  it("renders the six KPIs and every panel from the authorised metadata", async () => {
    stubApi(buildOverview());
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    for (const id of ["kpi-mrr", "kpi-companies", "kpi-subscriptions", "kpi-ai-credits", "kpi-invoices", "kpi-security"]) {
      expect(await screen.findByTestId(id)).toBeInTheDocument();
    }
    for (const id of ["mission-revenue", "mission-plan-mix", "mission-health", "mission-ai-credits", "mission-activity", "mission-alerts", "mission-actions", "mission-footer", "mission-backdrop"]) {
      expect(screen.getByTestId(id)).toBeInTheDocument();
    }
    expect(screen.getByTestId("kpi-security")).toHaveTextContent("4/4");
  });

  it("offers the real theme toggle and a profile avatar with initials in the topbar", async () => {
    stubApi(buildOverview());
    const { container } = render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    expect(container.querySelector(".mc-theme-slot")).toContainElement(screen.getByRole("button", { name: "Thème" }));
    const profile = container.querySelector<HTMLElement>(".mc-profile");
    expect(profile).not.toBeNull();
    expect(profile?.querySelector(".mc-avatar")?.textContent).toMatch(/^[A-Z]{1,2}$/);
    expect(profile?.querySelector("img")).toBeNull();
  });

  it("does not render sidebar chevrons or uptime bars that no real data backs", async () => {
    stubApi(buildOverview());
    const { container } = render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    expect(container.querySelector("[aria-expanded] .mc-chevron, .mc-nav-chevron, .mc-uptime")).toBeNull();
    expect(screen.queryByText(/uptime|disponibilité \d/i)).toBeNull();
  });

  it("never shows the mockup figures or fake compliance claims", async () => {
    stubApi(buildOverview());
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    const text = screen.getByTestId("mission-root").textContent ?? "";
    expect(text).not.toMatch(/128[\s\u00a0\u202f]?450|1[\s\u00a0\u202f]?247|1[\s\u00a0\u202f]?536|4[\s\u00a0\u202f]?820[\s\u00a0\u202f]?300|98,7|99,98/);
    expect(text).not.toMatch(/SOC\s?2|RLS|100\s?%|Conforme/);
    expect(text).not.toMatch(/Déploiement v\d|Sauvegarde automatique|Shopify|WooCommerce/);
  });

  it("shows unmeasured providers as not evaluated and never as operational", async () => {
    stubApi(buildOverview());
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    const health = screen.getByTestId("mission-health");
    const rows = within(health).getAllByRole("listitem");
    const ai = rows.find((row) => row.textContent?.includes("Fournisseurs IA"));
    const voice = rows.find((row) => row.textContent?.includes("Services vocaux"));
    expect(ai).toHaveTextContent("Non évalué");
    expect(voice).toHaveTextContent("Non évalué");
    expect(ai).not.toHaveTextContent("Opérationnel");
  });

  it("shows a pedagogical empty state instead of invented revenue when statistics are absent", async () => {
    const overview = buildOverview() as Payload;
    delete overview.statistics;
    overview.mrr = [];
    overview.arr = [];
    stubApi(overview);
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    expect(screen.getByTestId("kpi-mrr")).toHaveTextContent("Non évalué");
    expect(within(screen.getByTestId("mission-revenue")).getByText(/non évaluées|Aucun encaissement/)).toBeInTheDocument();
  });

  it("keeps tenant business, customer, document and transaction data out of the PMC", async () => {
    const overview = buildOverview() as Payload & { companies: Payload[] };
    overview.companies = overview.companies.map((company) => ({
      ...company,
      owner_email: "owner@example.test",
      crm_clients: ["Client secret"],
      invoice_lines: ["Ligne privée"],
      documents: ["Document confidentiel"],
      transactions: ["Transaction privée"],
      stripe_customer_id: "cus_private",
    }));
    stubApi(overview);
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    expect(document.body.textContent).not.toMatch(PRIVATE_MARKERS);
    expect(screen.getByTestId("kpi-security")).toHaveTextContent("3/4");
    expect(screen.getByTestId("kpi-security")).not.toHaveTextContent("4/4");

    const navigation = screen.getByRole("navigation", { name: "Navigation plateforme" });
    for (const label of ["Global Atlas", "Entreprises", "Abonnements", "Crédits IA", "Facturation SaaS", "Infrastructure", "Sécurité et accès", "Incidents et santé", "Rapports", "Paramètres PMC"]) {
      fireEvent.click(within(navigation).getByRole("button", { name: label }));
      await waitFor(() => expect(within(navigation).getByRole("button", { name: label })).toHaveAttribute("aria-current", "page"));
      expect(document.body.textContent).not.toMatch(PRIVATE_MARKERS);
    }
  });

  it("makes every quick action navigate to a real view", async () => {
    stubApi(buildOverview());
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    const labels = within(screen.getByTestId("mission-actions")).getAllByRole("button").map((button) => button.querySelector(".mc-action-title")?.textContent ?? "");
    expect(labels).toHaveLength(6);
    for (let index = 0; index < labels.length; index += 1) {
      fireEvent.click(within(screen.getByTestId("mission-actions")).getAllByRole("button")[index]);
      await waitFor(() => expect(screen.queryByTestId("mission-actions")).not.toBeInTheDocument());
      expect(screen.getAllByRole("heading", { level: 1 }).length).toBeGreaterThan(0);
      fireEvent.click(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Mission Control" }));
      await screen.findByTestId("mission-actions");
    }
  });

  it("keeps the revenue scope pills in sync with the loaded cohort", async () => {
    const fetch = stubApi(buildOverview());
    render(<PlatformConsole />);
    await screen.findByRole("heading", { name: "AVENQO Mission Control" });
    for (const [label, scope] of [["Commerciales", "commercial"], ["Test", "test"], ["Démo", "demo"], ["Toutes", "all"]] as const) {
      fireEvent.click(screen.getByRole("button", { name: label }));
      await waitFor(() => expect(fetch).toHaveBeenCalledWith(expect.stringContaining(`company_scope=${scope}`), expect.anything()));
      expect(screen.getByRole("button", { name: label })).toHaveAttribute("aria-pressed", "true");
    }
  });

  it("disables decorative animation under prefers-reduced-motion", () => {
    const css = readFileSync(resolve(__dirname, "../src/components/admin/mission-control/mission-control.css"), "utf8");
    const block = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(block).toMatch(/\.mc-streak/);
    expect(block).toMatch(/\.mc-twinkle/);
    expect(block).toMatch(/animation:\s*none/);
  });
});

describe("PMC Mission Control theme tokens", () => {
  it("consumes the premium theme glow and cosmic tokens with safe fallbacks", () => {
    const css = readFileSync(resolve(__dirname, "../src/components/admin/mission-control/mission-control.css"), "utf8");
    for (const token of ["--cosmic-gradient", "--card-border-glow", "--glow-primary", "--glow-accent"]) {
      expect(css).toMatch(new RegExp(`var\\(${token},`));
    }
    expect(css).toMatch(/\.mc-backdrop[^}]*var\(--mc-cosmic\)/);
  });
});
