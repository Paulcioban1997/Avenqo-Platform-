import type { ThemeDefinition } from "@/lib/themes/theme-catalog";
import { accessibleSurface, ensureContrast, readableText } from "@/lib/themes/theme-contrast";

export type PremiumThemeColors = Pick<
  ThemeDefinition,
  "id" | "primary_color" | "secondary_color" | "accent_color" | "mode" | "background_style"
> & { font_family?: string };

const STYLE_ID = "avenqo-premium-theme-style";
const OPACITIES = [30, 40, 50, 60, 70, 80, 90, 95];
const HOVER_FADE_STEP = 0.14;

function hex(value: string | undefined, fallback: string): string {
  return value && /^#[0-9a-fA-F]{3,8}$/.test(value) ? value : fallback;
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

export type PremiumThemeTokens = {
  mode: "dark" | "light";
  canvas: string;
  deep: string;
  card: string;
  raised: string;
  strong: string;
  subtle: string;
  inset: string;
  text: string;
  muted: string;
  border: string;
  primary: string;
  primaryText: string;
  accent: string;
  accentText: string;
  buttonSurface: string;
  onButton: string;
  buttonHover: string;
  charts: [string, string, string, string, string];
};

/** Pure token derivation so every theme can be contrast-audited without a DOM. */
export function derivePremiumThemeTokens(theme: PremiumThemeColors): PremiumThemeTokens {
  const primary = hex(theme.primary_color, "#0076FF");
  const canvas = hex(theme.secondary_color, "#0B132B");
  const accent = hex(theme.accent_color, "#00D4FF");
  const text = readableText(canvas);
  const mode: "dark" | "light" =
    theme.mode === "light" || theme.mode === "dark" ? theme.mode : text === "#F8FAFC" ? "dark" : "light";

  const surfaces =
    mode === "dark"
      ? {
          deep: mixToward(canvas, "#000000", 0.22),
          card: mixToward(canvas, "#FFFFFF", 0.05),
          raised: mixToward(canvas, "#FFFFFF", 0.09),
          strong: mixToward(canvas, "#FFFFFF", 0.14),
          subtle: mixToward(canvas, "#FFFFFF", 0.03),
          inset: mixToward(canvas, "#000000", 0.12),
        }
      : {
          deep: mixToward(canvas, "#000000", 0.06),
          card: mixToward(canvas, "#FFFFFF", 0.65),
          raised: mixToward(canvas, "#000000", 0.035),
          strong: mixToward(canvas, "#000000", 0.08),
          subtle: mixToward(canvas, "#000000", 0.02),
          inset: mixToward(canvas, "#000000", 0.05),
        };
  const readableOn = [canvas, surfaces.card, surfaces.raised, surfaces.strong, surfaces.subtle, surfaces.inset];
  const direction = mode === "dark" ? "lighten" : "darken";
  const muted = ensureContrast(mode === "dark" ? "#94A3B8" : "#64748B", readableOn, 4.5, direction);
  const buttonSurface = accessibleSurface(primary);
  const onButton = readableText(buttonSurface);
  const graphicSurfaces = [canvas, surfaces.card, surfaces.raised];
  const chartSeeds = [
    primary,
    accent,
    mixToward(primary, accent, 0.45),
    mixToward(accent, mode === "dark" ? "#FFFFFF" : "#000000", 0.3),
    mixToward(primary, mode === "dark" ? "#FFFFFF" : "#000000", 0.4),
  ];
  const charts = chartSeeds.map((seed) => ensureContrast(seed, graphicSurfaces, 3, direction)) as PremiumThemeTokens["charts"];

  return {
    mode,
    canvas,
    ...surfaces,
    text,
    muted,
    border: mode === "dark" ? "rgba(255,255,255,0.14)" : "rgba(15,23,42,0.14)",
    primary,
    primaryText: ensureContrast(primary, readableOn, 4.5, direction),
    accent,
    accentText: ensureContrast(accent, readableOn, 4.5, direction),
    buttonSurface,
    onButton,
    buttonHover: mixToward(buttonSurface, onButton === "#F8FAFC" ? "#000000" : "#FFFFFF", HOVER_FADE_STEP),
    charts,
  };
}

function token(className: string): string {
  return `[class~="${className}"]`;
}

function fadedRule(className: string, color: string): string[] {
  return OPACITIES.map(
    (value) => `${token(`${className}/${value}`)} { background-color: color-mix(in srgb, ${color} ${value}%, transparent); }`,
  );
}

function solid(classNames: string[], property: string, value: string, extra = ""): string {
  return `${classNames.map(token).join(",\n")} { ${property}: ${value}${extra}; }`;
}

const SEMANTIC_TEXT: Record<string, { light: string; dark: string }> = {
  amber: { light: "#B45309", dark: "#FBBF24" },
  emerald: { light: "#047857", dark: "#34D399" },
  green: { light: "#15803D", dark: "#4ADE80" },
  red: { light: "#B91C1C", dark: "#F87171" },
  rose: { light: "#BE123C", dark: "#FB7185" },
  orange: { light: "#C2410C", dark: "#FB923C" },
  yellow: { light: "#A16207", dark: "#FACC15" },
  violet: { light: "#6D28D9", dark: "#A78BFA" },
  purple: { light: "#7E22CE", dark: "#C084FC" },
  sky: { light: "#0369A1", dark: "#38BDF8" },
  cyan: { light: "#0E7490", dark: "#22D3EE" },
  teal: { light: "#0F766E", dark: "#2DD4BF" },
  indigo: { light: "#4338CA", dark: "#818CF8" },
  pink: { light: "#BE185D", dark: "#F472B6" },
};

const DARK_DEEP = ["#060B13", "#0B0F19", "#070B16", "#07111f", "#080E1E", "#070E1E"];
const DARK_CARD = ["#0B132B", "#0b192a", "#08172c", "#091525", "#0F172A", "#0b1c34", "#0B1536"];
const DARK_RAISED = ["#111D3D", "#152347"];
const DARK_STRONG = ["#172652"];

export function buildPremiumThemeCss(theme: PremiumThemeColors): string {
  const t = derivePremiumThemeTokens(theme);
  const fontFamily = theme.font_family || "Inter, sans-serif";
  const isDark = t.mode === "dark";
  const scope = `:where(html[data-premium-theme])`;
  const modeScope = isDark
    ? `:where(html.dark[data-premium-theme][data-tenant-theme="dark"])`
    : `:where(html:not(.dark)[data-premium-theme][data-tenant-theme="light"])`;
  const sc = (selector: string) =>
    selector
      .split(",\n")
      .map((part) => `${modeScope} ${part}`)
      .join(",\n");

  const surfaceRules = isDark
    ? [
        ...DARK_DEEP.flatMap((color) => [`dark:bg-[${color}]`, `bg-[${color}]`]).map((name) => solid([name], "background-color", t.deep)),
        ...DARK_CARD.flatMap((color) => [`dark:bg-[${color}]`, `bg-[${color}]`]).map((name) => solid([name], "background-color", t.card)),
        ...DARK_RAISED.flatMap((color) => [`dark:bg-[${color}]`, `bg-[${color}]`]).map((name) => solid([name], "background-color", t.raised)),
        ...DARK_STRONG.flatMap((color) => [`dark:bg-[${color}]`, `bg-[${color}]`]).map((name) => solid([name], "background-color", t.strong)),
        solid(["dark:bg-slate-950", "dark:bg-neutral-950", "dark:bg-black"], "background-color", t.deep),
        solid(["dark:bg-slate-900", "dark:bg-neutral-900"], "background-color", t.card),
        solid(["dark:bg-slate-800", "dark:bg-neutral-800"], "background-color", t.raised),
        solid(["dark:bg-slate-700"], "background-color", t.strong),
        ...DARK_DEEP.flatMap((color) => fadedRule(`dark:bg-[${color}]`, t.deep)),
        ...DARK_CARD.flatMap((color) => fadedRule(`dark:bg-[${color}]`, t.card)),
        ...DARK_RAISED.flatMap((color) => fadedRule(`dark:bg-[${color}]`, t.raised)),
        ...DARK_STRONG.flatMap((color) => fadedRule(`dark:bg-[${color}]`, t.strong)),
        solid(["text-slate-400", "text-slate-500", "text-slate-600", "dark:text-slate-400", "dark:text-slate-500", "dark:text-slate-600", "text-[#94A3B8]", "dark:text-[#94A3B8]", "dark:text-[#9AA7B8]"], "color", t.muted),
      ]
    : [
        solid(["bg-white"], "background-color", t.card),
        solid(["bg-slate-50"], "background-color", t.subtle),
        solid(["bg-slate-100"], "background-color", t.raised),
        solid(["bg-slate-200"], "background-color", t.strong),
        ...fadedRule("bg-white", t.card),
        ...fadedRule("bg-slate-50", t.subtle),
        ...fadedRule("bg-slate-100", t.raised),
        solid(["text-slate-400", "text-slate-500"], "color", t.muted),
      ];

  const readableOn = [t.canvas, t.card, t.raised, t.strong, t.subtle, t.inset];
  const semanticRules = Object.entries(SEMANTIC_TEXT).map(([name, shades]) => {
    const color = ensureContrast(isDark ? shades.dark : shades.light, readableOn, 4.5, isDark ? "lighten" : "darken");
    const classes = isDark
      ? [`text-${name}-300`, `text-${name}-400`, `text-${name}-500`, `text-${name}-600`, `text-${name}-700`, `dark:text-${name}-300`, `dark:text-${name}-400`]
      : [`text-${name}-500`, `text-${name}-600`, `text-${name}-700`, `dark:text-${name}-400`];
    const faded = [60, 70, 80].flatMap((value) => [`text-${name}-800/${value}`, `text-${name}-900/${value}`, `text-${name}-100/${value}`, `text-${name}-200/${value}`, `dark:text-${name}-100/${value}`, `dark:text-${name}-200/${value}`]);
    return solid(isDark ? [...classes, ...faded.filter((item) => /-(100|200)\//.test(item))] : [...classes, ...faded.filter((item) => /-(800|900)\//.test(item))], "color", color);
  });
  const softText = ensureContrast("#CBD5E1", [...readableOn, mixToward(t.strong, "#FFFFFF", 0.12)], 4.5, "lighten");
  const strongTextRules = isDark
    ? [
        solid(["text-slate-100", "text-slate-200", "dark:text-slate-100", "dark:text-slate-200", "text-white", "dark:text-white"], "color", t.text),
        solid(["text-slate-300", "dark:text-slate-300"], "color", softText),
        solid([60, 70, 80].flatMap((value) => [`text-white/${value}`, `text-slate-100/${value}`, `text-slate-200/${value}`, `text-slate-300/${value}`, `text-blue-100/${value}`, `text-blue-200/${value}`, `text-sky-100/${value}`, `text-sky-200/${value}`]), "color", softText),
      ]
    : [];

  const primaryText = (isDark ? ["text-[#0076FF]", "text-blue-400", "text-blue-500", "dark:text-blue-400", "dark:text-blue-300"] : ["text-[#0076FF]", "text-blue-600", "text-blue-700", "text-blue-500"]);
  const accentText = ["text-[#00D4FF]", "dark:text-[#00D4FF]", ...(isDark ? ["text-cyan-300", "text-cyan-400", "dark:text-cyan-300"] : [])];
  const brandFill = ["bg-[#0076FF]", "dark:bg-[#0076FF]", "bg-blue-600", "bg-blue-500", "dark:bg-blue-600"];
  const brandHover = ["hover:bg-[#005bd3]", "hover:bg-[#158bff]", "hover:bg-blue-600", "hover:bg-blue-500"];

  const rules = [
    ...surfaceRules.map((rule) => sc(rule)),
    ...semanticRules.map((rule) => sc(rule)),
    ...strongTextRules.map((rule) => sc(rule)),
    `${scope} ${brandFill.map(token).join(`,\n${scope} `)} { background-color: ${t.buttonSurface}; color: ${t.onButton}; }`,
    `${scope} ${brandHover.map((name) => `${token(name)}:hover`).join(`,\n${scope} `)} { background-color: ${t.buttonHover}; color: ${t.onButton}; }`,
    `${scope} ${primaryText.map(token).join(`,\n${scope} `)} { color: ${t.primaryText}; }`,
    `${scope} ${accentText.map(token).join(`,\n${scope} `)} { color: ${t.accentText}; }`,
    `${scope} ${[token("border-[#0076FF]"), token("dark:border-[#0076FF]")].join(`,\n${scope} `)} { border-color: ${t.primary}; }`,
    `${scope} ${[token("ring-[#0076FF]")].join(", ")} { --tw-ring-color: ${t.primary}; }`,
    `${scope} ${[token("bg-[#00D4FF]")].join(", ")} { background-color: ${t.accent}; color: ${readableText(t.accent)}; }`,
  ];

  return `
@layer theme, base, components, utilities;
html[data-premium-theme] {
  --tenant-primary: ${t.primary};
  --tenant-secondary: ${t.canvas};
  --tenant-accent: ${t.accent};
  --tenant-on-secondary: ${t.text};
  --tenant-on-primary: ${t.onButton};
  --avenqo-blue: ${t.primary};
  --ai-cyan: ${t.accent};
  --blue: ${t.primary};
  --canvas: ${t.canvas};
  --surface: ${t.card};
  --surface-raised: ${t.raised};
  --surface-hover: ${t.strong};
  --border-subtle: ${t.border};
  --border-strong: ${t.border};
  --text-primary: ${t.text};
  --text-secondary: ${t.muted};
  --text-muted: ${t.muted};
  --ink: ${t.text};
  --muted: ${t.muted};
  --line: ${t.border};
  --soft: ${t.card};
  --chart-1: ${t.charts[0]};
  --chart-2: ${t.charts[1]};
  --chart-3: ${t.charts[2]};
  --chart-4: ${t.charts[3]};
  --chart-5: ${t.charts[4]};
  --glow-primary: 0 0 24px color-mix(in srgb, ${t.primary} 38%, transparent);
  --glow-accent: 0 0 24px color-mix(in srgb, ${t.accent} 34%, transparent);
  --card-border-glow: color-mix(in srgb, ${t.accent} 30%, transparent);
  --cosmic-gradient: radial-gradient(120% 90% at 50% 0%, color-mix(in srgb, ${t.primary} 28%, ${t.canvas}) 0%, ${t.canvas} 62%, ${t.deep} 100%);
  --premium-font: ${fontFamily};
  --premium-bg-style: ${theme.background_style || "mesh_dark"};
}
html[data-premium-theme] body {
  background: ${t.canvas};
  color: ${t.text};
  font-family: var(--premium-font), var(--font-geist-sans), sans-serif;
}
html[data-premium-theme] .min-h-screen,
html[data-premium-theme] header,
html[data-premium-theme] aside,
html[data-premium-theme] [data-avenqo-window],
html[data-premium-theme] [data-avenqo-menu] {
  background-color: ${t.canvas} !important;
  color: ${t.text};
}
html[data-premium-theme] [data-avenqo-card],
html[data-premium-theme] [data-avenqo-table],
html[data-premium-theme] [data-avenqo-form],
html[data-premium-theme] [data-avenqo-viewer],
html[data-premium-theme] .avenqo-card,
html[data-premium-theme] table,
html[data-premium-theme] dialog {
  background-color: ${t.card};
  border-color: ${t.border};
  color: ${t.text};
}
@layer utilities {
${rules.join("\n")}
}
html[data-premium-theme] [data-avenqo-chart] {
  --chart-1: ${t.charts[0]};
  --chart-2: ${t.charts[1]};
  --chart-3: ${t.charts[2]};
  --chart-4: ${t.charts[3]};
  --chart-5: ${t.charts[4]};
}
html[data-premium-theme] [data-avenqo-chart] [stroke="#0076FF"],
html[data-premium-theme] [data-avenqo-chart] [stroke="#3b82f6"] { stroke: var(--chart-1); }
html[data-premium-theme] [data-avenqo-chart] [stroke="#F59E0B"],
html[data-premium-theme] [data-avenqo-chart] [stroke="#f59e0b"] { stroke: var(--chart-2); }
html[data-premium-theme] [data-avenqo-chart] [stroke="#10B981"],
html[data-premium-theme] [data-avenqo-chart] [stroke="#10b981"] { stroke: var(--chart-3); }
html[data-premium-theme] [data-avenqo-chart] [stroke="#8b5cf6"] { stroke: var(--chart-4); }
html[data-premium-theme] [data-avenqo-chart] [stroke="#f43f5e"] { stroke: var(--chart-5); }
html[data-premium-theme] [data-avenqo-chart] stop[stop-color="#3b82f6"] { stop-color: var(--chart-1); }
html[data-premium-theme] [data-avenqo-chart] stop[stop-color="#f59e0b"] { stop-color: var(--chart-2); }
html[data-premium-theme] [data-avenqo-chart] stop[stop-color="#10b981"] { stop-color: var(--chart-3); }
html[data-premium-theme] [data-avenqo-chart] stop[stop-color="#8b5cf6"] { stop-color: var(--chart-4); }
html[data-premium-theme] [data-avenqo-chart] stop[stop-color="#f43f5e"] { stop-color: var(--chart-5); }
html[data-premium-theme] [data-avenqo-chart] .fill-\\[\\#0076FF\\] { fill: var(--chart-1); }
html[data-premium-theme] [data-avenqo-chart] .fill-\\[\\#F59E0B\\] { fill: var(--chart-2); }
html[data-premium-theme] [data-avenqo-chart] .bg-\\[\\#0076FF\\] { background-color: var(--chart-1) !important; }
html[data-premium-theme] [data-avenqo-chart] .bg-emerald-500,
html[data-premium-theme] [data-avenqo-chart] .bg-emerald-600 { background-color: var(--chart-3); }
html[data-premium-theme] [data-avenqo-chart] .bg-amber-500 { background-color: var(--chart-2); }
html[data-premium-theme] [data-avenqo-chart] .bg-violet-600 { background-color: var(--chart-4); }
html[data-premium-theme] [data-avenqo-chart] .bg-blue-600 { background-color: var(--chart-1); }
`;
}

function restoreStoredColorMode(): void {
  let stored: string | null = null;
  try {
    stored = window.localStorage.getItem("avenqo_theme_mode");
  } catch {
    stored = null;
  }
  const dark = stored === "dark" || (!stored && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", Boolean(dark));
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
}

/** Apply premium catalog tokens across shell, cards, tables, menus, forms, charts, viewers. */
export function applyPremiumTheme(theme: PremiumThemeColors | null | undefined): void {
  if (typeof document === "undefined") return;
  if (!theme) {
    document.getElementById(STYLE_ID)?.remove();
    delete document.documentElement.dataset.premiumTheme;
    delete document.documentElement.dataset.tenantTheme;
    restoreStoredColorMode();
    return;
  }

  const tokens = derivePremiumThemeTokens(theme);
  document.documentElement.dataset.premiumTheme = theme.id;
  document.documentElement.dataset.tenantTheme = tokens.mode;
  document.documentElement.classList.toggle("dark", tokens.mode === "dark");
  document.documentElement.style.colorScheme = tokens.mode;

  let style = document.getElementById(STYLE_ID) as HTMLStyleElement | null;
  if (!style) {
    style = document.createElement("style");
    style.id = STYLE_ID;
    document.head.appendChild(style);
  }
  style.textContent = buildPremiumThemeCss(theme);
}
