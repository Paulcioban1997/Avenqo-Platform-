import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PlatformConsole } from "@/components/admin/platform-console";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/components/theme-toggle", () => ({ ThemeToggle: () => <button>Thème</button> }));
afterEach(() => { vi.unstubAllGlobals(); });

it("loads only allowlisted SaaS metadata without customer navigation or fake KPIs", async () => {
  const fetch = vi.fn(async () => Response.json({ companies_count: 2, active_subscriptions: 1, ai_credits_used: 12, ai_credits_period: "2026-12", countries: { CA: 2 }, sectors: {}, avenqo_collected_revenue: [{ currency: "CAD", amount_minor: 2999 }], companies: [{ id: "a", name: "Synthetic Alpha", country: "CA", sector: "Transport", plan: "base" }] }));
  vi.stubGlobal("fetch", fetch);
  render(<PlatformConsole/>);
  expect(await screen.findByText("Synthetic Alpha")).toBeInTheDocument();
  expect(screen.getByText(/Les données métier des clients sont privées/)).toBeInTheDocument();
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/api/v1/platform/overview"), expect.anything());
});

it("shows an error instead of fabricated platform metrics", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 503 })));
  render(<PlatformConsole/>);
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("indisponibles"));
  expect(screen.queryByText("Entreprises abonnées")).not.toBeInTheDocument();
});
