import { describe, expect, it } from "vitest";
import { ALL_30_THEMES, DEFAULT_THEME_ID, getRecommendedThemes } from "@/lib/themes/theme-catalog";

describe("premium theme catalog integrity", () => {
  it("exposes exactly thirty unique official themes with required tokens", () => {
    expect(ALL_30_THEMES).toHaveLength(30);
    for (const theme of ALL_30_THEMES) {
      expect(theme.id).toBeTruthy();
      expect(theme.primary_color).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(theme.secondary_color).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(theme.accent_color).toMatch(/^#[0-9A-Fa-f]{6}$/);
      expect(["dark", "light"]).toContain(theme.mode);
      expect(["corporate", "luxury", "tech", "creative", "nature"]).toContain(theme.category);
      expect(theme.preview_gradient).toContain("linear-gradient");
      expect(theme.font_family).toBeTruthy();
    }
  });

  it("keeps the default and top-five recommendations stable", () => {
    expect(DEFAULT_THEME_ID).toBe("avenqo_obsidian");
    const recommended = getRecommendedThemes().map((theme) => theme.id);
    expect(recommended).toEqual([
      "avenqo_obsidian",
      "titanium_minimal",
      "emerald_enterprise",
      "midnight_gold",
      "galaxy_orbit",
    ]);
  });
});
