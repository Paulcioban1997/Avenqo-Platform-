import React from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QualityPanel } from "@/components/premium/dashboard-panels";
import { premiumCopy } from "@/components/premium/premium-copy";
import type { QualityState, QualityView } from "@/components/premium/use-dashboard-extras";
import { qualityCopyFor } from "@/lib/i18n/quality-copy";

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: { children: React.ReactNode; href: string } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => <a href={href} {...props}>{children}</a>,
}));

afterEach(cleanup);

const entry = (key: string, value: number | null, extra: Record<string, unknown> = {}) => ({
  key, value, level: "good", applicable: value !== null, affects_headline: key === "quality" || key === "completeness", components: [], reasons: [{ code: "no_issue" }], ...extra,
});

function view(overrides: Partial<QualityView["method"]> = {}): QualityView {
  return {
    headline: 93,
    scores: [
      { key: "coverage", value: 96, applicable: true },
      { key: "completeness", value: 94, applicable: true },
      { key: "freshness", value: null, applicable: false },
      { key: "quality", value: 93, applicable: true },
    ],
    method: {
      engineVersion: "quality-v2",
      historical: true,
      recomputeRecommended: false,
      entries: [
        { key: "quality", entry: entry("quality", 93.1, { components: [{ code: "validity", value: 95.2 }, { code: "uniqueness", value: 99 }], reasons: [{ code: "invalid_values", params: { n: 42 } }] }) },
        { key: "completeness", entry: entry("completeness", 94.4) },
        { key: "coverage", entry: entry("coverage", 96.2) },
        { key: "freshness", entry: entry("freshness", null, { reasons: [{ code: "no_date_column" }] }) },
      ],
      ...overrides,
    },
  };
}

function renderPanel(state: QualityState, locale = "fr") {
  return render(
    <div className="pw-root">
      <QualityPanel copy={premiumCopy(locale)} state={state} sources={[]} selectedId={null} onSelect={() => undefined} intlLocale={locale} locale={locale} />
    </div>,
  );
}

describe("reliability score and its methodology", () => {
  it("shows the server score and explains the method from the returned sub-scores only", () => {
    renderPanel({ status: "ready", view: view() });
    const copy = premiumCopy("fr");
    expect(screen.getByText(copy.reliabilityScore)).toBeTruthy();
    expect(screen.getByText("93%")).toBeTruthy();
    expect(screen.queryByTestId("reliability-method")).toBeNull();

    fireEvent.click(screen.getByTestId("reliability-method-toggle"));
    const dialog = screen.getByTestId("reliability-method");
    expect(within(dialog).getByText(copy.reliabilityMethodIntro)).toBeTruthy();
    const quality = qualityCopyFor("fr");
    expect(within(dialog).getByText(quality["component.validity"])).toBeTruthy();
    expect(within(dialog).getByText(quality["reason.invalid_values"].replace("{n}", "42"))).toBeTruthy();
    expect(within(dialog).getByText(quality["reason.no_date_column"])).toBeTruthy();
    expect(within(dialog).getAllByText(quality.informational).length).toBeGreaterThan(0);
    expect(within(dialog).getByTestId("reliability-engine").textContent).toBe(copy.reliabilityMethodEngine.replace("{version}", "quality-v2"));
    expect(within(dialog).getByTestId("reliability-score-freshness").textContent).toContain(copy.qualityNotApplicable);
  });

  it("closes with Escape and flags a stale stored score", () => {
    renderPanel({ status: "ready", view: view({ recomputeRecommended: true }) }, "en");
    fireEvent.click(screen.getByTestId("reliability-method-toggle"));
    expect(screen.getByText(qualityCopyFor("en").outdated)).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByTestId("reliability-method")).toBeNull();
    expect(screen.getByTestId("reliability-method-toggle").getAttribute("aria-expanded")).toBe("false");
  });

  it.each(["ar", "ja", "sw"])("renders the explanation in %s", (locale) => {
    renderPanel({ status: "ready", view: view() }, locale);
    fireEvent.click(screen.getByTestId("reliability-method-toggle"));
    const dialog = screen.getByTestId("reliability-method");
    expect(within(dialog).getByText(premiumCopy(locale).reliabilityMethodIntro)).toBeTruthy();
    expect(within(dialog).getByText(qualityCopyFor(locale)["component.validity"])).toBeTruthy();
  });

  it("never invents a score without source or computation", () => {
    const copy = premiumCopy("fr");
    renderPanel({ status: "no-source" });
    expect(screen.getByText(copy.qualityNoSource)).toBeTruthy();
    expect(screen.queryByTestId("reliability-method-toggle")).toBeNull();
    cleanup();
    renderPanel({ status: "not-computed" });
    expect(screen.getByText(copy.qualityNotComputed)).toBeTruthy();
    expect(screen.queryByText(/%/)).toBeNull();
  });
});
