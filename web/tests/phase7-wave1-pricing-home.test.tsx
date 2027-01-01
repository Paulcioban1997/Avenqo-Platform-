import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { COMMERCIAL_PREVIEW, formatCommercialStorageBytes } from "@/lib/commercial-preview";
import { SidebarCredits } from "@/components/premium/workspace-chrome";

describe("Phase 6.1 / Phase 7 Wave 1 commercial parity & storage", () => {
  it("exposes unified Enterprise monthly/annual pricing and storage limits", () => {
    expect(COMMERCIAL_PREVIEW.enterprise.monthly).toBe(449.99);
    expect(COMMERCIAL_PREVIEW.enterprise.annual).toBe(4799.99);
    expect(COMMERCIAL_PREVIEW.base.maxUsers).toBeNull();
    expect(COMMERCIAL_PREVIEW.professional.maxUsers).toBeNull();
    expect(COMMERCIAL_PREVIEW.enterprise.maxUsers).toBeNull();
    expect(COMMERCIAL_PREVIEW.base.storageLabelFr).toContain("250 Go");
    expect(COMMERCIAL_PREVIEW.professional.storageLabelFr).toContain("750 Go");
    expect(COMMERCIAL_PREVIEW.enterprise.storageLabelFr).toContain("2 To");
  });

  it("formats commercial byte units in Mo/Go/To (FR) and MB/GB/TB (EN)", () => {
    expect(formatCommercialStorageBytes(250 * 1024 ** 2, "fr")).toBe("250 Mo");
    expect(formatCommercialStorageBytes(500 * 1024 ** 3, "fr")).toBe("500 Go");
    expect(formatCommercialStorageBytes(2 * 1024 ** 4, "fr")).toBe("2 To");
    expect(formatCommercialStorageBytes(5 * 1024 ** 3, "en")).toBe("5 GB");
  });

  it("separates plan credits from purchased bonus credits without exceeding 100%", () => {
    render(
      <SidebarCredits
        locale="fr"
        remaining={26500}
        limit={26500}
        monthlyAllocation={25000}
        monthlyRemaining={25000}
        purchasedRemaining={1500}
        planName="Professional"
        title="Crédits IA"
        loadingLabel="Chargement"
        onRetry={() => {}}
        retryLabel="Réessayer"
        canOpenBilling={true}
      />,
    );
    expect(screen.getByTestId("sidebar-credits").textContent).toContain("100%");
    expect(screen.getByTestId("sidebar-credits").querySelector("circle")).toBeNull();
    expect(screen.getByTestId("sidebar-extra-credits").textContent).toContain("1");
    expect(screen.getByTestId("sidebar-extra-credits").textContent).toContain("500");
  });
});
