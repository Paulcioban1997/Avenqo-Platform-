import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { CANONICAL_LOCALES } from "@/lib/i18n/canonical-locales.generated";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { COMMERCIAL_PREVIEW, formatCommercialCapacity } from "@/lib/commercial-preview";
import { PlanComparison } from "@/components/plan-comparison";

afterEach(cleanup);

describe("commercial comparison", () => {
  it.each(CANONICAL_LOCALES.map(x => x.code))("separates storage, document and import limits in %s", locale => {
    const c = commercialBillingCopy(locale).comparison;
    const { container } = render(<PlanComparison locale={locale} interval="year" />);
    const table = screen.getByRole("table");
    const row = (label: string) => within(within(table).getByRole("rowheader", { name: label }).closest("tr")!).getAllByRole("cell").map(cell => cell.textContent);
    const capacity = (value: number) => formatCommercialCapacity(value, locale);
    const { base, professional, enterprise } = COMMERCIAL_PREVIEW;
    expect(row(c.totalStorage)).toEqual([capacity(base.storageQuotaBytes), capacity(professional.storageQuotaBytes), capacity(enterprise.storageQuotaBytes)]);
    expect(row(c.maxFile)).toEqual([capacity(base.maxFileBytes), capacity(professional.maxFileBytes), capacity(enterprise.maxFileBytes)]);
    expect(row(c.dataImportFile)).toEqual([capacity(base.maxImportBytes), capacity(professional.maxImportBytes), capacity(enterprise.maxImportBytes)]);
    expect(within(table).queryByRole("rowheader", { name: c.users })).not.toBeInTheDocument();
    expect(row(c.monthlyCredits)[2]).toBe(new Intl.NumberFormat(locale).format(enterprise.monthlyCredits));
    expect(row(c.sites)[2]).toBe(new Intl.NumberFormat(locale).format(enterprise.sites));
    expect(screen.queryByRole("link", { name: commercialBillingCopy(locale).trial })).not.toBeInTheDocument();
    expect(container.querySelectorAll(".comparison-mobile .comparison-row")).toHaveLength(11);
  });
  it("omits redundant signup CTA below the comparison table regardless of canSignup", () => {
    const { rerender, container } = render(<PlanComparison locale="fr-FR" interval="month" country="FR" currency="EUR" />);
    expect(container.querySelectorAll('a[href*="/signup"]')).toHaveLength(0);
    rerender(<PlanComparison locale="fr-FR" interval="month" country="FR" currency="EUR" canSignup={false} />);
    expect(container.querySelectorAll('a[href*="/signup"]')).toHaveLength(0);
    expect(screen.getByRole("table")).toBeInTheDocument();
  });
  it("clear French copy and units correspond to the existing server quotas", () => {
    const c = commercialBillingCopy("fr").comparison;
    expect(c.totalStorage).toBe("Stockage total des documents par entreprise");
    expect(c.maxFile).toBe("Taille maximale par document");
    expect(c.dataImportFile).toContain("Import de données");
    expect(c.custom).toBe("Sur devis personnalisé");
    expect(formatCommercialCapacity(COMMERCIAL_PREVIEW.base.storageQuotaBytes, "fr").replace(/\s/g, " ")).toBe("100 Go");
    expect(formatCommercialCapacity(COMMERCIAL_PREVIEW.professional.storageQuotaBytes, "fr").replace(/\s/g, " ")).toBe("300 Go");
    expect(formatCommercialCapacity(COMMERCIAL_PREVIEW.base.maxFileBytes, "fr").replace(/\s/g, " ")).toBe("250 Mo");
    expect(formatCommercialCapacity(COMMERCIAL_PREVIEW.professional.maxFileBytes, "fr").replace(/\s/g, " ")).toBe("1 Go");
  });
});
