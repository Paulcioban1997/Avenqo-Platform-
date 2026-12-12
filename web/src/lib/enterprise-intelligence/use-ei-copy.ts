"use client";

import { useMemo } from "react";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";
import { dataModeLabel, globalV3Text } from "@/lib/i18n/global-v3-copy";
import { RETAIL_ANOMALY_COPY } from "@/lib/i18n/retail-anomaly-copy";
import { useLocale } from "@/lib/i18n/locale-context";
import { SOURCE_SELECTOR_COPY } from "@/lib/i18n/source-selector-copy";
import type { LocaleCode } from "@/lib/i18n/types";
import type { AnomalySource, InventoryAnomaly, RecommendationItem } from "./types";
import { EI_COPY_EN, EI_COPY_FR, resolveEiLocale, toEiCopy, type EiCopy } from "./copy";
import { EI_COPY_ASIA } from "./copy-asia";
import { EI_COPY_EUROPE } from "./copy-europe";
import { EI_COPY_MEA } from "./copy-mea";
import { eiCreditsExhausted, eiFinishCopy, eiKpiLabel, eiRepairShared } from "./finish-copy";
import { applySharedFallback } from "./shared-fallback";

const TUPLES: Partial<Record<LocaleCode, readonly string[]>> = {
  en: EI_COPY_EN,
  fr: EI_COPY_FR,
  ...EI_COPY_EUROPE,
  ...EI_COPY_MEA,
  ...EI_COPY_ASIA,
};

export function eiOwnCopy(locale: LocaleCode): EiCopy {
  return toEiCopy(TUPLES[resolveEiLocale(locale)] ?? EI_COPY_EN);
}

export function eiLocalesCovered(): LocaleCode[] {
  return Object.keys(TUPLES) as LocaleCode[];
}

export function fillCount(template: string, count: number | string): string {
  return template.replace("{n}", String(count));
}

function buildShared(locale: LocaleCode) {
  const t = getAppTranslations(locale);
  const catalog = getApplicationCatalog(locale);
  const anomaly = RETAIL_ANOMALY_COPY[locale] ?? RETAIL_ANOMALY_COPY.en;
  const g = (french: string, english: string) => globalV3Text(locale, french, english);
  return {
    overview: t.retail.overview,
    customers: t.retail.customers,
    sales: t.retail.sales,
    stock: t.retail.stock,
    unit: t.retail.unit,
    forecasts: t.retail.forecasts,
    anomalies: t.retail.anomalies,
    recommendations: t.retail.recommendations,
    products: t.retail.products,
    forecastUnavailable: t.retail.forecastUnavailable,
    forecastNeedHistory: t.retail.forecastNeedHistory,
    forecastMethodModel: t.retail.forecastMethodModel,
    forecastMethodHistorical: t.retail.forecastMethodHistorical,
    recommendationsUnavailable: t.retail.recommendationsUnavailable,
    recommendationsNeedOrders: t.retail.recommendationsNeedOrders,
    recommendationsEmpty: catalog.phase4d.recommendationsEmpty,
    evidence: catalog.phase4d.evidenceLabel,
    businessImpact: catalog.phase4d.businessImpactLabel,
    priority: catalog.phase4d.priorityLabel,
    severityCritical: catalog.phase4d.severityCritical,
    severityHigh: catalog.phase4d.severityHigh,
    severityMedium: catalog.phase4d.severityMedium,
    severityLow: catalog.phase4d.severityLow,
    noAnomalies: anomaly.none,
    observed: anomaly.observed,
    expectedRange: anomaly.expectedRange,
    difference: anomaly.difference,
    retry: catalog.assistant.retry,
    creditsExhausted: eiCreditsExhausted(locale),
    you: catalog.assistant.you,
    thinking: catalog.assistant.thinking,
    assistantTitle: catalog.assistant.avenqoAi,
    refresh: g("Actualiser", "Refresh"),
    sector: g("Secteur", "Sector"),
    dataModes: g("Modes de données", "Data modes"),
    insufficient: g(
      "Données insuffisantes. Activez un jeu de données ou une source connectée pour continuer.",
      "Insufficient data. Enable a dataset or connected source to continue.",
    ),
    modeGlobal: dataModeLabel(locale, "global"),
    modeLive: dataModeLabel(locale, "live"),
    modeHistory: dataModeLabel(locale, "history"),
  };
}

/** Every string the module borrows from the shared application catalogues, with the module's own fallback tables applied. */
export function eiSharedCopy(locale: LocaleCode) {
  return eiRepairShared(locale, applySharedFallback(locale, buildShared(locale), buildShared("en")));
}

export function useEiCopy() {
  const { locale } = useLocale();
  return useMemo(() => {
    const t = getAppTranslations(locale);
    const catalog = getApplicationCatalog(locale);
    const anomaly = RETAIL_ANOMALY_COPY[locale] ?? RETAIL_ANOMALY_COPY.en;
    const open = eiOwnCopy(locale).openAction;

    const sourceLabel = (source: AnomalySource | undefined) => {
      if (source?.selection === "all") return SOURCE_SELECTOR_COPY[locale]?.[1] ?? "";
      const provider = source?.provider === "shopify" ? "Shopify" : source?.provider === "woocommerce" ? "WooCommerce" : null;
      return [provider, source?.name].filter(Boolean).join(" · ");
    };
    const recommendationTitle = (item: RecommendationItem) => {
      const { phase4d, dashboardHome } = catalog;
      const product = item.affected_product?.name;
      const withProduct = (title: string) => (product ? `${title} — ${product}` : title);
      if (item.type === "revenue_decline") return dashboardHome.revenueDeclineTitle;
      if (item.type === "revenue_growth") return dashboardHome.revenueGrowthTitle;
      if (item.type === "product_decline") return withProduct(phase4d.productDeclineTitle);
      if (item.type === "product_growth") return withProduct(phase4d.productGrowthTitle);
      if (item.type === "product_concentration") return withProduct(phase4d.productConcentrationTitle);
      return product ? `${t.retail.products}: ${product}` : t.retail.recommendations;
    };
    const recommendationDescription = (item: RecommendationItem) => {
      const { phase4d, dashboardHome } = catalog;
      if (item.type === "revenue_decline" || item.type === "revenue_growth") return dashboardHome.revenueChangedExplanation;
      if (item.type === "product_decline" || item.type === "product_growth") return phase4d.productRevenueChangedExplanation;
      if (item.type === "product_concentration") return phase4d.productConcentrationExplanation;
      return t.retail.recommendationsDescription;
    };
    const anomalyExplanation = (item: InventoryAnomaly) => {
      if (item.type === "stockout" || item.explanation === "inventory_stockout") return t.retail.stockoutRiskAlert;
      if (
        item.type === "sales_drop" ||
        item.type === "sales_decline" ||
        item.explanation === "product_sales_dropped_to_zero" ||
        item.explanation === "product_revenue_declined"
      ) {
        return catalog.phase4d.productDeclineTitle;
      }
      return anomaly.explanation;
    };
    const routeLabel = (route: string) =>
      route.includes("products") ? t.retail.products : route.includes("customers") ? t.retail.customers : route.includes("sales") ? t.retail.sales : open;

    return {
      text: { sourceLabel, recommendationTitle, recommendationDescription, anomalyExplanation, routeLabel },
      locale,
      c: { ...eiOwnCopy(locale), ...eiFinishCopy(locale) },
      kpiLabel: (kpi: { label_fr: string; label_en: string }) => eiKpiLabel(kpi, locale),
      shared: eiSharedCopy(locale),
    };
  }, [locale]);
}
