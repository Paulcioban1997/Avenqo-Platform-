"use client";

import { useEffect } from "react";
import { apiFetch } from "@/lib/api-request";
import type { PremiumThemeColors } from "@/lib/themes/apply-premium-theme";
import { applyThemePreferences, setBrandTheme } from "@/lib/themes/theme-runtime";

type BrandPayload = {
  primary_color?: string | null;
  secondary_color?: string | null;
  accent_color?: string | null;
  mode?: string | null;
};

type Options = {
  /** Tenant branding is only meaningful inside a company workspace. */
  includeCompanyBranding?: boolean;
  onBrand?: (brand: BrandPayload) => void;
};

function brandToTheme(data: BrandPayload): PremiumThemeColors {
  return {
    id: "tenant-brand",
    primary_color: data.primary_color || "#0076FF",
    secondary_color: data.secondary_color || "#0B132B",
    accent_color: data.accent_color || "#00D4FF",
    mode: data.mode === "light" || data.mode === "dark" ? data.mode : "dark",
    background_style: "mesh_dark",
  };
}

/**
 * Loads the personal premium theme (`GET /api/v1/theme-preferences`) and, in a
 * company workspace, the organisation branding, then applies them in priority
 * order. Used by both the company shell and the Super Admin console so a saved
 * theme survives reloads on every surface.
 */
export function usePersistedPremiumTheme({ includeCompanyBranding = false, onBrand }: Options = {}): void {
  useEffect(() => {
    let cancelled = false;
    const handleBrand = (event: Event) => {
      const detail = (event as CustomEvent<BrandPayload>).detail;
      if (cancelled || !detail) return;
      onBrand?.(detail);
      setBrandTheme(brandToTheme(detail));
    };
    if (includeCompanyBranding) window.addEventListener("avenqo-branding", handleBrand);
    void (async () => {
      try {
        const [prefsRes, brandRes] = await Promise.all([
          apiFetch("/api/v1/theme-preferences"),
          includeCompanyBranding ? apiFetch("/api/v1/onboarding/branding") : Promise.resolve(null),
        ]);
        if (cancelled) return;
        if (brandRes?.ok) {
          const brand = (await brandRes.json()) as BrandPayload;
          if (cancelled) return;
          onBrand?.(brand);
          setBrandTheme(brandToTheme(brand));
        }
        if (prefsRes.ok) {
          const data = await prefsRes.json();
          if (cancelled) return;
          applyThemePreferences(data);
        }
      } catch {
        /* Branding/theme are best-effort chrome. */
      }
    })();
    return () => {
      cancelled = true;
      if (includeCompanyBranding) window.removeEventListener("avenqo-branding", handleBrand);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [includeCompanyBranding]);
}
