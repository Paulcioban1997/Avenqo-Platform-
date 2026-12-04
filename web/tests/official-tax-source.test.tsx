import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { OfficialTaxSourceLinks, type OfficialTaxSource } from "@/components/accounting/official-tax-source";

afterEach(cleanup);
const source: OfficialTaxSource = {
  authority: "CRA", edition: "2026", source_verified_on: "2026-12-04",
  page_fr: "https://www.canada.ca/fr/agence-revenu/services/formulaires-publications/formulaires/t4.html",
  page_en: "https://www.canada.ca/en/revenue-agency/services/forms-publications/forms/t4.html",
  pdf_fr: "https://www.canada.ca/content/dam/cra-arc/formspubs/pbg/t4/t4-26b.pdf",
  pdf_en: "https://www.canada.ca/content/dam/cra-arc/formspubs/pbg/t4/t4-26b.pdf",
  pdf_languages: ["fr", "en"], pdf_kind: "print", document_kind: "government_blank_original",
  automatic_population_supported: false, government_submission_supported: false,
};

it("separates a blank official original from an AVENQO preparation without remote embedding", () => {
  const { container } = render(<OfficialTaxSourceLinks source={source} isFr />);
  expect(screen.getByText(/remplissage automatique.*pas encore intégré/)).toBeInTheDocument();
  const pdf = screen.getByRole("link", { name: "Ouvrir le PDF officiel vierge" });
  expect(pdf).toHaveAttribute("href", source.pdf_fr);
  expect(pdf).toHaveAttribute("rel", "noopener noreferrer");
  expect(pdf).toHaveAttribute("referrerpolicy", "no-referrer");
  expect(container.querySelector("iframe,embed,object")).toBeNull();
});

it("never creates a link for absent editions or an untrusted URL", () => {
  const { rerender } = render(<OfficialTaxSourceLinks source={null} isFr />);
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  for (const url of ["javascript:alert(1)", "https://www.canada.ca.evil.test/private", "https://www.canada.ca/form?company_id=private", "https://user:password@www.canada.ca/form"]) {
    rerender(<OfficialTaxSourceLinks source={{ ...source, pdf_fr: url }} isFr />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  }
});

it("identifies French-only originals and explains fillable-PDF use in English", () => {
  render(<OfficialTaxSourceLinks source={{ ...source, pdf_languages: ["fr"], pdf_kind: "fillable" }} isFr={false} />);
  expect(screen.getByRole("link", { name: "Open blank official PDF (French)" })).toBeInTheDocument();
  expect(screen.getByText(/Automatic filling.*not yet integrated/)).toBeInTheDocument();
  expect(screen.getByText(/download it and open it in Acrobat Reader/)).toBeInTheDocument();
});
