import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CosmicSignupWizard } from "@/components/onboarding/cosmic-signup-wizard";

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
    monthly_price_cad: 39.99,
    annual_price_cad: 399.99,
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
    monthly_price_cad: 89.99,
    annual_price_cad: 899.99,
    monthly_price_usd: 36.99,
    modules: [
      { key: "crm", display_name: "CRM", description: "Clients", selectable: true },
      { key: "ocr", display_name: "OCR", description: "Documents", selectable: true },
      { key: "retail", display_name: "Retail", description: "Commerce", selectable: true },
    ],
  },
];

describe("CosmicSignupWizard (8 steps)", () => {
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

  it("navigates all 9 steps, preserves state, removes team size, configures company, and allows optional subsector", async () => {
    render(<CosmicSignupWizard />);
    expect(await screen.findByText(/Étape 1 sur 9/)).toBeInTheDocument();

    // No manual team size field anywhere
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();

    // Step 1: Confirm 18+ age eligibility gate (1-click for adults) + Account
    expect(screen.getByTestId("age-eligibility-gate")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("age-gate-minor-btn"));
    expect(screen.getByTestId("age-gate-minor-notice")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("age-gate-confirm-adult"));
    expect(screen.queryByTestId("age-eligibility-gate")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Prénom"), { target: { value: "Claire" } });
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Tremblay" } });
    fireEvent.change(screen.getByLabelText("Courriel professionnel"), { target: { value: "claire@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.change(screen.getByLabelText("Confirmer le mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 2: Identity
    expect(await screen.findByText(/Étape 2 sur 9/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Dénomination légale"), { target: { value: "Transport Nord Inc." } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 3: Location (no ISO input)
    expect(await screen.findByText(/Étape 3 sur 9/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ville"), { target: { value: "Montréal" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 4: Sector required, Subsector optional ("Non précisé")
    expect(await screen.findByText(/Étape 4 sur 9/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Secteur d'activité"), { target: { value: "transport" } });
    expect(await screen.findByText("Non précisé")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 5: Enterprise Configuration Engine
    expect(await screen.findByText(/Étape 5 sur 9/)).toBeInTheDocument();
    expect(screen.getByTestId("enterprise-config-summary")).toBeInTheDocument();
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 6: Plans (still no manual team size)
    expect(await screen.findByText(/Étape 6 sur 9/)).toBeInTheDocument();
    expect(screen.queryByText(/Taille de l'équipe/i)).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("1 à 3 utilisateurs inclus")).toBeInTheDocument());
    expect(screen.getByText("1 à 10 utilisateurs inclus")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 7: Modules
    expect(await screen.findByText(/Étape 7 sur 9/)).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 8: Data connection optional skip
    expect(await screen.findByText(/Étape 8 sur 9/)).toBeInTheDocument();
    expect(screen.getByText("Terminer cette étape plus tard")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    // Step 9: Summary preserves previous inputs
    expect(await screen.findByText(/Étape 9 sur 9/)).toBeInTheDocument();
    expect(screen.getByText(/Transport Nord Inc\./)).toBeInTheDocument();
    expect(screen.getByTestId("signup-activate-btn")).toBeInTheDocument();

    // Back preserves state
    fireEvent.click(screen.getByRole("button", { name: "Précédent" }));
    expect(await screen.findByText(/Étape 8 sur 9/)).toBeInTheDocument();
  });
});
