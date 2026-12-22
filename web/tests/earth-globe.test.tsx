import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EarthGlobe } from "@/components/global-intelligence/earth-globe";

vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));

describe("EarthGlobe", () => {
  it("renders safely with arcs, focusTarget, and showLegend in fallback mode without WebGL", () => {
    render(
      <EarthGlobe
        markers={[{
          id: "site-mtl",
          name: "Montréal",
          city: "Montréal",
          country: "Canada",
          timezone: "America/Toronto",
          latitude: 45.5017,
          longitude: -73.5673,
        }]}
        arcs={[{
          id: "arc-mtl-yyz",
          fromLat: 45.5017,
          fromLng: -73.5673,
          toLat: 43.6532,
          toLng: -79.3832,
          kind: "delivery",
        }]}
        pulses={[{
          id: "pulse-tyo",
          latitude: 35.6762,
          longitude: 139.6503,
          kind: "sale",
          label: "Sale Tokyo",
        }]}
        focusTarget={{ latitude: 45.5017, longitude: -73.5673, zoom: 0.9 }}
        showLegend
        ariaLabel="Globe test"
        emptyMessage="Aucun site"
        fallbackMessage="WebGL indisponible"
      />,
    );

    expect(screen.getAllByLabelText("Globe test").length).toBeGreaterThan(0);
    expect(screen.getByText("WebGL indisponible")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Montréal/ })).toBeInTheDocument();
  });
});
