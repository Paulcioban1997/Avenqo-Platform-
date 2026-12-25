import React from "react";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { CosmicSignupWizard } from "@/components/onboarding/cosmic-signup-wizard";
import { MyDayView } from "@/components/workspace/my-day-view";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  usePathname: () => "/signup",
}));

vi.mock("next/image", () => ({
  default: (props: React.ImgHTMLAttributes<HTMLImageElement>) => <img {...props} />,
}));

vi.mock("@/lib/i18n/locale-context", () => ({
  useLocale: () => ({ locale: "fr-CA", setLocale: vi.fn() }),
}));

vi.mock("@/components/theme-toggle", () => ({
  ThemeToggle: () => <button type="button">Theme</button>,
}));

vi.mock("@/components/region-language-selector", () => ({
  RegionLanguageSelector: () => <span>CA FR</span>,
}));

const mockApiFetch = vi.fn();
vi.mock("@/lib/api-request", () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}));

describe("Phase 5A: 9-step signup wizard & My Day workspace", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [
        {
          code: "professional",
          name: "Professional",
          module_limit: 5,
          requires_sales_contact: false,
          monthly_price_cad: 89.99,
          annual_price_cad: 899.99,
          monthly_price_usd: null,
          modules: [{ key: "crm", display_name: "CRM AI", description: "CRM", selectable: true }],
        },
      ],
    }) as unknown as typeof fetch;
  });

  it("renders 9 steps and displays Step 5 Enterprise Configuration after Sector without team size field", async () => {
    render(<CosmicSignupWizard />);
    expect(screen.getByText(/Étape 1 sur 9/i)).toBeTruthy();

    // Confirm 18+ age eligibility gate before Step 1
    expect(screen.getByTestId("age-eligibility-gate")).toBeTruthy();
    fireEvent.click(screen.getByTestId("age-gate-confirm-adult"));

    fireEvent.change(screen.getByLabelText("Prénom"), { target: { value: "Sophie" } });
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Roy" } });
    fireEvent.change(screen.getByLabelText("Courriel professionnel"), { target: { value: "sophie@example.com" } });
    fireEvent.change(screen.getByLabelText("Mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.change(screen.getByLabelText("Confirmer le mot de passe"), { target: { value: "StrongPassword!123" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    fireEvent.change(screen.getByLabelText("Dénomination légale"), { target: { value: "Transport Nord" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    fireEvent.change(screen.getByLabelText("Ville"), { target: { value: "Montréal" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    fireEvent.change(screen.getByLabelText("Secteur d'activité"), { target: { value: "transport" } });
    fireEvent.click(screen.getByTestId("signup-next-btn"));

    await waitFor(() => {
      expect(screen.getByText(/5\. Configurez votre entreprise/i)).toBeTruthy();
    });
    expect(screen.getByTestId("enterprise-config-summary")).toBeTruthy();
    expect(screen.queryByText(/Taille de l'équipe/i)).toBeNull();
  });

  it("renders MyDayView with authorized KPIs, missions, and zero AI credits consumed", async () => {
    mockApiFetch.mockResolvedValue({
      ok: true,
      json: async () => ({
        date_utc: "2026-12-23",
        user: { id: "u1", name: "Marc Chauffeur", role: "user", job_title: "Chauffeur", department: "logistics" },
        sector_code: "transport",
        sector_name_fr: "Transport / Logistique",
        enterprise_config_summary: { org_structure: "hierarchical_departments", departments: ["operations"], work_mode: "hybrid_mobile", config_version: 1 },
        missions: [{ id: "d1", reference: "DSP-1", title: "Montréal → Québec", subtitle: "Camion 18", status: "assigned", due_at: null, href: "/sector/transport/driver" }],
        priority_tasks: [],
        deadlines: [],
        alerts: [],
        required_documents: [],
        authorized_kpis: [{ label: "Mes missions assignées", value: 1 }],
        ai_prompts: ["Résume mes priorités du jour"],
        ai_credits_consumed: 0,
      }),
    });

    render(<MyDayView />);
    await waitFor(() => {
      expect(screen.getByText(/Ma journée — Marc Chauffeur/i)).toBeTruthy();
    });
    expect(screen.getByText(/DSP-1 — Montréal → Québec/i)).toBeTruthy();
    expect(screen.getByText(/0 crédit IA consommé/i)).toBeTruthy();
  });
});
