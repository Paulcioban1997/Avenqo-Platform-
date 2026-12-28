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
  const { base, professional } = COMMERCIAL_PREVIEW;
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  const items = (seats: number | null, credits: number, storage: number, index: number) => [
    seats === null ? copy.unlimitedUsers : copy.seats.replace("{n}", num(seats)), copy.credits.replace("{n}", num(credits)),
    `${copy.comparison.totalStorage}: ${formatCommercialCapacity(storage, locale)}`, ...copy.benefits[index],
  ];
  return [
    { title: copy.baseTitle, moduleCount: commercialModuleCount(locale, base.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(base.maxUsers, base.monthlyCredits, base.storageQuotaBytes, 0) },
    { title: copy.proTitle, moduleCount: commercialModuleCount(locale, professional.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(professional.maxUsers, professional.monthlyCredits, professional.storageQuotaBytes, 1) },
    { title: copy.enterpriseTitle, moduleCount: commercialModuleCount(locale, null), moduleSubtitle: copy.allSubtitle,
      items: copy.benefits[2] },
  ];
}
