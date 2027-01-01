import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LocaleProvider } from "@/lib/i18n/locale-context";
import { AvenqoLiveExperience } from "@/components/live-experience/avenqo-live-experience";
import { PlanComparison } from "@/components/plan-comparison";
import { StructuredData } from "@/components/structured-data";
import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";
import ContactPage from "@/app/contact/page";

vi.mock("next/image", () => ({
  default: (props: Record<string, unknown>) => {
    const { priority: _p, ...rest } = props;
    return <img {...(rest as React.ImgHTMLAttributes<HTMLImageElement>)} />;
  },
}));

describe("Phase 0 public experience cleanup", () => {
  beforeEach(() => {
    window.localStorage.setItem("avenqo-locale", "fr");
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
  });

  it("removes redundant toggles, conversion bar, IA Central badge, and verified-outcome wording from live demo", () => {
    const { container } = render(
      <LocaleProvider>
        <AvenqoLiveExperience />
      </LocaleProvider>,
    );
    const text = container.textContent || "";
    expect(text).not.toMatch(/Son coupé|Mouvement réduit|Convaincu par la démonstration|Résultat IA vérifié|Indicateur d'impact vérifié|IA Central/i);
    expect(text).toMatch(/Exemple de résultat IA|Simulation illustrative/i);
  });

  it("removes redundant signup CTA below plan comparison table", () => {
    const { container } = render(
      <LocaleProvider>
        <PlanComparison locale="fr" interval="month" country="CA" currency="CAD" canSignup />
      </LocaleProvider>,
    );
    expect(container.querySelectorAll('a[href*="/signup"]')).toHaveLength(0);
  });

  it("shows 24-48h response commitment on Contact page", () => {
    render(
      <LocaleProvider>
        <ContactPage />
      </LocaleProvider>,
    );
    expect(screen.getByText("Engagement de réponse 24-48h")).toBeInTheDocument();
  });

  it("syncs SEO structured data dynamically from COMMERCIAL_PREVIEW / MASTER_CATALOG", () => {
    const { container } = render(<StructuredData />);
    const scripts = Array.from(container.querySelectorAll('script[type="application/ld+json"]'));
    const json = scripts.map((s) => s.textContent || "").join("\n");
    expect(json).toContain(COMMERCIAL_PREVIEW.base.monthly.toFixed(2));
    expect(json).toContain(COMMERCIAL_PREVIEW.professional.monthly.toFixed(2));
    expect(json).toContain(COMMERCIAL_PREVIEW.enterprise.monthly.toFixed(2));
    expect(json).not.toContain('"39.99"');
    expect(json).not.toContain('"89.99"');
  });
});
