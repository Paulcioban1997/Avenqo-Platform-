import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CosmicSignupWizard } from "@/components/onboarding/cosmic-signup-wizard";
import { formatLocalPrice } from "@/lib/master-local-prices";

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: { children: React.ReactNode; href: string }) => (
    <a href={href} {...props}>{children}</a>
  ),
}));
vi.mock("next/image", () => ({
  default: ({ alt }: { alt: string }) => <img alt={alt} />,
}));
vi.mock("@/lib/i18n/locale-context", () => ({
  useLocale: () => ({ locale: "fr", setLocale: vi.fn() }),
}));
vi.mock("@/components/region-language-selector", () => ({
  RegionLanguageSelector: () => <div data-testid="lang-selector" />,
}));
vi.mock("@/components/theme-toggle", () => ({
  ThemeToggle: () => <div data-testid="theme-toggle" />,
}));

const MOCK_PLANS = [
  {
    code: "base",
    name: "Base",
    module_limit: 2,
    requires_sales_contact: false,
    monthly_price_cad: 69.99,
    annual_price_cad: 749.99,
    monthly_price_usd: 21.99,
    modules: [
      { key: "crm", display_name: "CRM", description: "Clients", selectable: true },
      { key: "ocr", display_name: "OCR", description: "Documents", selectable: true },
      { key: "retail", display_name: "Retail", description: "Commerce", selectable: true },
    ],
  },
  {
    code: "professional",
    name: "Professional",
    module_limit: 5,
    requires_sales_contact: false,
    monthly_price_cad: 199.99,
    annual_price_cad: 2149.99,
    monthly_price_usd: 36.99,
    modules: [
      { key: "crm", display_name: "CRM", description: "Clients", selectable: true },
      { key: "ocr", display_name: "OCR", description: "Documents", selectable: true },
      { key: "retail", display_name: "Retail", description: "Commerce", selectable: true },
    ],
  },
  {
    code: "enterprise",
    name: "Enterprise",
    module_limit: null,
    requires_sales_contact: false,
    monthly_price_cad: 449.99,
    annual_price_cad: 4799.99,
    monthly_price_usd: null,
    modules: [
      { key: "crm", display_name: "CRM", description: "Clients", selectable: true },
      { key: "ocr", display_name: "OCR", description: "Documents", selectable: true },
      { key: "retail", display_name: "Retail", description: "Commerce", selectable: true },
    ],
  },
];

describe("CosmicSignupWizard (10 steps)", () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.clearAllMocks();
    window.sessionStorage.clear();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/api/v1/billing/plans")) {
          return { ok: true, json: async () => MOCK_PLANS };
        }
        return { ok: true, json: async () => ({ status: "geocoded", timezone: "America/Toronto" }) };
      }),
    );
  });

  it("navigates all 10 steps, preserves state, removes team size, configures company, and allows optional subsector", async () => {
    render(<CosmicSignupWizard />);
    expect(await screen.findByText(/Étape 1 sur 10/)).toBeInTheDocument();

    // No manual team size field anywhere
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();

    // Step 1: account fields are available immediately, with no age gate.
    expect(screen.queryByTestId("age-eligibility-gate")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Prénom"), { target: { value: "Claire" } });
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Tremblay" } });
    fireEvent.change(screen.getByLabelText("Courriel professionnel"), { target: { value: "claire@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.change(screen.getByLabelText("Confirmer le mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 2: Identity
    expect(await screen.findByText(/Étape 2 sur 10/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Dénomination légale"), { target: { value: "Transport Nord Inc." } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 3: Location (no ISO input)
    expect(await screen.findByText(/Étape 3 sur 10/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ville"), { target: { value: "Montréal" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 4: Sector required, Subsector optional ("Non précisé")
    expect(await screen.findByText(/Étape 4 sur 10/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Secteur d'activité"), { target: { value: "transport" } });
    expect(await screen.findByText("Non précisé")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 5: Enterprise Configuration Engine
    expect(await screen.findByText(/Étape 5 sur 10/)).toBeInTheDocument();
    expect(screen.getByTestId("enterprise-config-summary")).toBeInTheDocument();
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 6: Plans (still no manual team size)
    expect(await screen.findByText(/Étape 6 sur 10/)).toBeInTheDocument();
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Utilisateurs illimités")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mensuel" })).toHaveAttribute("aria-pressed", "true");
    const exactPrice = (amount: number) => (actual: string) => actual === formatLocalPrice(amount, "CAD", "fr").replace(/\s+/g, " ").trim();
    for (const amount of [69.99,199.99,449.99]) expect(screen.getByText(exactPrice(amount))).toBeInTheDocument();
    for (const amount of [749.99,2149.99,4799.99]) expect(screen.queryByText(exactPrice(amount))).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Annuel" }));
    expect(screen.getByRole("button", { name: "Annuel" })).toHaveAttribute("aria-pressed", "true");
    for (const amount of [749.99,2149.99,4799.99]) expect(screen.getByText(exactPrice(amount))).toBeInTheDocument();
    for (const amount of [69.99,199.99,449.99]) expect(screen.queryByText(exactPrice(amount))).not.toBeInTheDocument();
    expect(screen.queryByText("Utilisateurs illimités")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 7: Modules
    expect(await screen.findByText(/Étape 7 sur 10/)).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 8: Data connection optional skip
    expect(await screen.findByText(/Étape 8 sur 10/)).toBeInTheDocument();
    expect(screen.getByText("Terminer cette étape plus tard")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 9: Summary preserves previous inputs
    expect(await screen.findByText(/Étape 9 sur 10/)).toBeInTheDocument();
    expect(screen.getByText(/Transport Nord Inc\./)).toBeInTheDocument();
    expect(screen.getByText(/\(Annuel\)/)).toBeInTheDocument();
    expect(screen.queryByTestId("signup-activate-btn")).not.toBeInTheDocument();
    expect(screen.getByTestId("signup-next-btn")).toBeInTheDocument();
    expect(screen.getByTestId("age-eligibility-gate")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("age-gate-minor-btn"));
    expect(screen.getByTestId("age-gate-minor-notice")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("age-gate-confirm-adult"));
    expect(screen.queryByTestId("age-eligibility-gate")).not.toBeInTheDocument();

    // Back preserves state
    fireEvent.click(screen.getByRole("button", { name: "Précédent" }));
    expect(await screen.findByText(/Étape 8 sur 10/)).toBeInTheDocument();
  });

    it("requires the custom name, keeps subsector optional and submits actual activity and description", async () => {
      window.sessionStorage.clear();
      const request = vi.fn(async (url: string, init?: RequestInit) => {
        if (url.includes("/billing/plans")) return { ok: true, json: async () => MOCK_PLANS };
        if (url.includes("/api/auth/register")) {
          const payload = JSON.parse(String(init?.body));
          expect(payload.industry).toBe("Apiculture biologique");
          expect(payload.business_description).toBe("Gestion des ruches");
          expect(payload.enterprise_config.business_description).toBe("Gestion des ruches");
          expect(payload.sector_code).toBe("custom");
          expect(payload.subsector_code).toBeNull();
          expect(payload.is_adult_18_plus).toBe(true);
          expect(payload.billing_cycle).toBe("annual");
          return { ok: true, json: async () => ({ message: "Compte créé" }) };
        }
        return { ok: true, json: async () => ({ activities: [] }) };
      });
      vi.stubGlobal("fetch", request);
      render(<CosmicSignupWizard />);
      expect(screen.queryByTestId("age-eligibility-gate")).not.toBeInTheDocument();
      for (const [label, value] of [["Prénom", "Claire"], ["Nom", "Test"], ["Courriel professionnel", "claire@example.com"], ["Mot de passe", "StrongPassword!123"], ["Confirmer le mot de passe", "StrongPassword!123"]]) {
        fireEvent.change(screen.getByLabelText(label), { target: { value } });
      }
      const next = () => fireEvent.click(screen.getByTestId("signup-next-btn"));
      next();
      fireEvent.change(screen.getByLabelText("Dénomination légale"), { target: { value: "Ruches Test" } });
      next();
      fireEvent.change(screen.getByLabelText("Ville"), { target: { value: "Montréal" } });
      next();
      fireEvent.change(screen.getByLabelText("Secteur d'activité"), { target: { value: "custom" } });
      next();
      expect(screen.getByText("Indiquez le nom de votre secteur (2 à 120 caractères).")).toBeInTheDocument();
      fireEvent.change(screen.getByLabelText("Nom de votre secteur"), { target: { value: "Apiculture biologique" } });
      fireEvent.change(screen.getByLabelText("Décrivez votre entreprise avec vos mots (facultatif)"), { target: { value: "Gestion des ruches" } });
      next(); next();
      expect(screen.getByText(/Étape 6 sur 10/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Annuel" }));
      next(); next(); next();
      expect(screen.getByText(/Étape 9 sur 10/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("checkbox"));
      next();
      expect(screen.getByText("Veuillez confirmer votre admissibilité avant l'activation du compte.")).toBeInTheDocument();
      expect(request.mock.calls.some(([url]) => url.includes("/api/auth/register"))).toBe(false);
      fireEvent.click(screen.getByTestId("age-gate-confirm-adult"));
      next();
      expect(screen.getByTestId("signup-payment-step")).toBeInTheDocument();
      expect(screen.getByText("Moyen de paiement non configuré")).toBeInTheDocument();
      expect(request.mock.calls.some(([url]) => url.includes("/api/auth/register") || url.includes("/billing/checkout"))).toBe(false);
      fireEvent.click(screen.getByTestId("signup-activate-btn"));
      await waitFor(() => expect(request.mock.calls.some(([url]) => url.includes("/api/auth/register"))).toBe(true));
      expect(await screen.findByText("Compte créé")).toBeInTheDocument();
    });
});

