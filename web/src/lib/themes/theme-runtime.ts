import { applyPremiumTheme, type PremiumThemeColors } from "@/lib/themes/apply-premium-theme";
import { getThemeById, type ThemeDefinition } from "@/lib/themes/theme-catalog";

let brandTheme: PremiumThemeColors | null = null;
let personalTheme: PremiumThemeColors | null = null;

export function toPremiumColors(theme: ThemeDefinition): PremiumThemeColors {
  return {
    id: theme.id,
    primary_color: theme.primary_color,
    secondary_color: theme.secondary_color,
    accent_color: theme.accent_color,
    mode: theme.mode,
    background_style: theme.background_style,
    font_family: theme.font_family,
  };
}

function applyActive(): void {
  applyPremiumTheme(personalTheme ?? brandTheme);
}

/** Company branding is the organisation default; a personal choice always wins. */
export function setBrandTheme(theme: PremiumThemeColors | null): void {
  brandTheme = theme;
  applyActive();
}

/** Persist-and-apply a personal catalog choice (or clear it with null). */
export function setPersonalTheme(theme: PremiumThemeColors | null): void {
  personalTheme = theme;
  applyActive();
}

/** Transient hover/focus preview: does not change what is saved or restored. */
export function previewPremiumTheme(theme: PremiumThemeColors): void {
  applyPremiumTheme(theme);
}

export function restoreActiveTheme(): void {
  applyActive();
}

export function hasPersonalTheme(): boolean {
  return personalTheme !== null;
}

type ThemePreferencePayload = { has_explicit_theme?: boolean; theme_id?: string };

export function applyThemePreferences(data: ThemePreferencePayload): void {
  setPersonalTheme(data.has_explicit_theme && data.theme_id ? toPremiumColors(getThemeById(data.theme_id)) : null);
}
