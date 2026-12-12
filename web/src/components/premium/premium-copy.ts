import { PREMIUM_LOCALES } from "@/lib/i18n/premium-workspace-locales";
import { PREMIUM_SOURCE, type PremiumKey } from "@/lib/i18n/premium-workspace-source";

type Params = Record<string, string | number>;
type TemplateKey =
  | "planLabel" | "notificationSync" | "datasetCoverage" | "regionUnplaced"
  | "assistantGreeting" | "periodDataset30dTitle" | "kpiFormulaAria";

const QUICK_ACTIONS = [
  { id: "sales", label: "quickSalesLabel", prompt: "quickSalesPrompt" },
  { id: "forecast", label: "quickForecastLabel", prompt: "quickForecastPrompt" },
  { id: "anomalies", label: "quickAnomaliesLabel", prompt: "quickAnomaliesPrompt" },
  { id: "quality", label: "quickQualityLabel", prompt: "quickQualityPrompt" },
  { id: "actions", label: "quickActionsLabel", prompt: "quickActionsPrompt" },
  { id: "report", label: "quickReportLabel", prompt: "quickReportPrompt" },
] as const satisfies ReadonlyArray<{ id: string; label: PremiumKey; prompt: PremiumKey }>;

const STATUS_ROWS = {
  api: "statusRowApi",
  database: "statusRowDatabase",
  storage: "statusRowStorage",
  migrations: "statusRowMigrations",
  ai: "statusRowAi",
  sync: "statusRowSync",
} as const satisfies Record<string, PremiumKey>;

function catalogFor(locale: string): Record<PremiumKey, string> {
  const exact = PREMIUM_LOCALES[locale];
  if (exact) return exact;
  const base = locale.split("-")[0];
  return PREMIUM_LOCALES[base] ?? PREMIUM_LOCALES.en;
}

/**
 * Copy for the premium company workspace. Strings come from the 44-locale catalog
 * (src/lib/i18n/premium-workspace-locales); French and English are authored in premium-workspace-source.ts.
 */
export function premiumCopy(locale: string) {
  const catalog = catalogFor(locale);
  const text = (key: PremiumKey) => catalog[key] ?? PREMIUM_SOURCE[key].en;
  const fill = (key: PremiumKey, params: Params) =>
    text(key).replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? String(params[name]) : match));

  const flat = Object.fromEntries((Object.keys(PREMIUM_SOURCE) as PremiumKey[]).map((key) => [key, text(key)])) as Record<PremiumKey, string>;

  return {
    ...(flat as Omit<Record<PremiumKey, string>, TemplateKey>),
    planLabel: (plan: string) => fill("planLabel", { plan }),
    creditsOf: (remaining: string, limit: string) => `${remaining} / ${limit}`,
    notificationSync: (provider: string) => fill("notificationSync", { provider }),
    greeting: (name: string, base: string) => (name ? `${base}, ${name}` : base),
    datasetCoverage: (from: string, to: string) => fill("datasetCoverage", { from, to }),
    regionUnplaced: (count: number) => fill("regionUnplaced", { count }),
    assistantGreeting: (name: string) => (name ? fill("assistantGreeting", { name }) : text("assistantGreetingAnon")),
    periodDataset30dTitle: (date: string) => fill("periodDataset30dTitle", { date }),
    kpiFormulaAria: (label: string) => fill("kpiFormulaAria", { label }),
    statusRows: Object.fromEntries(Object.entries(STATUS_ROWS).map(([id, key]) => [id, text(key)])) as Record<keyof typeof STATUS_ROWS, string>,
    quickActions: QUICK_ACTIONS.map((action) => ({ id: action.id, label: text(action.label), prompt: text(action.prompt) })),
    kpiLabels: {
      revenue: text("kpiRevenue"),
      orders: text("kpiOrders"),
      active_customers: text("kpiCustomers"),
      average_order_value: text("kpiAov"),
      ecommerce_conversion_rate: text("kpiConversion"),
    } as Record<string, string>,
  };
}

export type PremiumCopy = ReturnType<typeof premiumCopy>;
