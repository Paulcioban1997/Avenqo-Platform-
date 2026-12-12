import { afterEach, describe, expect, it } from "vitest";

import { applyPremiumTheme, buildPremiumThemeCss, derivePremiumThemeTokens } from "@/lib/themes/apply-premium-theme";
import { ALL_30_THEMES, getThemeById } from "@/lib/themes/theme-catalog";
import { contrastRatio } from "@/lib/themes/theme-contrast";
import {
  applyThemePreferences,
  hasPersonalTheme,
  previewPremiumTheme,
  restoreActiveTheme,
  setBrandTheme,
  setPersonalTheme,
  toPremiumColors,
} from "@/lib/themes/theme-runtime";

const root = () => document.documentElement;

afterEach(() => {
  setPersonalTheme(null);
  setBrandTheme(null);
});

describe("premium theme tokens (all 30 themes)", () => {
  it.each(ALL_30_THEMES.map((theme) => [theme.id, theme] as const))("%s keeps text, chart and button contrast", (_id, theme) => {
    const t = derivePremiumThemeTokens(toPremiumColors(theme));
    const surfaces = [t.canvas, t.card, t.raised, t.strong, t.subtle, t.inset];
    for (const surface of surfaces) {
      expect(contrastRatio(t.text, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(t.muted, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(t.primaryText, surface)).toBeGreaterThanOrEqual(4.5);
      expect(contrastRatio(t.accentText, surface)).toBeGreaterThanOrEqual(4.5);
    }
    for (const chart of t.charts) {
      for (const surface of [t.canvas, t.card, t.raised]) {
        expect(contrastRatio(chart, surface)).toBeGreaterThanOrEqual(3);
      }
    }
    expect(contrastRatio(t.onButton, t.buttonSurface)).toBeGreaterThanOrEqual(4.5);
  });

  it("emits scoped CSS that never touches unrelated pages and styles charts", () => {
    const css = buildPremiumThemeCss(toPremiumColors(getThemeById("emerald_enterprise")));
    expect(css).toContain("html[data-premium-theme]");
    expect(css).toContain("[data-avenqo-chart]");
    expect(css).toContain("@layer utilities");
  });
});

describe("premium theme runtime", () => {
  it("applies, previews, restores and clears a theme on the document", () => {
    const aurora = toPremiumColors(getThemeById("aurora_light"));
    const emerald = toPremiumColors(getThemeById("emerald_enterprise"));

    setPersonalTheme(aurora);
    expect(root().dataset.premiumTheme).toBe("aurora_light");
    expect(root().classList.contains("dark")).toBe(false);
    expect(hasPersonalTheme()).toBe(true);

    previewPremiumTheme(emerald);
    expect(root().dataset.premiumTheme).toBe("emerald_enterprise");

    restoreActiveTheme();
    expect(root().dataset.premiumTheme).toBe("aurora_light");

    setPersonalTheme(null);
    expect(hasPersonalTheme()).toBe(false);
    expect(root().dataset.premiumTheme).toBeUndefined();
    expect(document.getElementById("avenqo-premium-theme-style")).toBeNull();
  });

  it("lets a personal choice win over company branding, and falls back to branding", () => {
    setBrandTheme({ ...toPremiumColors(getThemeById("avenqo_obsidian")), id: "tenant-brand" });
    expect(root().dataset.premiumTheme).toBe("tenant-brand");

    applyThemePreferences({ has_explicit_theme: true, theme_id: "rose_quartz" });
    expect(root().dataset.premiumTheme).toBe("rose_quartz");

    applyThemePreferences({ has_explicit_theme: false, theme_id: "avenqo_obsidian" });
    expect(hasPersonalTheme()).toBe(false);
    expect(root().dataset.premiumTheme).toBe("tenant-brand");
  });

  it("applyPremiumTheme(null) removes the style and theme attributes", () => {
    applyPremiumTheme(toPremiumColors(getThemeById("deep_ocean")));
    expect(document.getElementById("avenqo-premium-theme-style")).not.toBeNull();
    applyPremiumTheme(null);
    expect(document.getElementById("avenqo-premium-theme-style")).toBeNull();
    expect(root().dataset.tenantTheme).toBeUndefined();
  });
});
