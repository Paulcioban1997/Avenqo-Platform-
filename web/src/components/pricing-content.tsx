"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check } from "lucide-react";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { useLocale } from "@/lib/i18n/locale-context";
import { COMMERCIAL_PREVIEW, formatCad, type BillingInterval } from "@/lib/commercial-preview";
import { writeSignupIntent } from "@/lib/signup-intent";

function signupHref(plan: string, interval: BillingInterval, locale: string, pack?: string) {
  const params = new URLSearchParams({ plan, interval, lang: locale, currency: "CAD" });
  if (pack) params.set("pack", pack);
  return `/signup?${params.toString()}`;
}

export function PricingContent() {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [interval, setInterval] = useState<BillingInterval>("month");
  const annual = interval === "year";

  const plans = useMemo(() => {
    const base = COMMERCIAL_PREVIEW.base;
    const pro = COMMERCIAL_PREVIEW.professional;
    const ent = COMMERCIAL_PREVIEW.enterprise;
    return [
      {
        code: "base",
        tier: "Base",
        title: isFr ? "Pour démarrer" : "To get started",
        price: formatCad(annual ? base.annual : base.monthly, locale),
        period: annual ? (isFr ? "/ année" : "/ year") : (isFr ? "/ mois" : "/ month"),
        from: false,
        savings: annual ? (isFr ? `Économisez ${formatCad(base.savings, locale)} par année` : `Save ${formatCad(base.savings, locale)} per year`) : null,
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(base.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(base.monthlyEquivalent, locale)} / month`) : null,
        items: isFr
          ? ["2 modules métier", "6 500 crédits IA / mois", "1 à 3 utilisateurs (plafond absolu) · 1 site", base.storageLabelFr]
          : ["2 business modules", "6,500 AI credits / month", "1 to 3 users (strict cap) · 1 site", base.storageLabelEn],
        href: signupHref("base", interval, locale),
        action: isFr ? "Commencer mon essai gratuit" : "Start my free trial",
        featured: false,
      },
      {
        code: "professional",
        tier: "Professional",
        title: isFr ? "Pour accélérer" : "To accelerate",
        price: formatCad(annual ? pro.annual : pro.monthly, locale),
        period: annual ? (isFr ? "/ année" : "/ year") : (isFr ? "/ mois" : "/ month"),
        from: false,
        savings: annual ? (isFr ? `Économisez ${formatCad(pro.savings, locale)} par année` : `Save ${formatCad(pro.savings, locale)} per year`) : null,
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(pro.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(pro.monthlyEquivalent, locale)} / month`) : null,
        items: isFr
          ? ["5 modules métier", "25 000 crédits IA / mois", "1 à 10 utilisateurs (plafond absolu) · 3 sites", pro.storageLabelFr]
          : ["5 business modules", "25,000 AI credits / month", "1 to 10 users (strict cap) · 3 sites", pro.storageLabelEn],
        href: signupHref("professional", interval, locale),
        action: isFr ? "Commencer mon essai gratuit" : "Start my free trial",
        featured: true,
      },
      {
        code: "enterprise",
        tier: "Enterprise",
        title: isFr ? "Pour orchestrer" : "To orchestrate",
        price: formatCad(annual ? ent.annual : ent.monthly, locale),
        period: annual ? (isFr ? "/ année" : "/ year") : (isFr ? "/ mois" : "/ month"),
        from: true,
        savings: annual ? (isFr ? `Économisez ${formatCad(ent.savings, locale)} par année` : `Save ${formatCad(ent.savings, locale)} per year`) : null,
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(ent.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(ent.monthlyEquivalent, locale)} / month`) : null,
        items: isFr
          ? ["Modules et utilisateurs selon contrat", "Crédits IA personnalisés", "Configuration et devis personnalisés", ent.storageLabelFr]
          : ["Modules and seats by contract", "Custom AI credits", "Custom setup and quote", ent.storageLabelEn],
        href: signupHref("enterprise", interval, locale),
        action: isFr ? "Configurer mon entreprise" : "Configure my company",
        featured: false,
      },
    ];
  }, [annual, interval, isFr, locale]);

  const faqs = isFr
    ? [
        ["Que comprend l’essai de 7 jours ?", "Base et Professional démarrent par un essai de 7 jours. La carte est enregistrée par Stripe. Le premier prélèvement a lieu après 7 jours, sauf annulation. Le montant et la date sont affichés avant le paiement."],
        ["Le sélecteur change-t-il le prix facturé ?", "Oui. Mensuel affiche et prépare 39,99 $ ou 89,99 $. Annuel affiche et prépare 399,99 $ ou 899,99 $. Un tarif Stripe différent est refusé."],
        ["Quelles sont les économies annuelles ?", "Base économise 79,89 $ par année. Professional économise 179,89 $. Enterprise, à partir du tarif affiché, économise 499,89 $."],
        ["Puis-je annuler avant le premier prélèvement ?", "Oui. L’annulation avant la fin de l’essai empêche le premier prélèvement de l’abonnement."],
        ["Comment fonctionnent les crédits IA ?", "Base inclut 6 500 crédits par mois. Professional inclut 25 000. Les packs Starter, Growth et Scale s’ajoutent ensuite, sans remise annuelle. Le pack Growth de 25 000 crédits est un achat séparé et ne remplace pas l’inclusion mensuelle."],
        ["Puis-je dépasser 3 ou 10 utilisateurs ?", "Non : les plafonds sont stricts (3 utilisateurs pour Base, 10 pour Professional, incluant le propriétaire). Pour davantage de membres, passez à l’offre supérieure ou demandez un contrat Enterprise. Les droits acquis historiques sont préservés."],
        ["Enterprise est-il facturé tout de suite ?", "Non. À partir de 249,99 $ CAD/mois ou 2 499,99 $ CAD/an, les conditions contractuelles sont validées avant toute facturation."],
        ["Les anciens abonnements changent-ils de prix ?", "Non. Les abonnements déjà liés à Stripe à 29,99 $ ou 49,99 $ conservent leur tarif acquis."],
        ["Les minutes vocales et le stockage sont-ils inclus ?", "Les minutes vocales restent facturées séparément. Stockage documentaire privé S3 inclus : Base 500 Go (fichier max 250 Mo), Professional 2 To (fichier max 1 Go), Enterprise jusqu’à 100 To selon contrat (fichier max 5 Go)."],
        ["Mes données sont-elles isolées ?", "Oui. Chaque entreprise est isolée par le contexte serveur. Le Super Admin n’accède pas au contenu métier."],
      ]
    : [
        ["What does the 7-day trial include?", "Base and Professional start with a 7-day trial. The card is stored by Stripe. The first charge happens after 7 days unless cancelled. The amount and date are shown before payment."],
        ["Does the selector change the billed price?", "Yes. Monthly prepares 39.99 or 89.99. Yearly prepares 399.99 or 899.99. A different Stripe price is refused."],
        ["What are the yearly savings?", "Base saves 79.89 per year. Professional saves 179.89. Enterprise, from the displayed price, saves 499.89."],
        ["Can I cancel before the first charge?", "Yes. Cancelling before the trial ends prevents the first subscription charge."],
        ["How do AI credits work?", "Base includes 6,500 credits per month. Professional includes 25,000. Starter, Growth and Scale packs are added later, with no yearly discount. The 25,000 Growth pack is a separate purchase and does not replace the monthly inclusion."],
        ["Can I exceed 3 or 10 users?", "No: seat caps are strict (3 users for Base, 10 for Professional, including the owner). Upgrade your plan or contact us for a custom Enterprise agreement. Existing grandfathered rights are preserved."],
        ["Is Enterprise billed immediately?", "No. Starting at $249.99 CAD/month or $2,499.99 CAD/year, contractual terms are confirmed before billing."],
        ["Do existing subscriptions change price?", "No. Subscriptions already linked to Stripe at 29.99 or 49.99 keep their acquired price."],
        ["Are voice minutes and storage included?", "Voice minutes stay billed separately. Dedicated private S3 storage included: Base 500 GB (250 MB max file), Professional 2 TB (1 GB max file), Enterprise up to 100 TB by contract (5 GB max file)."],
        ["Is my data isolated?", "Yes. Each company is isolated by the server context. Super Admin does not access business content."],
      ];

  return (
    <main>
      <Header />
      <section className="section pricing-page-hero" style={{ paddingTop: 140, paddingBottom: 28 }}>
        <div className="page-shell" style={{ textAlign: "center", maxWidth: 760, margin: "0 auto" }}>
          <h1 style={{ fontSize: "clamp(28px, 4vw, 42px)", margin: "0 0 10px", fontWeight: 700, letterSpacing: "-0.02em" }}>
            {isFr ? "Choisissez le plan qui propulse votre entreprise." : "Choose the plan that moves your company forward."}
          </h1>
          <p style={{ color: "var(--muted)", marginBottom: 22 }}>
            {isFr ? "7 jours d’essai gratuit · Tarifs CAD avant taxes" : "7-day free trial · CAD prices before tax"}
          </p>
          <div role="group" aria-label={isFr ? "Périodicité" : "Billing period"} style={{ display: "inline-flex", padding: 4, borderRadius: 999, background: "#f3f4f6", gap: 4 }}>
            <button type="button" aria-pressed={!annual} onClick={() => setInterval("month")} style={{ border: 0, borderRadius: 999, padding: "8px 18px", fontWeight: 700, background: !annual ? "#fff" : "transparent", color: "#111827", boxShadow: !annual ? "0 1px 2px rgba(0,0,0,.08)" : "none" }}>
              {isFr ? "Mensuel" : "Monthly"}
            </button>
            <button type="button" aria-pressed={annual} onClick={() => setInterval("year")} style={{ border: 0, borderRadius: 999, padding: "8px 18px", fontWeight: 700, background: annual ? "#fff" : "transparent", color: annual ? "#111827" : "#6b7280" }}>
              {isFr ? "Annuel · Économisez" : "Yearly · Save"}
            </button>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell">
          <div className="pricing-grid">
            {plans.map((plan) => (
              <article key={plan.tier} className={`price-card ${plan.featured ? "featured-price" : ""}`}>
                <span>{plan.tier}</span>
                <h3 style={plan.featured ? { color: "#7dd3fc" } : undefined}>{plan.title}</h3>
                {plan.from && <div style={{ fontSize: 13, opacity: 0.75 }}>{isFr ? "À partir de" : "From"}</div>}
                <div style={{ margin: "8px 0 4px" }}>
                  <span style={{ fontSize: 36, fontWeight: 800 }}>{plan.price}</span>
                  <span style={{ fontSize: 14, marginLeft: 6, opacity: 0.75 }}>{plan.period}</span>
                </div>
                {plan.savings && <div style={{ fontSize: 14, fontWeight: 700, color: plan.featured ? "#60a5fa" : "#075fc6", marginBottom: 4 }}>{plan.savings}</div>}
                {plan.equivalent && <div style={{ fontSize: 13, opacity: 0.8, marginBottom: 8 }}>{plan.equivalent}</div>}
                <ul>
                  {plan.items.map((item) => (
                    <li key={item}><Check size={16} /> {item}</li>
                  ))}
                </ul>
                <Link
                  href={plan.href}
                  className="button button-primary"
                  onClick={() => writeSignupIntent({ plan: plan.code, interval, currency: "CAD", lang: locale, pack: null })}
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, marginTop: "auto" }}
                >
                  {plan.action} <ArrowRight size={16} />
                </Link>
              </article>
            ))}
          </div>
          <p style={{ marginTop: 16, fontSize: 13, color: "var(--muted)", textAlign: "center" }}>
            {isFr
              ? "Les abonnements déjà actifs conservent leur tarif acquis. Stockage privé S3 : 500 Go (Base), 2 To (Pro), jusqu’à 100 To (Enterprise)."
              : "Existing active subscriptions keep their acquired price. Private S3 storage: 500 GB (Base), 2 TB (Pro), up to 100 TB (Enterprise)."}
          </p>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell" style={{ textAlign: "center" }}>
          <h2 style={{ fontSize: 28, marginBottom: 8 }}>{isFr ? "Packs de crédits IA" : "AI credit packs"}</h2>
          <p style={{ color: "var(--muted)", marginBottom: 20 }}>
            {isFr ? "Starter 19,99 $, Growth 69,99 $, Scale 129,99 $. CAD avant taxes. Les packs ne reçoivent pas la remise annuelle." : "Starter 19.99, Growth 69.99, Scale 129.99. CAD before tax. Packs do not receive the yearly discount."}
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 16 }}>
            {[
              ["Starter", "credits_6500", "6 500", "19,99 $"],
              ["Growth", "credits_25000", "25 000", "69,99 $"],
              ["Scale", "credits_65000", "65 000", "129,99 $"],
            ].map(([name, code, credits, price]) => (
              <article key={code} className="price-card">
                <span>{name}</span>
                <h3>{credits} {isFr ? "crédits" : "credits"}</h3>
                <p style={{ fontSize: 24, fontWeight: 800 }}>{price}</p>
                <Link
                  href={`/signup?${new URLSearchParams({ interval, lang: locale, currency: "CAD", pack: code }).toString()}`}
                  className="button button-primary"
                  onClick={() => writeSignupIntent({ plan: null, interval, currency: "CAD", lang: locale, pack: code })}
                  style={{ display: "flex", justifyContent: "center", marginTop: 12 }}
                >
                  {isFr ? "Choisir ce pack" : "Choose this pack"}
                </Link>
              </article>
            ))}
          </div>
          <p style={{ marginTop: 18 }}>
            <Link className="trust-text-link" href="/billing/customize">{isFr ? "Personnaliser mon abonnement" : "Customize my subscription"}</Link>
          </p>
        </div>
      </section>

      <section className="section faq-section" id="faq">
        <div className="page-shell faq-grid">
          <div>
            <span className="section-kicker">FAQ</span>
            <h2>{isFr ? "Questions commerciales" : "Commercial questions"}</h2>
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
