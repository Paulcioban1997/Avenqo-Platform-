import { COMMERCIAL_PREVIEW } from "./commercial-preview";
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
  const fr = locale.startsWith("fr");
  const items = (seats: number, credits: number, storage: string, index: number) => [
    copy.seats.replace("{n}", num(seats)), copy.credits.replace("{n}", num(credits)),
    copy.storage.replace("{n}", storage), ...copy.benefits[index],
  ];
  return [
    { title: copy.baseTitle, moduleCount: commercialModuleCount(locale, base.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(base.maxUsers, base.monthlyCredits, fr ? "500 Go" : "500 GB", 0) },
    { title: copy.proTitle, moduleCount: commercialModuleCount(locale, professional.modules), moduleSubtitle: copy.chooseSubtitle,
      items: items(professional.maxUsers, professional.monthlyCredits, fr ? "2 To" : "2 TB", 1) },
    { title: copy.enterpriseTitle, moduleCount: commercialModuleCount(locale, null), moduleSubtitle: copy.allSubtitle,
      items: copy.benefits[2] },
  ];
}
