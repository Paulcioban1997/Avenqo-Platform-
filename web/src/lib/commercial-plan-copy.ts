import { COMMERCIAL_PREVIEW, formatCommercialCapacity } from "./commercial-preview";
import { COMMERCIAL_MODULE_KEYS } from "./i18n/commercial-module-names";
import { commercialBillingCopy } from "./i18n/commercial-billing-copy.generated";

export function commercialModuleCount(locale: string, cap: number | null, total: number = COMMERCIAL_MODULE_KEYS.length) {
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  return commercialBillingCopy(locale).modules.replace("{n}", num(cap === null ? total : Math.min(cap, total))).replace("{total}", num(total));
}

/** Common platform capabilities are distinct from selected business modules. */
export function commercialPlanCopy(locale: string) {
  const copy = commercialBillingCopy(locale);
  const { base, professional, enterprise } = COMMERCIAL_PREVIEW;
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  const items = (credits: number, storage: number, index: number) => [
    copy.credits.replace("{n}", num(credits)),
    `${copy.comparison.totalStorage}: ${formatCommercialCapacity(storage, locale)}`, ...copy.benefits[index],
  ];
  return [
    { title: copy.baseTitle, moduleCount: commercialModuleCount(locale, base.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(base.monthlyCredits, base.storageQuotaBytes, 0) },
    { title: copy.proTitle, moduleCount: commercialModuleCount(locale, professional.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(professional.monthlyCredits, professional.storageQuotaBytes, 1) },
    { title: copy.enterpriseTitle, moduleCount: commercialModuleCount(locale, enterprise.modules), moduleSubtitle: copy.allSubtitle,
      items: items(enterprise.monthlyCredits, enterprise.storageQuotaBytes, 1) },
  ];
}
