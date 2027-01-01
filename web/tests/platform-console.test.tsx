import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlatformConsole } from "@/components/admin/platform-console";
import { monthlyMoneySeries } from "@/components/admin/mission-control/mission-model";
import type { PlatformStatistics } from "@/components/admin/platform-types";
import { companySectorLabel } from "@/lib/sectors/company-sectors";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => <button>Thème</button> }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const overview = {
  scope: "platform_metadata_only",
  company_scope: "all",
  generated_at: "2026-12-04T17:00:00Z",
  companies_count: 2,
  scoped_companies_count: 2,
  company_classifications: { commercial: 1, test: 0, demo: 0, to_verify: 1 },
  active_subscriptions: 1,
  active_trials: 0,
  subscription_statuses: {
    commercial: { active: 1 },
    test: {},
    demo: {},
    to_verify: { none: 1 },
  },
  plans: { professional: 1, demo: 1 },
  commercial_plans: { professional: 1 },
  commercial_countries: { CA: 1 },
  commercial_sectors: { Transport: 1 },
  ai_credits_period: "2026-12",
  ai_credits_used: 12,
  ai_credits_status: "stored",
  ai_credits_companies_with_balance: 1,
  subscription_collections: [],
  credit_pack_sales: [],
  credit_pack_refunds: [],
  avenqo_collected_revenue: [],
  collected_by_period: { today: [], week: [], month: [], quarter: [], year: [] },
  revenue_trend: [],
  scoped_collections: {
    status: "zero",
    subscription_collections: [],
    credit_pack_sales: [],
    credit_pack_refunds: [],
    collected: [],
    collected_by_period: { today: [], week: [], month: [], quarter: [], year: [] },
    revenue_trend: [],
  },
  collections_by_classification: {
    commercial: {
      status: "zero",
      subscription_collections: [],
      credit_pack_sales: [],
      credit_pack_refunds: [],
      collected: [],
      collected_by_period: { today: [], week: [], month: [], quarter: [], year: [] },
      revenue_trend: [],
    },
    test: {
      status: "unavailable",
      subscription_collections: [],
      credit_pack_sales: [],
      credit_pack_refunds: [],
      collected: [],
      collected_by_period: { today: [], week: [], month: [], quarter: [], year: [] },
      revenue_trend: [],
      live_collections: [],
      test_mode_collections: [],
    },
    demo: {
      status: "unavailable",
      subscription_collections: [],
      credit_pack_sales: [],
      credit_pack_refunds: [],
      collected: [],
      collected_by_period: { today: [], week: [], month: [], quarter: [], year: [] },
      revenue_trend: [],
      live_collections: [],
      test_mode_collections: [],
    },
  },
  commercial_data_status: "connected",
  metric_availability: {
    registered_companies: "stored",
    active_subscriptions: "stored",
    active_trials: "stored",
    commercial_collections: "zero",
    scoped_collections: "zero",
    ai_credits: "stored",
    plans: "stored",
    mrr: "unavailable",
    arr: "unavailable",
  },
  financial_data_limits: {
    mrr_arr: "not_connected",
    infrastructure_costs: "not_connected",
    ai_model_costs: "not_connected",
    subscription_refunds: "not_reconciled",
    currency_conversion: "not_performed",
  },
  companies: [
    { id: "company-a", name: "Synthetic Alpha", country: "CA", city: "Montréal", globe_visible: false, sector: "Transport", sector_code: "delivery_courier", plan: "professional", account_status: "active", classification: "commercial", billing_status: "active", billing_mode: "live", users_count: 4, storage_bytes_used: 2048, created_at: "2026-11-01T12:00:00Z", last_activity_at: "2026-12-01T12:00:00Z", ai_credits_used: 12, enabled_modules: ["insights"] },
    { id: "company-b", name: "Orion Santé", country: "CA", city: "Québec", globe_visible: false, sector: "Health", plan: "demo", account_status: "suspended", classification: "to_verify", billing_status: "pending_card", billing_mode: "test", users_count: 1, storage_bytes_used: 0, created_at: "2026-11-02T12:00:00Z", last_activity_at: null, ai_credits_used: null, enabled_modules: [] },
  ],
  infrastructure: { database: "reachable", ai_providers: "not_measured", voice: "not_measured" },
  business_access: false,
  impersonation: false,
};
const notificationHistory = { scope: "platform_metadata_only", notifications: [] };
const catalogFixture = {
  scope: "platform_metadata_only" as const,
  currency: "CAD" as const,
  read_only: true as const,
  business_access: false as const,
  plans: [
    { code: "base", name: "Base", monthly_price_cad: 69.99, included_monthly_credits: 6500, max_selectable_modules: 2, max_users: null, max_sites: 1, max_voice_agents: 1, max_concurrent_calls: 1, requires_sales_contact: false },
    { code: "professional", name: "Professional", monthly_price_cad: 199.99, included_monthly_credits: 25000, max_selectable_modules: 5, max_users: null, max_sites: 3, max_voice_agents: 3, max_concurrent_calls: 2, requires_sales_contact: false },
    { code: "enterprise", name: "Enterprise", monthly_price_cad: 449.99, included_monthly_credits: 50000, max_selectable_modules: 11, max_users: null, max_sites: 10, max_voice_agents: null, max_concurrent_calls: null, requires_sales_contact: false },
  ],
  credit_add_ons: [
    { code: "credits_6500", kind: "add_on" as const, credits: 6500, price_cad: 19.99, plan_code: "base", included_in_monthly_plan: false as const },
    { code: "credits_25000", kind: "add_on" as const, credits: 25000, price_cad: 69.99, plan_code: "professional", included_in_monthly_plan: false as const },
    { code: "credits_65000", kind: "add_on" as const, credits: 65000, price_cad: 129.99, plan_code: "professional", included_in_monthly_plan: false as const },
    { code: "demo_extra", kind: "add_on" as const, credits: 6500, price_cad: 10, plan_code: "base", included_in_monthly_plan: false as const },
    { code: "professional_6500", kind: "add_on" as const, credits: 6500, price_cad: 10, plan_code: "professional", included_in_monthly_plan: false as const },
    { code: "professional_25000", kind: "add_on" as const, credits: 25000, price_cad: 25, plan_code: "professional", included_in_monthly_plan: false as const },
  ],
  credit_add_on_aliases: [
    { code: "professional_extra", canonical_code: "credits_25000", kind: "add_on" as const, included_in_monthly_plan: false as const },
  ],
};
const closedSlot = (status: string) => ({ status, amounts: [] as { currency: string; amount_minor: number }[] });
const commandFixture = {
  scope: "platform_metadata_only" as const,
  read_only: true as const,
  business_access: false as const,
  impersonation: false as const,
  companies_count: 2,
  company_classifications: { commercial: 1, demo: 0, test: 0, to_verify: 1 },
  active_subscriptions: 1,
  active_trials: 0,
  revenue: {
    status: "zero" as const,
    amounts: [] as { currency: string; amount_minor: number }[],
    subscriptions: [] as { currency: string; amount_minor: number }[],
    credit_packs: [] as { currency: string; amount_minor: number }[],
    credit_pack_refunds: [] as { currency: string; amount_minor: number }[],
  },
  cash: closedSlot("not_stored"),
  mrr: closedSlot("not_connected"),
  arr: closedSlot("not_connected"),
  infrastructure_costs: closedSlot("not_connected"),
  ai_model_costs: closedSlot("not_connected"),
  subscription_refunds: closedSlot("not_reconciled"),
  currency_conversion: closedSlot("not_performed"),
};
const platformFetch = async (input: string) => Response.json(
  input.includes("/platform/notifications") ? notificationHistory
    : input.includes("/platform/catalog") ? catalogFixture
    : input.includes("/platform/command") ? commandFixture
    : overview,
);

function normalizeSpaces(value: string | null) {
  return (value ?? "").replace(/[\u00a0\u202f]/g, " ");
}

it("shows only verified financial data and keeps client business content private", async () => {
  const fetch = vi.fn(platformFetch);
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole />);

  expect(await screen.findByRole("heading", { name: "AVENQO Mission Control" })).toBeInTheDocument();
  const kpis = screen.getByTestId("mission-kpis");
  expect(within(screen.getByTestId("kpi-companies")).getByText("1")).toBeInTheDocument();
  expect(within(screen.getByTestId("kpi-mrr")).getByText("Non évalué")).toBeInTheDocument();
  expect(kpis.textContent).not.toMatch(/128\s?450|1\s?247/);
  expect(screen.getByRole("button", { name: "Toutes" })).toHaveAttribute("aria-pressed", "true");
  expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/api/v1/platform/overview?company_scope=all"), expect.anything());

  fireEvent.click(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Entreprises" }));
  expect(await screen.findByText("Synthetic Alpha")).toBeInTheDocument();
  expect(screen.getByText("Orion Santé")).toBeInTheDocument();
  expect(screen.getByText("Indisponible")).toBeInTheDocument();
  expect(screen.queryByText("owner@example.com")).not.toBeInTheDocument();
});

it("reloads overview when switching commercial and test cohort filters", async () => {
  const fetch = vi.fn(platformFetch);
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  fireEvent.click(screen.getByRole("button", { name: "Commerciales" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith(
    expect.stringContaining("/api/v1/platform/overview?company_scope=commercial"),
    expect.anything(),
  ));
  fireEvent.click(screen.getByRole("button", { name: "Test" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith(
    expect.stringContaining("/api/v1/platform/overview?company_scope=test"),
    expect.anything(),
  ));
  expect(screen.getByRole("button", { name: "Test" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "Interne" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith(
    expect.stringContaining("/api/v1/platform/overview?company_scope=internal"),
    expect.anything(),
  ));
  expect(screen.getByRole("button", { name: "Interne" })).toHaveAttribute("aria-pressed", "true");
});

it("uses only internal collections in the internal trend and never falls back to test or commercial", () => {
  const row = (commercial: number, nonCommercial: number) => ({
    month: "2026-12", currency: "CAD", revenue_commercial_live: commercial,
    revenue_subscriptions: commercial, revenue_credit_packs: 0,
    cashed_live_non_commercial: nonCommercial, stripe_test_mode: 0, unknown_mode: 0,
  });
  const stats = {
    months: ["2026-12"],
    views: { commercial: { monthly: [row(4999, 0)] }, test: { monthly: [row(0, 2500)] } },
    internal_view: { companies: { total: 1 }, monthly: [row(0, 900)] },
    recurring: { mrr: [] },
  } as unknown as PlatformStatistics;
  expect(monthlyMoneySeries(stats, "internal", 1)).toMatchObject({ revenue: [0], testMode: [900] });
  expect(monthlyMoneySeries({ ...stats, internal_view: undefined }, "internal", 1)).toBeNull();
});

it("keeps Mission Control and Platform Management in one Super Admin space", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);

  await screen.findByRole("heading", { name: "AVENQO Mission Control" });
  const navigation = screen.getByRole("navigation", { name: "Navigation plateforme" });
  expect(within(navigation).getAllByRole("button")).toHaveLength(14);
  expect(within(navigation).getByRole("button", { name: "Notifications" })).toBeInTheDocument();
  expect(within(navigation).getByRole("button", { name: "Commandement Avenqo" })).toBeInTheDocument();
  expect(within(navigation).getByRole("button", { name: "Mission Control" })).toHaveAttribute("aria-current", "page");
  expect(screen.getByText("PMC · Super Admin")).toBeInTheDocument();

  fireEvent.click(within(navigation).getByRole("button", { name: "Entreprises" }));

  expect(await screen.findByRole("heading", { name: "Platform Management" })).toBeInTheDocument();
  expect(screen.getByText("PMC · Super Admin")).toBeInTheDocument();
  expect(within(navigation).getByRole("button", { name: "Entreprises" })).toHaveAttribute("aria-current", "page");

  fireEvent.click(within(navigation).getByRole("button", { name: "PMC Command" }));
  expect(await screen.findByRole("heading", { name: "PMC Command" })).toBeInTheDocument();
  expect(screen.getByText("PMC · Super Admin")).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Owner Console" })).not.toBeInTheDocument();
});

it("shows the canonical catalog as read-only and labels the 25000 pack as an add-on", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Facturation SaaS" }));

  const catalog = await screen.findByRole("region", { name: "Catalogue commercial" });
  const plans = await within(catalog).findByRole("table", { name: "Forfaits mensuels" });
  const addons = await within(catalog).findByRole("table", { name: "Compléments de crédits" });
  const base = within(plans).getByRole("row", { name: /Base/ });
  const professional = within(plans).getByRole("row", { name: /Professional/ });
  const enterprise = within(plans).getByRole("row", { name: /Enterprise/ });

  expect(normalizeSpaces(base.textContent)).toContain("69,99 CAD");
  expect(normalizeSpaces(base.textContent)).toContain("6 500");
  expect(normalizeSpaces(professional.textContent)).toContain("199,99 CAD");
  expect(normalizeSpaces(professional.textContent)).toContain("25 000");
  expect(enterprise).toHaveTextContent("449,99");
  expect(normalizeSpaces(enterprise.textContent)).toContain("50 000");
  for (const plan of [base, professional, enterprise]) expect(plan).toHaveTextContent("Illimités");
  expect(enterprise.textContent).toContain("CAD");
  const currentPack = within(addons).getByRole("row", { name: /credits_25000/ });
  const legacyPack = within(addons).getByRole("row", { name: /professional_25000/ });
  expect(currentPack).toHaveTextContent("Complément");
  expect(legacyPack).toHaveTextContent("Complément");
  expect(normalizeSpaces(currentPack.textContent)).toContain("69,99 CAD");
  expect(normalizeSpaces(legacyPack.textContent)).toContain("25,00 CAD");
  expect(catalog).toHaveTextContent("ne remplace pas les crédits mensuels inclus");
  expect(within(catalog).queryByRole("button")).not.toBeInTheDocument();
  expect(within(catalog).queryByRole("textbox")).not.toBeInTheDocument();
  expect(within(catalog).queryByRole("combobox")).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Owner Console" })).not.toBeInTheDocument();
});

it("refuses a catalog that still presents 20000 as the Professional monthly inclusion", async () => {
  const tampered = structuredClone(catalogFixture);
  const professional = tampered.plans.find((plan) => plan.code === "professional");
  if (!professional) throw new Error("missing professional plan");
  professional.included_monthly_credits = 20000;
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications") ? notificationHistory
      : input.includes("/platform/catalog") ? tampered
      : overview,
  )));
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Facturation SaaS" }));

  const catalog = await screen.findByRole("region", { name: "Catalogue commercial" });
  expect(await within(catalog).findByRole("alert")).toHaveTextContent("ne correspond pas");
  expect(within(catalog).queryByRole("table")).not.toBeInTheDocument();
  expect(catalog.textContent).not.toMatch(/20[\s\u00a0\u202f]?000/);
  expect(catalog.textContent).not.toContain("29,99");
});

it("shows stored company splits and leaves missing PMC money empty", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "PMC Command" }));

  const command = await screen.findByRole("region", { name: "Commandement PMC" });
  expect((await within(command).findAllByText("Zéro vérifié")).length).toBeGreaterThan(0);
  expect(within(command).getByText("Aucune trésorerie enregistrée. Les encaissements ne sont pas présentés comme un solde de caisse.")).toBeInTheDocument();
  expect(within(command).getByText("MRR non calculé. Les prix du catalogue ne sont pas transformés en revenu récurrent.")).toBeInTheDocument();
  expect(within(command).getByText("ARR non calculé.")).toBeInTheDocument();
  expect(within(command).getByText("Aucune conversion enregistrée. Les devises restent séparées.")).toBeInTheDocument();
  expect(command.textContent).toContain("1");
  expect(command.textContent).not.toContain("245320");
  expect(command.textContent).not.toContain("7960");
  expect(command.textContent).not.toContain("245 320");
  expect(within(command).queryByRole("button")).not.toBeInTheDocument();
  expect(within(command).queryByRole("textbox")).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Owner Console" })).not.toBeInTheDocument();
});

it("keeps stored currencies separate and does not invent a converted total", async () => {
  const stored = {
    ...commandFixture,
    revenue: {
      status: "stored" as const,
      amounts: [
        { currency: "CAD", amount_minor: 500 },
        { currency: "USD", amount_minor: 1200 },
      ],
      subscriptions: [{ currency: "CAD", amount_minor: 500 }],
      credit_packs: [{ currency: "USD", amount_minor: 1200 }],
      credit_pack_refunds: [],
    },
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications") ? notificationHistory
      : input.includes("/platform/command") ? stored
      : overview,
  )));
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "PMC Command" }));
  const command = await screen.findByRole("region", { name: "Commandement PMC" });
  expect((await within(command).findAllByText("CAD")).length).toBeGreaterThan(0);
  expect(within(command).getAllByText("USD").length).toBeGreaterThan(0);
  expect(command.textContent).not.toContain("17,00");
  expect(command.textContent).not.toContain("245320");
  expect(command.textContent).not.toContain("7960");
});

it("drops an MRR figure that is not a stored computation", async () => {
  const tampered = {
    ...commandFixture,
    mrr: { status: "not_connected", amounts: [{ currency: "CAD", amount_minor: 245320 }] },
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications") ? notificationHistory
      : input.includes("/platform/command") ? tampered
      : overview,
  )));
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "PMC Command" }));
  const command = await screen.findByRole("region", { name: "Commandement PMC" });
  expect(await within(command).findByRole("alert")).toHaveTextContent("ne correspond pas");
  expect(command.textContent).not.toContain("245320");
  expect(command.textContent).not.toContain("7960");
});

it("filters the company table and refuses confirmed single and group deletion", async () => {
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    if (String(input).includes("/platform/companies/deletion-requests")) {
      return new Response(JSON.stringify({ detail: { code: "company_deletion_refused" } }), {
        status: 403,
        headers: { "content-type": "application/json" },
      });
    }
    return platformFetch(input);
  });
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Entreprises" }));
  const table = await screen.findByRole("table", { name: "Entreprises clientes" });
  expect(within(table).getByRole("button", { name: "Ville" })).toBeInTheDocument();
  expect(within(table).getByText("Montréal")).toBeInTheDocument();
  expect(within(table).getByText(companySectorLabel("delivery_courier", "fr"))).toBeInTheDocument();
  expect(within(table).getByText("Health")).toBeInTheDocument();
  expect(within(table).getByText("insights")).toBeInTheDocument();
  expect(within(table).getByText("Non enregistrée")).toBeInTheDocument();
  expect(within(table).getByText("Aucun module enregistré")).toBeInTheDocument();
  expect(within(table).getByText("LIVE")).toBeInTheDocument();
  expect(within(table).getByText("TEST")).toBeInTheDocument();
  expect(within(table).getByText("Carte requise")).toBeInTheDocument();
  expect(within(table).getByText("2 Ko")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Page suivante" })).toBeDisabled();

  fireEvent.change(screen.getByRole("textbox", { name: "Rechercher une entreprise" }), { target: { value: "Montréal" } });
  expect(screen.getByText("Synthetic Alpha")).toBeInTheDocument();
  expect(screen.queryByText("Orion Santé")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Réinitialiser les filtres" }));
  expect(await screen.findByText("Orion Santé")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Inscription" }));
  const ordered = within(screen.getByRole("table", { name: "Entreprises clientes" })).getAllByRole("row").slice(1).map((row) => row.textContent ?? "");
  expect(ordered[0]).toContain("Synthetic Alpha");
  expect(ordered[1]).toContain("Orion Santé");

  const sendBlocked = screen.getByRole("button", { name: /Demander la suppression du groupe/ });
  expect(sendBlocked).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox", { name: "Sélectionner les entreprises filtrées" }));
  fireEvent.click(screen.getByRole("button", { name: "Demander la suppression du groupe (2)" }));
  const dialog = await screen.findByRole("dialog", { name: "Confirmer la demande de suppression" });
  const send = within(dialog).getByRole("button", { name: "Envoyer la demande" });
  expect(send).toBeDisabled();
  fireEvent.click(within(dialog).getByRole("checkbox", { name: "Je confirme l'envoi de cette demande de suppression" }));
  fireEvent.click(send);
  expect(await screen.findByRole("alert")).toHaveTextContent("Suppression refusée. Aucune entreprise n'a été retirée.");
  expect(screen.getByText("Synthetic Alpha")).toBeInTheDocument();
  expect(screen.getByText("Orion Santé")).toBeInTheDocument();
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/platform/companies/deletion-requests",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ company_ids: ["company-a", "company-b"], confirm: true }),
    }),
  );

  fireEvent.click(screen.getByRole("button", { name: "Demander la suppression de Orion Santé" }));
  const single = await screen.findByRole("dialog", { name: "Confirmer la demande de suppression" });
  fireEvent.click(within(single).getByRole("checkbox", { name: "Je confirme l'envoi de cette demande de suppression" }));
  fireEvent.click(within(single).getByRole("button", { name: "Envoyer la demande" }));
  await waitFor(() => expect(fetch).toHaveBeenCalledWith(
    "/api/v1/platform/companies/deletion-requests",
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ company_ids: ["company-b"], confirm: true }),
    }),
  ));
  expect(screen.getByText("Orion Santé")).toBeInTheDocument();
  expect(screen.getByText("Synthetic Alpha")).toBeInTheDocument();
});

it("persists an explicit account classification through the platform endpoint", async () => {
  const fetch = vi.fn(async (input: string, init?: RequestInit) => {
    if (init?.method === "PATCH") return Response.json({ company_id: "company-b", classification: "test" });
    return platformFetch(input);
  });
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole />);
  fireEvent.click(within(await screen.findByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Entreprises" }));
  const selector = await screen.findByRole("combobox", { name: "Classification de Orion Santé" });

  fireEvent.change(selector, { target: { value: "test" } });

  await waitFor(() => expect(fetch).toHaveBeenCalledWith(
    "/api/v1/platform/companies/company-b/classification",
    expect.objectContaining({ method: "PATCH", body: JSON.stringify({ classification: "test" }) }),
  ));
});

it("does not mark a company that has no stored coordinates", async () => {
  const payload = {
    ...overview,
    companies: [
      {
        ...overview.companies[0],
        name: "Stored Site",
        globe_visible: true,
        latitude: 45.5017,
        longitude: -73.5673,
        city: "Montréal",
        country: "CA",
        timezone: "America/Toronto",
      },
      {
        ...overview.companies[1],
        name: "Unstored Site",
        globe_visible: true,
        latitude: null,
        longitude: null,
        city: "Québec",
        country: "CA",
        timezone: "America/Toronto",
      },
    ],
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications") ? notificationHistory : payload,
  )));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });
  fireEvent.click(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Global Atlas" }));

  await waitFor(() => {
    expect(screen.getByRole("button", { name: /Stored Site/ })).toBeInTheDocument();
  });
  expect(screen.queryByRole("button", { name: /Unstored Site/ })).not.toBeInTheDocument();
  expect(screen.getByText(/coordonnées vérifiées/)).toHaveTextContent("1");
});

it("surfaces API failures instead of substituting dashboard metrics", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 503 })));
  render(<PlatformConsole />);
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("indisponibles"));
  expect(screen.queryByText("Entreprises commerciales")).not.toBeInTheDocument();
});

it("shows a popup for a newly persisted subscription and keeps its history", async () => {
  vi.useFakeTimers();
  let notifications: PlatformNotificationFixture[] = [];
  const fetch = vi.fn(async (input: string) => Response.json(
    input.includes("/platform/notifications")
      ? { scope: "platform_metadata_only", notifications }
      : overview,
  ));
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
    await Promise.resolve();
  });
  expect(fetch).toHaveBeenCalledWith(
    "/api/v1/platform/notifications",
    expect.objectContaining({ cache: "no-store" }),
  );

  notifications = [{
    id: "notification-1",
    event_type: "subscription_created",
    company_id: "company-a",
    company_name: "Synthetic Alpha",
    city: "Montréal",
    country: "CA",
    status: "trialing",
    plan: "professional",
    created_at: "2026-12-04T17:05:00Z",
  }];
  await act(async () => {
    await vi.advanceTimersByTimeAsync(15_000);
    await Promise.resolve();
  });

  const toast = screen.getAllByRole("status").find((node) => node.classList.contains("mc-toast"));
  expect(toast).toHaveTextContent("Nouvel abonnement");
  expect(toast).toHaveTextContent("Synthetic Alpha");
  fireEvent.click(screen.getByRole("button", { name: "Historique des notifications" }));
  const history = screen.getByRole("region", { name: "Événements commerciaux récents" });
  expect(within(history).getByText("Événements commerciaux récents")).toBeInTheDocument();
  expect(within(history).getByRole("button", { name: /Synthetic Alpha.*Abonnement créé/ })).toBeInTheDocument();
});

interface PlatformNotificationFixture {
  id: string;
  event_type: "subscription_created";
  company_id: string;
  company_name: string;
  city: string | null;
  country: string;
  status: string | null;
  plan: string | null;
  created_at: string;
}

it("never reports Synchronisé when the admin data failed to load", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 500 })));
  render(<PlatformConsole />);

  expect(await screen.findByRole("alert")).toHaveTextContent("Données administratives non chargées");
  const badge = screen.getByTestId("platform-sync-state");
  await waitFor(() => expect(badge).toHaveAttribute("data-sync-state", "error"));
  expect(badge).toHaveTextContent("Non synchronisé");
  expect(screen.queryByText("Synchronisé")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Réessayer" })).toBeInTheDocument();
});

it("reports Synchronisé only once the overview has actually loaded", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);

  const badge = screen.getByTestId("platform-sync-state");
  expect(badge).not.toHaveAttribute("data-sync-state", "synced");
  await waitFor(() => expect(badge).toHaveAttribute("data-sync-state", "synced"));
  expect(badge).toHaveTextContent("Synchronisé");
});

it("retries a failed load and recovers the real data", async () => {
  let calls = 0;
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    if (input.includes("/platform/overview") && calls++ === 0) return new Response(null, { status: 500 });
    return platformFetch(input);
  }));
  render(<PlatformConsole />);

  fireEvent.click(await screen.findByRole("button", { name: "Réessayer" }));
  await waitFor(() => expect(screen.getByTestId("platform-sync-state")).toHaveAttribute("data-sync-state", "synced"));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it.each([
  ["Abonnements", "Abonnements", "Abonnements par entreprise"],
  ["Crédits IA", "Crédits IA", "Consommation par entreprise"],
  ["Facturation SaaS", "Facturation et paiements", "Encaissements commerciaux par période"],
  ["Infrastructure", "Infrastructure", "Coûts d’infrastructure"],
  ["Sécurité et accès", "Sécurité", "Périmètre des données"],
  ["Rapports", "Rapports", "Statistiques détaillées indisponibles"],
  ["Paramètres PMC", "Paramètres admin", "Règles plateforme"],
])("opens the %s section from the sidebar", async (label, title, subheading) => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  const navigation = screen.getByRole("navigation", { name: "Navigation plateforme" });
  fireEvent.click(within(navigation).getByRole("button", { name: label }));
  expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: subheading })).toBeInTheDocument();
  expect(within(navigation).getByRole("button", { name: label })).toHaveAttribute("aria-current", "page");
});

it("shows incidents and health from computed checks only, never a simulated register", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  fireEvent.click(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "Incidents et santé" }));
  const view = await screen.findByTestId("mission-incidents");
  expect(within(view).getByRole("heading", { level: 1, name: "Incidents et santé" })).toBeInTheDocument();
  expect(view).toHaveTextContent("Aucun historique mesuré n’est disponible");
  expect(within(view).getAllByText("Non évalué").length).toBeGreaterThan(0);
});

it("offers no Support section while no privacy-reviewed ticket source exists", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });
  expect(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).queryByRole("button", { name: "Support" })).not.toBeInTheDocument();
});

it("keeps margins unavailable on PMC Command while costs are not connected", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  fireEvent.click(within(screen.getByRole("navigation", { name: "Navigation plateforme" })).getByRole("button", { name: "PMC Command" }));
  expect(await screen.findByRole("heading", { name: "Marges" })).toBeInTheDocument();
  expect(screen.getByText("Non calculées")).toBeInTheDocument();
});

it("opens the phone menu, reaches every admin section and closes after navigation", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  fireEvent.click(screen.getByRole("button", { name: "Ouvrir le menu" }));
  const drawer = screen.getByRole("dialog", { name: "Menu Super Admin" });
  const mobileNav = within(drawer).getByRole("navigation", { name: "Navigation mobile" });
  expect(within(mobileNav).getAllByRole("button")).toHaveLength(14);
  expect(within(mobileNav).getByRole("button", { name: "Notifications" })).toBeInTheDocument();
  expect(within(drawer).getByRole("button", { name: "Déconnexion" })).toBeInTheDocument();

  fireEvent.click(within(mobileNav).getByRole("button", { name: "Facturation SaaS" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Facturation et paiements" })).toBeInTheDocument();
  expect(screen.queryByRole("dialog", { name: "Menu Super Admin" })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Ouvrir le menu" }));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "Menu Super Admin" })).not.toBeInTheDocument();
});

it("collapses the desktop sidebar without hiding any section", async () => {
  vi.stubGlobal("fetch", vi.fn(platformFetch));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  const toggle = screen.getByRole("button", { name: "Replier la navigation" });
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(toggle);
  const expand = screen.getByRole("button", { name: "Déplier la navigation" });
  expect(expand).toHaveAttribute("aria-expanded", "false");
  const navigation = screen.getByRole("navigation", { name: "Navigation plateforme" });
  expect(within(navigation).getAllByRole("button")).toHaveLength(14);
  expect(within(navigation).getByRole("button", { name: "Notifications" })).toBeInTheDocument();
  fireEvent.click(within(navigation).getByRole("button", { name: "Rapports" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Rapports" })).toBeInTheDocument();
});

it("never renders tenant business fields in any admin section", async () => {
  const leaky = {
    ...overview,
    companies: overview.companies.map((company) => ({ ...company, owner_email: "owner@example.com", crm_clients: ["Client secret"], invoice_lines: ["Ligne privée"] })),
  };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(
    input.includes("/platform/overview") ? leaky : await (await platformFetch(input)).json(),
  )));
  render(<PlatformConsole />);
  await screen.findByRole("heading", { name: "AVENQO Mission Control" });

  const navigation = screen.getByRole("navigation", { name: "Navigation plateforme" });
  for (const [label, title] of [["Entreprises", "Platform Management"], ["Abonnements", "Abonnements"], ["Crédits IA", "Crédits IA"], ["Facturation SaaS", "Facturation et paiements"], ["Rapports", "Rapports"], ["Sécurité et accès", "Sécurité"]]) {
    fireEvent.click(within(navigation).getByRole("button", { name: label }));
    await screen.findByRole("heading", { level: 1, name: title });
    expect(screen.queryByText(/owner@example\.com|Client secret|Ligne privée/)).not.toBeInTheDocument();
  }
});
