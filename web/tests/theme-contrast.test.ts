import { describe, expect, it } from "vitest";
import { ALL_30_THEMES } from "@/lib/themes/theme-catalog";
import { accessibleSurface, contrastRatio, readableText } from "@/lib/themes/theme-contrast";

describe("theme shell contrast", () => {
  it("keeps the official catalog at 30 themes", () => {
    expect(ALL_30_THEMES).toHaveLength(30);
    expect(new Set(ALL_30_THEMES.map((theme) => theme.id)).size).toBe(30);
  });

  it.each(ALL_30_THEMES.map((theme) => [theme.id, theme.secondary_color, theme.primary_color, theme.accent_color]))(
    "%s keeps readable shell, button, and accent text",
    (_id, secondary, primary, accent) => {
      expect(contrastRatio(readableText(secondary), secondary)).toBeGreaterThanOrEqual(4.5);
      const surface = accessibleSurface(primary);
      expect(contrastRatio(readableText(surface), surface)).toBeGreaterThanOrEqual(4.5);
      const accentSurface = accessibleSurface(accent);
      expect(contrastRatio(readableText(accentSurface), accentSurface)).toBeGreaterThanOrEqual(4.5);
    },
  );
});
