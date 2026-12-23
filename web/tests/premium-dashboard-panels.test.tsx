import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DynamicKpiItem } from "@/components/common/kpi-library-drawer";
import { ActivityPanel, ProductsPanel, RegionPanel, StatusPanel, buildActivity } from "@/components/premium/dashboard-panels";
import { PremiumKpiCard } from "@/components/premium/kpi-card";
import { premiumCopy } from "@/components/premium/premium-copy";
import { locateRegion } from "@/components/premium/geo-centroids";

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: { children: React.ReactNode; href: string } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => <a href={href} {...props}>{children}</a>,
}));

afterEach(cleanup);

const copy = premiumCopy("fr");

function kpi(overrides: Partial<DynamicKpiItem> = {}): DynamicKpiItem {
  return {
    key: "revenue",
    category: "sales",
    epistemological_tier: "observed",
    label_fr: "Revenus",
    label_en: "Revenue",
    unit: "count",
    calculable: true,
    visible: true,
    enabled_by_user: true,
    value: 1200,
    change_percent: 4.5,
    formula_fr: "Somme des ventes",
    provenance_fr: "Source importée",
    ...overrides,
  } as DynamicKpiItem;
}

describe("premium KPI card", () => {
  it("renders a calculable KPI with its delta and exposes its formula", () => {
    render(<PremiumKpiCard item={kpi()} locale="fr" icon={<i />} accent="#22c55e" sparkline={[1, 2, 3]} sparklineAria="Tendance" />);
    expect(screen.getByText("Revenus")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Tendance" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Formule et provenance/ }));
    expect(screen.getByText(/Somme des ventes/)).toBeInTheDocument();
  });

  it("never renders a KPI that is not calculable or has no value", () => {
    const { container, rerender } = render(<PremiumKpiCard item={kpi({ calculable: false })} locale="fr" icon={<i />} accent="#000" />);
    expect(container).toBeEmptyDOMElement();
    rerender(<PremiumKpiCard item={kpi({ value: null })} locale="fr" icon={<i />} accent="#000" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("does not draw a sparkline without at least two real points", () => {
    render(<PremiumKpiCard item={kpi()} locale="fr" icon={<i />} accent="#000" sparkline={[5]} sparklineAria="Tendance" />);
    expect(screen.queryByRole("img", { name: "Tendance" })).not.toBeInTheDocument();
  });
});

describe("premium dashboard panels", () => {
  it("shows a pedagogical empty state instead of invented product sales", () => {
    render(<ProductsPanel copy={copy} intlLocale="fr-CA" sales={{ status: "empty", currency: "CAD", products: [], categories: [] }} />);
    expect(screen.getByRole("note")).toBeInTheDocument();
  });

  it("lists real products only and offers the category tab only when categories exist", () => {
    render(<ProductsPanel copy={copy} intlLocale="fr-CA" sales={{ status: "ready", currency: "CAD", products: [{ name: "Produit réel", revenue: 100, changePercent: 5 }], categories: [] }} />);
    expect(screen.getByText("Produit réel")).toBeInTheDocument();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
  });

  it("keeps the map honest: empty regions give guidance and no markers", () => {
    render(<RegionPanel copy={copy} items={[]} currency="CAD" intlLocale="fr-CA" loading={false} />);
    expect(screen.getByRole("note")).toBeInTheDocument();
  });

  it("merges dashboard events and connector syncs, newest first, capped to five", () => {
    const now = Date.now();
    const entries = buildActivity(
      [{ kind: "dataset_imported", title: "fichier.csv", occurred_at: new Date(now - 3600e3).toISOString() }, { kind: "x" }],
      [{ id: "1", provider: "shopify", status: "failed", timestamp: new Date(now - 60e3).toISOString() }],
    );
    expect(entries.map((entry) => entry.title)).toEqual(["shopify", "fichier.csv"]);
    expect(entries[0].kind).toBe("sync_failed");
    expect(buildActivity(undefined, null)).toEqual([]);
  });

  it("renders the activity empty state when there is nothing to show", () => {
    render(<ActivityPanel copy={copy} entries={[]} intlLocale="fr-CA" loading={false} />);
    expect(screen.getByRole("note")).toBeInTheDocument();
  });

  it("renders measured states only and labels unmeasured rows as such", () => {
    render(
      <StatusPanel
        copy={copy}
        status={{ loading: false, overall: "unknown", rows: [{ id: "api", state: "unknown" }, { id: "database", state: "ok" }] }}
      />,
    );
    expect(screen.getByTestId("status-panel")).toHaveTextContent(copy.stateUnknown);
    expect(screen.getByTestId("status-panel")).toHaveTextContent(copy.stateOk);
  });
});

describe("region lookup", () => {
  it("places known regions and refuses to guess unknown ones", () => {
    expect(locateRegion("Canada")).not.toBeNull();
    expect(locateRegion("Zone inconnue XYZ")).toBeNull();
  });
});
