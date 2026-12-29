"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check } from "lucide-react";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { publicCommercialCopy } from "@/lib/i18n/public-commercial-copy";
import { useLocale } from "@/lib/i18n/locale-context";
import { COMMERCIAL_PREVIEW, formatBillingCad, type BillingInterval } from "@/lib/commercial-preview";
import { CommercialBillingPeriod } from "@/components/commercial-billing-period";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialPlanCopy } from "@/lib/commercial-plan-copy";
import { PlanComparison } from "@/components/plan-comparison";
import { writeSignupIntent } from "@/lib/signup-intent";
import { billingCountry, countryForLocale, formatLocalPrice, type MasterPlanCode } from "@/lib/master-local-prices";
import { useLocalPlanQuote } from "@/lib/use-local-plan-quote";
import { localPriceUnavailable } from "@/lib/i18n/local-price-status";

function signupHref(plan: string, interval: BillingInterval, locale: string, country: string, currency: string, pack?: string) {
  const params = new URLSearchParams({ plan, interval, lang: locale, country, currency });
  if (pack) params.set("pack", pack);
  return `/signup?${params.toString()}`;
}

export function PricingContent() {
  const { locale, billingCountryCode } = useLocale();
  const country = billingCountry(billingCountryCode || "") ?? countryForLocale(locale) ?? billingCountry("CA")!;
  const { quote, pending } = useLocalPlanQuote(country.code === "CA" ? null : country.code);
  const available = country.code === "CA" || Boolean(quote);
  const unavailable = localPriceUnavailable(locale);
  const isFr = locale.startsWith("fr");
  const publicCopy = publicCommercialCopy(locale);
  const isTr = locale.split("-")[0] === "tr";
  const isRo = locale.split("-")[0] === "ro";
  const [interval, setInterval] = useState<BillingInterval>("month");
  const annual = interval === "year";
  const billing = commercialBillingCopy(locale);

  const plans = useMemo(() => {
    const copy = commercialPlanCopy(locale);
    const base = COMMERCIAL_PREVIEW.base;
    const pro = COMMERCIAL_PREVIEW.professional;
    const ent = COMMERCIAL_PREVIEW.enterprise;
    function price(code: MasterPlanCode, cad: number): string {
      const value = quote?.plans[code]?.[annual ? "annual" : "monthly"];
      return country.code === "CA" ? formatBillingCad(cad, locale) : value != null ? formatLocalPrice(value, country.currency, locale) : pending ? "…" : unavailable;
    }
    return [
      {
        code: "base",
        tier: "Base",
        
        price: price("base", annual ? base.annual : base.monthly),
        period: `/ ${annual ? billing.year : billing.month}`,
        from: false,
        ...copy[0],
        href: signupHref("base", interval, locale, country.code, country.currency),
        action: billing.trial,
        featured: false,
      },
      {
        code: "professional",
        tier: "Professional",
        
        price: price("professional", annual ? pro.annual : pro.monthly),
        period: `/ ${annual ? billing.year : billing.month}`,
        from: false,
        ...copy[1],
        href: signupHref("professional", interval, locale, country.code, country.currency),
        action: billing.trial,
        featured: true,
      },
      {
        code: "enterprise",
        tier: "Enterprise",
        
        price: price("enterprise", annual ? ent.annual : ent.monthly),
        period: `/ ${annual ? billing.year : billing.month}`,
        from: false,
        ...copy[2],
        href: signupHref("enterprise", interval, locale, country.code, country.currency),
        action: billing.trial,
        featured: false,
      },
    ];
  }, [annual, interval, locale, billing, quote, pending, country.code, country.currency, unavailable]);

  const faqs = isFr
    ? [
        ["Que comprend l’essai de 7 jours ?", "Les trois forfaits démarrent par un essai de 7 jours. La carte est enregistrée par Stripe. Aucun prélèvement sans confirmation explicite de la poursuite payante. Le montant et la date sont affichés avant confirmation."],
        ["Le sélecteur change-t-il le prix facturé ?", "Oui. Le montant et la devise sélectionnés sont vérifiés avant paiement. Un tarif Stripe différent est refusé."],
        ...(country.code === "CA" ? [["Quelles sont les économies annuelles ?", "Base économise 89,89 $ par année. Professional économise 249,89 $. Enterprise économise 599,89 $."]] : []),
        ["Puis-je annuler avant le premier prélèvement ?", "Oui. L’annulation avant la fin de l’essai empêche le premier prélèvement de l’abonnement."],
        ["Comment fonctionnent les crédits IA ?", "Base inclut 6 500 crédits par mois. Professional inclut 25 000 et Enterprise 50 000. Les packs Starter, Growth et Scale s’ajoutent ensuite, sans remise annuelle. Le pack Growth de 25 000 crédits est un achat séparé et ne remplace pas l’inclusion mensuelle."],
        ["Tous mes employés peuvent-ils utiliser AVENQO ?", "Oui. Chaque forfait inclut des comptes utilisateurs sans plafond commercial. Les permissions par rôle restent applicables et les crédits IA et le stockage sont partagés au niveau de l’entreprise."],
        ["Enterprise est-il facturé tout de suite ?", "Non. Enterprise propose également un essai de 7 jours. Le tarif local et les conditions sont confirmés avant autorisation."],
        ["Les anciens abonnements changent-ils de prix ?", "Non. Les abonnements existants conservent leur tarif acquis."],
        ["Les minutes vocales et le stockage sont-ils inclus ?", "Les minutes vocales restent facturées séparément. Stockage documentaire privé S3 inclus : Base 100 Go, Professional 300 Go, Enterprise 1 To."],
        ["Mes données sont-elles isolées ?", "Oui. Chaque entreprise est isolée par le contexte serveur. Le Super Admin n’accède pas au contenu métier."],
      ]
    : isTr ? [
        ["7 günlük deneme neleri içerir?", "Üç plan da 7 günlük denemeyle başlar. Kart Stripe tarafından saklanır. Ücretli devam açıkça onaylanmadan ödeme alınmaz. Onaydan önce tutar ve tarih gösterilir."],
        ["Seçim, faturalandırılan fiyatı değiştirir mi?", "Evet. Seçilen tutar ve para birimi ödemeden önce doğrulanır. Farklı bir Stripe fiyatı reddedilir."],
        ...(country.code === "CA" ? [["Yıllık tasarruf ne kadar?", "Base yılda 89,89 CAD, Professional 249,89 CAD ve Enterprise 599,89 CAD tasarruf sağlar."]] : []),
        ["İlk ödeme öncesinde iptal edebilir miyim?", "Evet. Deneme süresi bitmeden iptal etmek ilk abonelik ödemesini önler."],
        ["Yapay zekâ kredileri nasıl çalışır?", "Base aylık 6.500, Professional 25.000 ve Enterprise 50.000 kredi içerir. Starter, Growth ve Scale paketleri yıllık indirim olmadan ayrıca satın alınabilir. 25.000 kredilik Growth paketi aylık kredilerin yerine geçmez."],
        ["Tüm çalışanlarım AVENQO kullanabilir mi?", "Evet. Her planda ticari çalışan hesabı sınırı yoktur. Rol izinleri geçerlidir; yapay zekâ kredileri ve depolama şirket genelinde paylaşılır."],
        ["Enterprise ücreti hemen alınır mı?", "Hayır. Enterprise da 7 günlük deneme sunar. Yerel ücret ve koşullar yetkilendirmeden önce onaylanır."],
        ["Mevcut aboneliklerin fiyatı değişir mi?", "Hayır. Mevcut aboneliklerin kazanılmış fiyatları korunur."],
        ["Sesli görüşme dakikaları ve depolama dahil mi?", "Sesli görüşme dakikaları ayrı ücretlendirilir. Özel S3 belge depolaması dahildir: Base 100 GB, Professional 300 GB, Enterprise 1 TB."],
        ["Verilerim birbirinden ayrılıyor mu?", "Evet. Her şirket sunucu bağlamıyla yalıtılır. Süper yönetici ticari içeriğe erişmez."],
      ]
    : isRo ? [
        ["Ce include perioada de probă de 7 zile?", "Toate cele trei abonamente încep cu o perioadă de probă de 7 zile. Cardul este salvat de Stripe. Nu se efectuează nicio debitare fără confirmarea explicită a continuării cu plată. Suma și data sunt afișate înainte de confirmare."],
        ["Selectorul modifică prețul facturat?", "Da. Suma și moneda selectate sunt verificate înainte de plată. Un preț Stripe diferit este refuzat."],
        ...(country.code === "CA" ? [["Care sunt economiile anuale?", "Base: 89,89 CAD anual; Professional: 249,89 CAD; Enterprise: 599,89 CAD."]] : []),
        ["Pot anula înainte de prima debitare?", "Da. Anularea înainte de sfârșitul perioadei de probă împiedică prima debitare a abonamentului."],
        ["Cum funcționează creditele IA?", "Base include 6.500 de credite lunar, Professional include 25.000, iar Enterprise 50.000. Pachetele Starter, Growth și Scale se adaugă ulterior, fără reducere anuală. Pachetul Growth de 25.000 de credite se achiziționează separat și nu înlocuiește creditele lunare incluse."],
        ["Toți angajații mei pot folosi AVENQO?", "Da. Fiecare abonament include conturi de angajați fără limită comercială. Permisiunile în funcție de rol rămân aplicabile, iar creditele IA și stocarea sunt partajate la nivel de companie."],
        ["Enterprise este facturat imediat?", "Nu. Enterprise oferă și o perioadă de probă de 7 zile. Tariful local și condițiile sunt confirmate înainte de autorizare."],
        ["Se modifică prețurile abonamentelor existente?", "Nu. Abonamentele existente păstrează tariful dobândit."],
        ["Sunt incluse minutele de voce și stocarea?", "Minutele de voce sunt facturate separat. Este inclusă stocarea privată a documentelor S3: Base 100 GB, Professional 300 GB, Enterprise 1 TB."],
        ["Datele mele sunt izolate?", "Da. Fiecare companie este izolată prin contextul serverului. Superadministratorul nu accesează conținutul de afaceri."],
      ] : [
        ["What does the 7-day trial include?", "All three plans start with a 7-day trial. The card is stored by Stripe. No charge without explicit confirmation of paid continuation. The amount and date are shown before confirmation."],
        ["Does the selector change the billed price?", "Yes. The selected amount and currency are verified before payment. A different Stripe price is refused."],
        ...(country.code === "CA" ? [["What are the yearly savings?", "Base saves 89.89 per year. Professional saves 249.89. Enterprise saves 599.89."]] : []),
        ["Can I cancel before the first charge?", "Yes. Cancelling before the trial ends prevents the first subscription charge."],
        ["How do AI credits work?", "Base includes 6,500 credits per month. Professional includes 25,000 and Enterprise 50,000. Starter, Growth and Scale packs are added later, with no yearly discount. The 25,000 Growth pack is a separate purchase and does not replace the monthly inclusion."],
        ["Can all my employees use AVENQO?", "Yes. Every plan includes employee accounts without a commercial seat cap. Role permissions still apply, and AI credits and storage are shared across the company."],
        ["Is Enterprise billed immediately?", "No. Enterprise also offers a 7-day trial. Its local rate and terms are confirmed before authorization."],
        ["Do existing subscriptions change price?", "No. Existing subscriptions keep their acquired price."],
        ["Are voice minutes and storage included?", "Voice minutes stay billed separately. Dedicated private S3 storage included: Base 100 GB, Professional 300 GB, Enterprise 1 TB."],
        ["Is my data isolated?", "Yes. Each company is isolated by the server context. Super Admin does not access business content."],
      ];

  return (
    <main>
      <Header />
      <section className="section pricing-page-hero" style={{ paddingTop: 140, paddingBottom: 28 }}>
        <div className="page-shell" style={{ textAlign: "center", maxWidth: 760, margin: "0 auto" }}>
          <h1 style={{ fontSize: "clamp(28px, 4vw, 42px)", margin: "0 0 10px", fontWeight: 700, letterSpacing: "-0.02em" }}>
            {publicCopy.pricingHero}
          </h1>
          <p style={{ color: "var(--muted)", marginBottom: 22 }}>
            {publicCopy.trialDays} · {billing.beforeTax.replace("CAD", country.currency)}
          </p>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell">
          <CommercialBillingPeriod locale={locale} interval={interval} onChange={setInterval} />
          <div className="pricing-grid">
            {plans.map((plan) => (
              <article key={plan.tier} className={`price-card ${plan.featured ? "featured-price" : ""}`}>
                <span>{plan.tier}</span>
                <h3 style={plan.featured ? { color: "#7dd3fc" } : undefined}>{plan.title}</h3>
                {plan.from && <div style={{ fontSize: 13, opacity: 0.75 }}>{billing.from}</div>}
                <div style={{ margin: "8px 0 4px" }}>
                  <span style={{ fontSize: 36, fontWeight: 800 }}>{plan.price}</span>
                  <span style={{ fontSize: 14, marginLeft: 6, opacity: 0.75 }}>{plan.period}</span>
                </div>
                <div style={{borderTop:"1px solid var(--border)", paddingTop:16, marginTop:12}}><strong style={{fontSize:22}}>{plan.moduleCount}</strong><p style={{color:"var(--muted)"}}>{plan.moduleSubtitle}</p></div>
                <ul>
                  {plan.items.map((item) => (
                    <li key={item}><Check size={16} /> {item}</li>
                  ))}
                </ul>
                {available ? <Link
                  href={plan.href}
                  className="button button-primary"
                  onClick={() => { writeSignupIntent({ plan: plan.code, interval, currency: country.currency, country: country.code, lang: locale, pack: null }); }}
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, marginTop: "auto" }}
                >
                  {plan.action} <ArrowRight size={16} />
                </Link> : <button type="button" className="button button-primary" disabled aria-disabled="true">{pending ? "…" : unavailable}</button>}
              </article>
            ))}
          </div>
          <PlanComparison locale={locale} interval={interval} country={country.code} currency={country.currency} canSignup={available} />
          <p style={{ marginTop: 16, fontSize: 13, color: "var(--muted)", textAlign: "center" }}>
            {isFr
              ? "Les abonnements déjà actifs conservent leur tarif acquis. Stockage privé S3 : 100 Go (Base), 300 Go (Pro), 1 To (Enterprise)."
              : isTr ? "Mevcut aboneliklerin kazanılmış fiyatları korunur. Özel S3 depolaması: 100 GB (Base), 300 GB (Professional), 1 TB (Enterprise)." : isRo ? "Abonamentele active își păstrează tariful dobândit. Stocare privată S3: 100 GB (Base), 300 GB (Pro), 1 TB (Enterprise)." : "Existing active subscriptions keep their acquired price. Private S3 storage: 100 GB (Base), 300 GB (Pro), 1 TB (Enterprise)."}
          </p>
        </div>
      </section>

      {country.code === "CA" && <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell" style={{ textAlign: "center" }}>
          <h2 style={{ fontSize: 28, marginBottom: 8 }}>{isFr ? "Packs de crédits IA" : isTr ? "Yapay zekâ kredi paketleri" : isRo ? "Pachete de credite IA" : "AI credit packs"}</h2>
          <p style={{ color: "var(--muted)", marginBottom: 20 }}>
            {isFr ? "Starter 19,99 $, Growth 69,99 $, Scale 129,99 $. CAD avant taxes. Les packs ne reçoivent pas la remise annuelle." : isTr ? "Starter 19,99 CAD, Growth 69,99 CAD, Scale 129,99 CAD. Vergiler hariç. Paketler yıllık indirime dahil değildir." : isRo ? "Starter 19,99 CAD, Growth 69,99 CAD, Scale 129,99 CAD. Înainte de taxe. Pachetele nu beneficiază de reducerea anuală." : "Starter 19.99, Growth 69.99, Scale 129.99. CAD before tax. Packs do not receive the yearly discount."}
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 16 }}>
            {[
              ["Starter", "credits_6500", "6 500", "19,99 $"],
              ["Growth", "credits_25000", "25 000", "69,99 $"],
              ["Scale", "credits_65000", "65 000", "129,99 $"],
            ].map(([name, code, credits, price]) => (
              <article key={code} className="price-card">
                <span>{name}</span>
                <h3>{credits} {isFr ? "crédits" : isTr ? "kredi" : isRo ? "credite" : "credits"}</h3>
                <p style={{ fontSize: 24, fontWeight: 800 }}>{price}</p>
                <Link
                  href={`/signup?${new URLSearchParams({ interval, lang: locale, currency: "CAD", pack: code }).toString()}`}
                  className="button button-primary"
                  onClick={() => writeSignupIntent({ plan: null, interval, currency: "CAD", lang: locale, pack: code })}
                  style={{ display: "flex", justifyContent: "center", marginTop: 12 }}
                >
                  {isFr ? "Choisir ce pack" : isTr ? "Bu paketi seç" : isRo ? "Alege acest pachet" : "Choose this pack"}
                </Link>
              </article>
            ))}
          </div>
          <p style={{ marginTop: 18 }}>
            <Link className="trust-text-link" href="/billing/customize">{isFr ? "Personnaliser mon abonnement" : isTr ? "Aboneliğimi özelleştir" : isRo ? "Personalizează abonamentul meu" : "Customize my subscription"}</Link>
          </p>
        </div>
      </section>}

      <section className="section faq-section" id="faq">
        <div className="page-shell faq-grid">
          <div>
            <span className="section-kicker">FAQ</span>
            <h2>{isFr ? "Questions commerciales" : isTr ? "Abonelik hakkında sorular" : isRo ? "Întrebări comerciale" : "Commercial questions"}</h2>
          </div>
          <div className="faq-list">
            {faqs.map(([question, answer]) => (
              <details key={question}>
                <summary>{question}<span>+</span></summary>
                <p>{answer}</p>
              </details>
            ))}
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
