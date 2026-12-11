import type { ThemeDefinition } from "@/lib/themes/theme-catalog";
import { accessibleSurface, readableText } from "@/lib/themes/theme-contrast";

export type PremiumThemeColors = Pick<
  ThemeDefinition,
  "id" | "primary_color" | "secondary_color" | "accent_color" | "mode" | "background_style"
> & { font_family?: string };

const STYLE_ID = "avenqo-premium-theme-style";

function hex(value: string | undefined, fallback: string): string {
  return value && /^#[0-9a-fA-F]{3,8}$/.test(value) ? value : fallback;
}

/** Apply premium catalog tokens across shell, cards, tables, menus, forms, charts, viewers. */
export function applyPremiumTheme(theme: PremiumThemeColors | null | undefined): void {
  if (typeof document === "undefined") return;
  if (!theme) {
    document.getElementById(STYLE_ID)?.remove();
    delete document.documentElement.dataset.premiumTheme;
    delete document.documentElement.dataset.tenantTheme;
    return;
  }

  const primary = hex(theme.primary_color, "#0076FF");
  const secondary = hex(theme.secondary_color, "#0B132B");
  const accent = hex(theme.accent_color, "#00D4FF");
  const onSecondary = readableText(secondary);
  const buttonSurface = accessibleSurface(primary);
  const onButton = readableText(buttonSurface);
  const mode = theme.mode === "light" || theme.mode === "dark"
    ? theme.mode
    : onSecondary === "#F8FAFC"
      ? "dark"
      : "light";
  const raised = mode === "dark" ? mixToward(secondary, "#FFFFFF", 0.08) : mixToward(secondary, "#000000", 0.04);
  const hover = mode === "dark" ? mixToward(secondary, "#FFFFFF", 0.12) : mixToward(secondary, "#000000", 0.08);
  const border = mode === "dark" ? "rgba(255,255,255,0.12)" : "rgba(15,23,42,0.12)";
  const muted = mode === "dark" ? "#94A3B8" : "#64748B";
  const chart2 = accent;
  const chart3 = mixToward(primary, accent, 0.45);
  const chart4 = mixToward(accent, "#FFFFFF", mode === "dark" ? 0.25 : 0.15);
  const chart5 = mixToward(primary, secondary, 0.35);
  const fontFamily = theme.font_family || "Inter, sans-serif";

  document.documentElement.dataset.premiumTheme = theme.id;
  document.documentElement.dataset.tenantTheme = mode;
  document.documentElement.classList.toggle("dark", mode === "dark");
  document.documentElement.style.colorScheme = mode;

  let style = document.getElementById(STYLE_ID) as HTMLStyleElement | null;
  if (!style) {
    style = document.createElement("style");
    style.id = STYLE_ID;
    document.head.appendChild(style);
  }

  style.textContent = `
    html[data-premium-theme] {
      --tenant-primary: ${primary};
      --tenant-secondary: ${secondary};
      --tenant-accent: ${accent};
      --tenant-on-secondary: ${onSecondary};
      --tenant-on-primary: ${onButton};
      --avenqo-blue: ${primary};
      --ai-cyan: ${accent};
      --blue: ${primary};
      --canvas: ${secondary};
      --surface: ${raised};
      --surface-raised: ${hover};
      --surface-hover: ${hover};
      --border-subtle: ${border};
      --border-strong: ${border};
      --text-primary: ${onSecondary};
      --text-secondary: ${muted};
      --text-muted: ${muted};
      --ink: ${onSecondary};
      --muted: ${muted};
      --line: ${border};
      --soft: ${raised};
      --chart-1: ${primary};
      --chart-2: ${chart2};
      --chart-3: ${chart3};
      --chart-4: ${chart4};
      --chart-5: ${chart5};
      --premium-font: ${fontFamily};
      --premium-bg-style: ${theme.background_style || "mesh_dark"};
    }
    html[data-premium-theme] body {
      background: ${secondary};
      color: ${onSecondary};
      font-family: var(--premium-font), var(--font-geist-sans), sans-serif;
    }
    html[data-premium-theme] .min-h-screen,
    html[data-premium-theme] header,
    html[data-premium-theme] aside,
    html[data-premium-theme] [data-avenqo-window],
    html[data-premium-theme] [data-avenqo-menu] {
      background-color: ${secondary} !important;
      color: ${onSecondary};
    }
    html[data-premium-theme] [data-avenqo-card],
    html[data-premium-theme] [data-avenqo-table],
    html[data-premium-theme] [data-avenqo-form],
    html[data-premium-theme] [data-avenqo-viewer],
    html[data-premium-theme] .avenqo-card,
    html[data-premium-theme] table,
    html[data-premium-theme] dialog {
      background-color: ${raised};
      border-color: ${border};
      color: ${onSecondary};
    }
    html[data-premium-theme] .bg-\\[\\#0076FF\\] { background-color: ${buttonSurface} !important; color: ${onButton} !important; }
    html[data-premium-theme] .text-\\[\\#0076FF\\] { color: ${primary} !important; }
    html[data-premium-theme] .border-\\[\\#0076FF\\] { border-color: ${primary} !important; }
    html[data-premium-theme] .ring-\\[\\#0076FF\\] { --tw-ring-color: ${primary} !important; }
    html[data-premium-theme] .text-\\[\\#00D4FF\\] { color: ${accent} !important; }
    html[data-premium-theme] [data-avenqo-chart] {
      --chart-1: ${primary};
      --chart-2: ${chart2};
      --chart-3: ${chart3};
      --chart-4: ${chart4};
      --chart-5: ${chart5};
    }
  `;
}

function mixToward(color: string, target: string, amount: number): string {
  const from = normalize(color);
  const to = normalize(target);
  const mixed = [0, 2, 4].map((index) => {
    const start = Number.parseInt(from.slice(index, index + 2), 16);
    const end = Number.parseInt(to.slice(index, index + 2), 16);
    return Math.round(start + (end - start) * amount)
      .toString(16)
      .padStart(2, "0");
  });
  return `#${mixed.join("")}`.toUpperCase();
}

function normalize(value: string): string {
  const hexValue = value.trim().replace("#", "");
  const full = hexValue.length === 3 ? hexValue.split("").map((item) => item + item).join("") : hexValue.slice(0, 6);
  return full.toUpperCase();
}

export function dispatchPremiumTheme(detail: PremiumThemeColors): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent("avenqo-premium-theme", { detail }));
  applyPremiumTheme(detail);
}
