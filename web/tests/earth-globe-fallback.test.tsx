import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EarthGlobe } from "@/components/global-intelligence/earth-globe";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));

describe("EarthGlobe without WebGL", () => {
  it("lists stored sites with country, city, timezone, and local time", () => {
    vi.stubGlobal("WebGLRenderingContext", undefined);
    const onSelect = vi.fn();
    render(
      <EarthGlobe
        markers={[{
          id: "site-1",
          name: "Atelier Montréal",
          latitude: 45.5017,
          longitude: -73.5673,
          city: "Montréal",
          country: "Canada",
          timezone: "America/Toronto",
        }]}
        ariaLabel="Globe des sites"
        emptyMessage="Aucun site enregistré"
        fallbackMessage="Rendu 3D indisponible"
        onSelect={onSelect}
      />,
    );

    expect(screen.getByText("Rendu 3D indisponible")).toBeVisible();
    const site = screen.getByRole("button", { name: /Atelier Montréal/ });
    expect(site).toHaveTextContent("Montréal, Canada");
    expect(site).toHaveTextContent("America/Toronto");
    expect(site).toHaveTextContent("Heure locale");
    fireEvent.click(site);
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: "site-1" }));
    vi.unstubAllGlobals();
  });
});
