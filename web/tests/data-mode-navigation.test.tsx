import React from "react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { IntelligenceWorkspace } from "@/components/dashboard/intelligence-workspace";
import { isDaylightAt } from "@/components/global-intelligence/solar-position";
import { LOCALES } from "@/lib/i18n/locales";

const state = vi.hoisted(() => ({
  locale: "fr",
  params: new URLSearchParams(),
  identity: { company: { id: "tenant-a" }, user: { id: "user-a" } },
}));

vi.mock("next/navigation", () => ({ useSearchParams: () => state.params }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ identity: state.identity }) }));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: state.locale }) }));
vi.mock("@/components/dashboard/dashboard-view", () => ({ DashboardView: () => <h2>History view</h2> }));
vi.mock("@/components/accounting/accounting-view", () => ({ AccountingView: () => <h2>Accounting history</h2> }));
vi.mock("@/components/dashboard/live-dashboard-panel", () => ({ LiveDashboardPanel: () => <h2>Live view</h2> }));
vi.mock("@/components/global-intelligence/business-global-intelligence", () => ({
  BusinessGlobalIntelligence: ({ onOpenMode }: { onOpenMode: (mode: "live" | "history") => void }) => (
    <div>
      <h2>Globe view</h2>
      <button type="button" onClick={() => onOpenMode("live")}>site live</button>
      <button type="button" onClick={() => onOpenMode("history")}>site history</button>
    </div>
  ),
}));

const globalV3 = JSON.parse(
  readFileSync(resolve(process.cwd(), "../shared/locales/global_v3.json"), "utf8"),
) as Record<string, Record<string, string>>;

function visibleHeading(name: string) {
  return screen.queryByRole("heading", { name });
}

describe("navigation between the three data modes", () => {
  beforeEach(() => {
    state.locale = "fr";
    state.params = new URLSearchParams();
    state.identity.company.id = "tenant-a";
    window.history.replaceState(null, "", "/dashboard");
  });
  afterEach(() => cleanup());

  it("orders the tabs global, real-time, historical and writes the technical id to the URL", () => {
    render(<IntelligenceWorkspace />);
    expect(screen.getAllByRole("tab").map((tab) => tab.textContent)).toEqual([
      "Données globales",
      "Données en temps réel",
      "Données historiques",
    ]);
    expect(screen.getAllByRole("tab").map((tab) => tab.getAttribute("data-mode"))).toEqual(["global", "live", "history"]);
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(window.location.search).toBe("?mode=live");
    expect(visibleHeading("Live view")).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Données historiques" }));
    expect(window.location.search).toBe("?mode=history");
    expect(visibleHeading("History view")).toBeVisible();
  });

  it("opens the mode named by a deep link and follows later link changes", () => {
    state.params = new URLSearchParams("mode=history");
    const { rerender } = render(<IntelligenceWorkspace />);
    expect(screen.getByRole("tab", { name: "Données historiques" })).toHaveAttribute("aria-selected", "true");
    expect(visibleHeading("History view")).toBeVisible();
    state.params = new URLSearchParams("mode=live");
    rerender(<IntelligenceWorkspace />);
    expect(screen.getByRole("tab", { name: "Données en temps réel" })).toHaveAttribute("aria-selected", "true");
    expect(visibleHeading("Live view")).toBeVisible();
    state.params = new URLSearchParams("mode=unknown");
    rerender(<IntelligenceWorkspace />);
    expect(screen.getByRole("tab", { name: "Données en temps réel" })).toHaveAttribute("aria-selected", "true");
  });

  it("moves between modes with the arrow, Home and End keys", () => {
    render(<IntelligenceWorkspace />);
    const global = screen.getByRole("tab", { name: "Données globales" });
    expect(global).toHaveAttribute("tabindex", "0");
    fireEvent.keyDown(global, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Données en temps réel" })).toHaveFocus();
    fireEvent.keyDown(document.activeElement as Element, { key: "End" });
    expect(screen.getByRole("tab", { name: "Données historiques" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(document.activeElement as Element, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: "Données globales" })).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(document.activeElement as Element, { key: "Home" });
    expect(screen.getByRole("tab", { name: "Données globales" })).toHaveFocus();
  });

  it("reverses arrow keys in right-to-left documents", () => {
    document.documentElement.dir = "rtl";
    try {
      render(<IntelligenceWorkspace />);
      fireEvent.keyDown(screen.getAllByRole("tab")[0], { key: "ArrowLeft" });
      expect(screen.getAllByRole("tab")[1]).toHaveAttribute("aria-selected", "true");
    } finally {
      document.documentElement.dir = "";
    }
  });

  it("opens a site's real-time or historical data from the globe", () => {
    render(<IntelligenceWorkspace />);
    fireEvent.click(screen.getByRole("button", { name: "site live" }));
    expect(screen.getByRole("tab", { name: "Données en temps réel" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Données globales" }));
    fireEvent.click(screen.getByRole("button", { name: "site history" }));
    expect(screen.getByRole("tab", { name: "Données historiques" })).toHaveAttribute("aria-selected", "true");
    expect(window.location.search).toBe("?mode=history");
  });

  it("labels the historical mode as a snapshot rather than a real-time feed", () => {
    state.params = new URLSearchParams("mode=history");
    render(<IntelligenceWorkspace />);
    expect(screen.getByText("Un fichier importé est un instantané, pas un flux en temps réel.")).toBeVisible();
  });

  it("keeps accounting on real-time and historical modes only, even with a global deep link", () => {
    state.params = new URLSearchParams("mode=global");
    render(<IntelligenceWorkspace accounting />);
    expect(screen.getAllByRole("tab").map((tab) => tab.getAttribute("data-mode"))).toEqual(["history", "live"]);
    expect(visibleHeading("Globe view")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Choisissez votre mode de données" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Données en temps réel" }));
    expect(screen.getByText(/ne remplacent pas les écritures validées du Grand Livre/)).toBeVisible();
  });

  it("drops a previous tenant's mode link when the company changes", () => {
    state.params = new URLSearchParams("mode=live");
    window.history.replaceState(null, "", "/dashboard?mode=live");
    const { rerender } = render(<IntelligenceWorkspace />);
    expect(visibleHeading("Live view")).toBeVisible();
    state.identity.company.id = "tenant-b";
    act(() => rerender(<IntelligenceWorkspace />));
    expect(screen.getByRole("tab", { name: "Données globales" })).toHaveAttribute("aria-selected", "true");
    expect(window.location.search).toBe("");
  });

  it("names the modes in the visitor's language for all 44 locales", () => {
    for (const { code } of LOCALES) {
      state.locale = code;
      render(<IntelligenceWorkspace accounting />);
      const v3 = globalV3[code];
      const expectedChoose = code.startsWith("fr") ? "Choisissez votre mode de données" : code.startsWith("en") ? "Choose your data mode" : v3["Choose your data mode"];
      expect(screen.getByRole("heading", { level: 1 }), code).toHaveTextContent(expectedChoose);
      if (!code.startsWith("en") && !code.startsWith("fr")) {
        expect(screen.getByRole("heading", { level: 1 }).textContent, code).not.toBe("Choose your data mode");
        expect(screen.getByRole("tablist").getAttribute("aria-label"), code).not.toBe("Data modes");
      }
      cleanup();
    }
  });
});

describe("site day and night", () => {
  it("uses the same subsolar point as the globe", () => {
    const noonUtc = new Date("2026-06-21T12:00:00Z");
    expect(isDaylightAt(noonUtc, 51.5, 0)).toBe(true);
    expect(isDaylightAt(noonUtc, 35.7, 139.7)).toBe(false);
    expect(isDaylightAt(new Date("2026-12-11T17:00:00Z"), 45.5, -73.6)).toBe(true);
    expect(isDaylightAt(new Date("2026-12-11T03:00:00Z"), 45.5, -73.6)).toBe(false);
  });
});

describe("new company-space copy", () => {
  const keys = [
    "Human Resources", "Data modes", "Choose your data mode", "Open this mode", "Stored sites",
    "Interactive globe of your company’s sites", "Zoom in", "Zoom out", "Pause rotation", "Resume rotation",
    "Full screen", "Daytime", "Night-time", "Day / night", "Open real-time data", "Open historical data",
    "An imported file is a snapshot, not a real-time feed.", "Data for this site",
  ];
  it("is translated in every non-English locale", () => {
    expect(Object.keys(globalV3)).toHaveLength(44);
    for (const [code, catalog] of Object.entries(globalV3)) {
      for (const key of keys) {
        expect(catalog[key]?.trim(), `${code}:${key}`).toBeTruthy();
        if (!code.startsWith("en")) expect(catalog[key], `${code}:${key}`).not.toBe(key);
      }
    }
  });
});

describe("company-space translations are not corrupted", () => {
  it("has no replacement question marks in strings used by the company space", () => {
    const catalog = JSON.parse(readFileSync(resolve(__dirname, "../../shared/locales/global_v3.json"), "utf8")) as Record<string, Record<string, string>>;
    const sources = [
      "src/components/dashboard/intelligence-workspace.tsx",
      "src/components/global-intelligence/business-global-intelligence.tsx",
      "src/components/global-intelligence/earth-globe.tsx",
      "src/components/shell/app-shell.tsx",
    ].map((file) => readFileSync(resolve(__dirname, "..", file), "utf8")).join("\n");
    const used = Object.keys(catalog.en).filter((key) => !key.includes("?") && sources.includes(`"${key}"`));
    expect(used.length).toBeGreaterThan(20);
    const corrupted: string[] = [];
    for (const [locale, entries] of Object.entries(catalog)) {
      for (const key of used) {
        const value = entries[key];
        if (value && /\p{L}\?\p{L}|(^|\s)\?\p{L}|\p{L}\?($|[\s,.])/u.test(value)) corrupted.push(`${locale}: ${key} -> ${value}`);
      }
    }
    expect(corrupted).toEqual([]);
  });
});
