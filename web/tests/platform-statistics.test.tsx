import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { StatisticsPanel } from "@/components/admin/platform-statistics";
import { parseStatisticsPreferences, STATISTICS_PREFERENCES_KEY } from "@/components/admin/platform-stats-settings";
import type { Company, Overview, PlatformStatistics, StatisticsView } from "@/components/admin/platform-types";

const t = (french: string) => french;
const months = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"];

const emptyMoney = {
  revenue_commercial_live: [], revenue_subscriptions: [], revenue_credit_packs: [], credit_pack_refunds: [],
  cashed_live_non_commercial: [], stripe_test_mode: [], unknown_mode: [],
};
const row = (month: string, patch: Record<string, number> = {}) => ({
  month, currency: "CAD", revenue_commercial_live: 0, revenue_subscriptions: 0, revenue_credit_packs: 0,
  cashed_live_non_commercial: 0, stripe_test_mode: 0, unknown_mode: 0, ...patch,
});
const ai = (patch: Partial<StatisticsView["ai_credits"]> = {}): StatisticsView["ai_credits"] => ({
  period: "2026-12", status: "stored", used: 3250, companies_with_current_balance: 1, companies_with_stale_balance: 0,
  companies_without_balance: 2, last_recorded_stale_total: null, included_allowance_observed: 6500,
  allowance_unknown_companies: 0, utilization_percent: 50, purchased_balance_total: 400, purchased_balance_companies: 1,
  ai_model_cost: "not_connected", ...patch,
});
const subs = (patch: Partial<StatisticsView["subscriptions"]> = {}): StatisticsView["subscriptions"] => ({
  paid_active_cashed: 0, active_test_payments: 0, active_no_payment: 0, trialing: 0, at_risk: 0, canceled: 0,
  inactive: 0, scheduled_cancellation: 0, ...patch,
});
const modules = (list: { code: string; name: string; companies: number }[]): StatisticsView["modules"] => ({
  status: "stored", basis: "enabled_modules", usage_events: "not_granted", companies_with_modules: list.length,
  average_modules_per_company: 0.67, by_module: list,
});

const commercial: StatisticsView = {
  key: "commercial", label_fr: "Commercial — réel", label_en: "Commercial — real",
  description_fr: "Entreprises classées commerciales. Le revenu est limité aux encaissements Stripe Live.",
  description_en: "Companies classified commercial.", classes: ["commercial"], counts_as_commercial_revenue: true,
  companies: { total: 3, by_classification: { commercial: 3 } },
  subscriptions: subs({ paid_active_cashed: 1, active_no_payment: 1, trialing: 1 }),
  plans: { base: 3 },
  money: { ...emptyMoney, revenue_commercial_live: [{ currency: "CAD", amount_minor: 8278 }], stripe_test_mode: [{ currency: "CAD", amount_minor: 100 }] },
  monthly: [row("2026-10", { revenue_commercial_live: 3389 }), row("2026-11", { revenue_commercial_live: 4889, stripe_test_mode: 100 })],
  ai_credits: ai(),
  modules: modules([{ code: "crm", name: "CRM AI", companies: 1 }, { code: "accounting", name: "Accounting AI", companies: 1 }]),
  diagnostics: {},
};
const test: StatisticsView = {
  ...commercial, key: "test", label_fr: "Test et démo — hors revenu", label_en: "Test and demo — not revenue",
  description_fr: "Aucun montant de cette vue n’est un revenu commercial.", classes: ["test", "demo"],
  counts_as_commercial_revenue: false, companies: { total: 2, by_classification: { test: 1, demo: 1 } },
  subscriptions: subs({ active_test_payments: 1, inactive: 1 }), plans: { base: 1, demo: 1 },
  money: { ...emptyMoney, cashed_live_non_commercial: [{ currency: "CAD", amount_minor: 777 }], stripe_test_mode: [{ currency: "CAD", amount_minor: 6499 }] },
  monthly: [row("2026-12", { cashed_live_non_commercial: 777, stripe_test_mode: 6499 })],
  ai_credits: ai({ status: "unavailable", used: null, companies_with_current_balance: 0, companies_with_stale_balance: 1, last_recorded_stale_total: 900, included_allowance_observed: null, utilization_percent: null }),
};
const consolidated: StatisticsView = {
  ...commercial, key: "consolidated", label_fr: "Consolidé — toutes les entreprises", label_en: "Consolidated — all companies",
  description_fr: "Toutes les entreprises, y compris à vérifier.", classes: ["commercial", "test", "demo", "to_verify"],
  companies: { total: 5, by_classification: { commercial: 3, test: 1, demo: 1 } },
};

const company = (patch: Partial<Company>): Company => ({
  id: "x", name: "X", country: "CA", city: null, latitude: null, longitude: null, timezone: "UTC", sector: "Retail",
  website: null, public_description: null, logo_url: null, globe_visible: false, plan: "base", classification: "commercial",
  billing_status: "active", current_period_end: null, trial_started_at: null, cancel_at_period_end: false,
  created_at: "2026-01-01T00:00:00Z", ai_credits_used: null, ...patch,
});

const statistics: PlatformStatistics = {
  schema: "platform_statistics_v2", months, revenue_rule: "classification=commercial AND stripe_livemode=true",
  views: { commercial, test, consolidated },
  recurring: {
    status: "stored", basis: "latest_live_paid_invoice_net_of_tax", mrr: [{ currency: "CAD", amount_minor: 2999 }],
    arr: [{ currency: "CAD", amount_minor: 35988 }], subscriptions_counted: 1, excluded: { trialing: 1 },
  },
  historical_revenue: { all_time: [{ currency: "CAD", amount_minor: 8278 }], trailing_12_months: [{ currency: "CAD", amount_minor: 8278 }], first_cash_month: "2026-10", rule: "x" },
  infrastructure_costs: { status: "unavailable", source: "manual_finance_entry", entries_count: 0, reason: "no_entry_recorded" },
};

const companies: Company[] = [
  company({ id: "ero", name: "Produits Ero", classification: "commercial", billing_status: "active", ai_credits_used: 3250, payment_profile: { live: 2, test_mode: 1, unknown: 0 }, diagnostics: ["active_without_live_cash"] }),
  company({ id: "arc", name: "Arcocim", classification: "test", plan: "professional", ai_credits_used: null, ai_credits_last_recorded: 900, payment_profile: { live: 1, test_mode: 2, unknown: 0 }, diagnostics: ["ai_balance_stale_period", "no_live_cashed_payment"] }),
  company({ id: "free", name: "Free Co", classification: "commercial", billing_status: "active", diagnostics: ["no_cashed_payment", "commercial_without_live_revenue"] }),
];

const data = { companies, statistics } as unknown as Overview;

function renderPanel(overrides: Partial<Overview> = {}, onReload = vi.fn()) {
  return render(<StatisticsPanel data={{ ...data, ...overrides } as Overview} locale="fr-CA" t={t} onReload={onReload} />);
}
const text = (node: HTMLElement) => (node.textContent ?? "").replace(/[\u00a0\u202f]/g, " ");

beforeEach(() => window.localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("opens on the commercial view with an explicit real-revenue label", () => {
  renderPanel();
  expect(screen.getByRole("tab", { name: "Commercial — réel" })).toHaveAttribute("aria-selected", "true");
  const banner = screen.getByTestId("view-banner");
  expect(banner).toHaveTextContent("Commercial — réel");
  expect(banner).toHaveTextContent("revenu commercial réel (Stripe Live");
  expect(text(screen.getByTestId("kpi-revenue"))).toContain("82,78");
  expect(text(screen.getByTestId("kpi-mrr"))).toContain("29,99");
  expect(text(screen.getByTestId("kpi-arr"))).toContain("359,88");
  expect(screen.getByTestId("kpi-mrr")).toHaveTextContent("Jamais dérivé du catalogue");
  expect(text(screen.getByTestId("kpi-test-mode"))).toContain("1,00");
  expect(screen.getByTestId("kpi-test-mode")).toHaveTextContent("Hors revenu");
});

it("never presents test or Live non-commercial money as revenue in the test view", () => {
  renderPanel();
  fireEvent.click(screen.getByRole("tab", { name: "Test et démo — hors revenu" }));
  expect(screen.getByTestId("view-banner")).toHaveTextContent("Aucun montant de cette vue n’est un revenu commercial");
  const revenue = screen.getByTestId("kpi-revenue");
  expect(revenue).toHaveTextContent("Non applicable à cette vue");
  expect(text(revenue)).not.toMatch(/\d/);
  expect(screen.queryByTestId("kpi-mrr")).not.toBeInTheDocument();
  expect(screen.queryByTestId("kpi-arr")).not.toBeInTheDocument();
  expect(screen.queryByTestId("kpi-history")).not.toBeInTheDocument();
  expect(text(screen.getByTestId("kpi-test-mode"))).toContain("64,99");
  expect(screen.getByTestId("kpi-test-mode")).toHaveTextContent("Hors revenu");
  expect(text(screen.getByTestId("kpi-live-non-commercial"))).toContain("7,77");
  expect(screen.getByTestId("kpi-live-non-commercial")).toHaveTextContent("Hors revenu");
  expect(screen.getByText(/Dernier compteur enregistré/)).toHaveTextContent("900");
});

it("labels the consolidated view and keeps revenue Live-commercial only", () => {
  renderPanel();
  fireEvent.click(screen.getByRole("tab", { name: "Consolidé — toutes les entreprises" }));
  expect(screen.getByTestId("view-banner")).toHaveTextContent("Consolidé — toutes les entreprises");
  expect(screen.getByTestId("kpi-revenue")).toHaveTextContent("Compte comme revenu");
});

it("makes the monthly chart interactive: hover, keyboard and series toggles", () => {
  renderPanel();
  const detail = screen.getByTestId("month-detail");
  expect(detail).toHaveTextContent("déc. 26");
  fireEvent.mouseEnter(screen.getByTestId("bar-2026-10"));
  expect(text(detail)).toContain("oct. 26");
  expect(text(detail)).toContain("33,89");
  fireEvent.keyDown(screen.getByTestId("bar-2026-11"), { key: "Enter" });
  expect(text(screen.getByTestId("month-detail"))).toContain("48,89");

  const toggle = within(screen.getByRole("group", { name: "Séries du graphique" })).getByRole("button", { name: /Revenu commercial \(Stripe Live\)/ });
  expect(toggle).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-pressed", "false");
});

it("filters the chart window and exposes a currency selector", () => {
  renderPanel();
  expect(screen.getByTestId("bar-2026-07")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Fenêtre"), { target: { value: "3" } });
  expect(screen.queryByTestId("bar-2026-07")).not.toBeInTheDocument();
  expect(screen.getByTestId("bar-2026-10")).toBeInTheDocument();
  expect(screen.getAllByLabelText("Devise")[0]).toHaveValue("CAD");
});

it("separates active paid from active without payment in the subscription donut", () => {
  renderPanel();
  const list = screen.getByText("Actif — aucun paiement (gratuit)").closest("li") as HTMLElement;
  expect(list).toHaveTextContent("1");
  expect(screen.getByText("Payant actif — encaissement Live").closest("li")).toHaveTextContent("1");
  fireEvent.mouseEnter(screen.getByTestId("donut-trialing"));
  expect(screen.getByText("sélection")).toBeInTheDocument();
});

it("explains Ero and Arcocim style zeros per company and filters them", () => {
  renderPanel();
  const table = screen.getByRole("table", { name: "Diagnostic des entreprises" });
  expect(within(table).getByText("Produits Ero")).toBeInTheDocument();
  expect(within(table).getByText("Actif sans encaissement Live")).toBeInTheDocument();
  expect(within(table).queryByText("Arcocim")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "Test et démo — hors revenu" }));
  const testTable = screen.getByRole("table", { name: "Diagnostic des entreprises" });
  expect(within(testTable).getByText("Arcocim")).toBeInTheDocument();
  expect(within(testTable).getByText("Antérieur: 900")).toBeInTheDocument();
  expect(within(testTable).getByText("Solde IA d’une période antérieure")).toBeInTheDocument();
  expect(within(testTable).queryByText("Produits Ero")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "Commercial — réel" }));
  fireEvent.change(screen.getByLabelText("Filtrer par diagnostic"), { target: { value: "no_cashed_payment" } });
  const filtered = screen.getByRole("table", { name: "Diagnostic des entreprises" });
  expect(within(filtered).getByText("Free Co")).toBeInTheDocument();
  expect(within(filtered).queryByText("Produits Ero")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Rechercher une entreprise"), { target: { value: "zzz" } });
  expect(screen.getByText("Aucune entreprise pour ces filtres.")).toBeInTheDocument();
});

it("downloads the CSV of the selected view through the platform API", async () => {
  const fetch = vi.fn(async () => new Response("view,commercial\n", { status: 200 }));
  vi.stubGlobal("fetch", fetch);
  const createObjectURL = vi.fn(() => "blob:csv");
  const revokeObjectURL = vi.fn();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  renderPanel();
  fireEvent.click(screen.getByRole("tab", { name: "Test et démo — hors revenu" }));
  fireEvent.click(screen.getByRole("button", { name: /CSV · Mensuel/ }));
  await waitFor(() => expect(click).toHaveBeenCalled());
  expect(fetch).toHaveBeenCalledWith("/api/v1/platform/reports/export?view=test&kind=monthly", expect.anything());
  expect(createObjectURL).toHaveBeenCalled();
});

it("records an infrastructure cost in minor units and reloads", async () => {
  const fetch = vi.fn(async () => Response.json({ id: "1" }, { status: 201 }));
  vi.stubGlobal("fetch", fetch);
  const onReload = vi.fn();
  renderPanel({}, onReload);
  expect(screen.getByText(/aucun coût n’a encore été saisi/)).toBeInTheDocument();
  const form = screen.getByRole("form", { name: "Saisir un coût d’infrastructure" });
  fireEvent.change(within(form).getByLabelText("Période (AAAA-MM)"), { target: { value: "2026-12" } });
  fireEvent.change(within(form).getByLabelText("Fournisseur"), { target: { value: "Railway" } });
  fireEvent.change(within(form).getByLabelText("Catégorie"), { target: { value: "API" } });
  fireEvent.change(within(form).getByLabelText("Montant"), { target: { value: "12,34" } });
  fireEvent.click(within(form).getByRole("button", { name: "Enregistrer" }));
  await waitFor(() => expect(onReload).toHaveBeenCalled());
  const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("/api/v1/platform/infrastructure-costs");
  expect(JSON.parse(String(init.body))).toMatchObject({ period: "2026-12", provider: "Railway", category: "API", currency: "CAD", amount_minor: 1234 });
});

it("explains a Finance-only refusal without leaking details", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({ detail: "platform_role_forbidden" }, { status: 403 })));
  renderPanel();
  const form = screen.getByRole("form", { name: "Saisir un coût d’infrastructure" });
  fireEvent.change(within(form).getByLabelText("Fournisseur"), { target: { value: "Railway" } });
  fireEvent.change(within(form).getByLabelText("Catégorie"), { target: { value: "API" } });
  fireEvent.change(within(form).getByLabelText("Montant"), { target: { value: "5" } });
  fireEvent.click(within(form).getByRole("button", { name: "Enregistrer" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Réservé au rôle Finance de la plateforme.");
});

it("shows stored infrastructure costs only when the server stored them", () => {
  renderPanel({
    statistics: {
      ...statistics,
      infrastructure_costs: {
        status: "stored", source: "manual_finance_entry", entries_count: 2, current_month: [{ currency: "CAD", amount_minor: 2200 }],
        trailing_12_months: [{ currency: "CAD", amount_minor: 2200 }], by_provider: [{ provider: "Railway", currency: "CAD", amount_minor: 2200 }],
      },
    },
  });
  expect(screen.getAllByText(/22,00/).length).toBeGreaterThan(0);
  expect(screen.queryByText(/aucun coût n’a encore été saisi/)).not.toBeInTheDocument();
});

it("persists the selected view and window and restores them", () => {
  const first = renderPanel();
  fireEvent.click(screen.getByRole("tab", { name: "Consolidé — toutes les entreprises" }));
  fireEvent.change(screen.getByLabelText("Fenêtre"), { target: { value: "6" } });
  expect(JSON.parse(window.localStorage.getItem(STATISTICS_PREFERENCES_KEY) ?? "{}")).toEqual({ view: "consolidated", months: 6 });
  first.unmount();
  renderPanel();
  expect(screen.getByRole("tab", { name: "Consolidé — toutes les entreprises" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByLabelText("Fenêtre")).toHaveValue("6");
});

it("falls back to safe defaults for corrupted preferences", () => {
  expect(parseStatisticsPreferences("{not json")).toEqual({ view: "commercial", months: 12 });
  expect(parseStatisticsPreferences(JSON.stringify({ view: "everything", months: 99 }))).toEqual({ view: "commercial", months: 12 });
});

it("does not invent statistics when the server omits them", () => {
  renderPanel({ statistics: undefined });
  expect(screen.getByRole("heading", { name: "Statistiques détaillées indisponibles" })).toBeInTheDocument();
  expect(screen.queryByTestId("kpi-revenue")).not.toBeInTheDocument();
});
