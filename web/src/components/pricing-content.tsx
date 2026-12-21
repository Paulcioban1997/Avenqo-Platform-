"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, ShieldCheck, Sparkles, Zap } from "lucide-react";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { useLocale, useTranslations } from "@/lib/i18n/locale-context";
import { COMMERCIAL_PREVIEW, formatCad, type BillingInterval } from "@/lib/commercial-preview";
import { writeSignupIntent } from "@/lib/signup-intent";

function signupHref(plan: string, interval: BillingInterval, locale: string) {
  const params = new URLSearchParams({ plan, interval, lang: locale, currency: "CAD" });
  return `/signup?${params.toString()}`;
}

export function PricingContent() {
  const t = useTranslations();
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
        tier: "Base",
        title: isFr ? "Pour démarrer" : "To get started",
        price: formatCad(annual ? base.annual : base.monthly, locale),
        period: annual ? (isFr ? "/ an" : "/ year") : (isFr ? "/ mois" : "/ month"),
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(base.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(base.monthlyEquivalent, locale)} / month`) : (isFr ? "Facturation mensuelle" : "Billed monthly"),
        savings: annual ? (isFr ? `Économisez ${formatCad(base.savings, locale)} / an` : `Save ${formatCad(base.savings, locale)} / year`) : null,
        credits: isFr ? "6 500 crédits IA inclus / mois" : "6,500 AI credits included / month",
        items: isFr
          ? ["2 modules métier au choix", "Jusqu’à 3 utilisateurs (1 site)", "10 Gio de stockage proposé*", "2 connexions externes", "IA Central incluse", "Support standard (courriel)"]
          : ["2 business modules of your choice", "Up to 3 users (1 site)", "10 GiB proposed storage*", "2 external connections", "Central AI included", "Standard email support"],
        href: signupHref("base", interval, locale),
        action: isFr ? "Essai gratuit 7 jours" : "7-day free trial",
        featured: false,
      },
      {
        tier: "Professional",
        title: isFr ? "Pour accélérer votre croissance" : "To accelerate your growth",
        price: formatCad(annual ? pro.annual : pro.monthly, locale),
        period: annual ? (isFr ? "/ an" : "/ year") : (isFr ? "/ mois" : "/ month"),
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(pro.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(pro.monthlyEquivalent, locale)} / month`) : (isFr ? "Facturation mensuelle" : "Billed monthly"),
        savings: annual ? (isFr ? `Économisez ${formatCad(pro.savings, locale)} / an` : `Save ${formatCad(pro.savings, locale)} / year`) : null,
        credits: isFr ? "20 000 crédits IA inclus / mois" : "20,000 AI credits included / month",
        items: isFr
          ? ["5 modules métier au choix", "Jusqu’à 10 utilisateurs (3 sites)", "50 Gio de stockage proposé*", "5 connexions externes", "IA Central et agents avancés", "Support prioritaire"]
          : ["5 business modules of your choice", "Up to 10 users (3 sites)", "50 GiB proposed storage*", "5 external connections", "Central AI and advanced agents", "Priority support"],
        href: signupHref("professional", interval, locale),
        action: isFr ? "Essai gratuit 7 jours" : "7-day free trial",
        featured: true,
      },
      {
        tier: "Enterprise",
        title: isFr ? "Pour les organisations multisites" : "For multi-site organizations",
        price: `${isFr ? "À partir de" : "From"} ${formatCad(annual ? ent.annual : ent.monthly, locale)}`,
        period: annual ? (isFr ? "/ an" : "/ year") : (isFr ? "/ mois" : "/ month"),
        equivalent: annual ? (isFr ? `Équivalent à ${formatCad(ent.monthlyEquivalent, locale)} / mois` : `Equivalent to ${formatCad(ent.monthlyEquivalent, locale)} / month`) : (isFr ? "Selon contrat" : "By contract"),
        savings: annual ? (isFr ? `Économie indicative ${formatCad(ent.savings, locale)} / an` : `Indicative savings ${formatCad(ent.savings, locale)} / year`) : null,
        credits: isFr ? "Crédits IA et stockage sur mesure" : "Custom AI credits and storage",
        items: isFr
          ? ["Modules selon contrat", "Utilisateurs et sites selon vos besoins", "Stockage dimensionné, dès 250 Gio+", "Connecteurs et intégrations avancés", "Gouvernance, sécurité et SLA contractuels", "Support dédié et accompagnement"]
          : ["Modules by contract", "Users and sites according to need", "Sized storage, from 250 GiB+", "Advanced connectors and integrations", "Contractual governance, security and SLA", "Dedicated support"],
        href: "/contact",
        action: isFr ? "Demander un devis" : "Request a quote",
        featured: false,
      },
    ];
  }, [annual, interval, isFr, locale]);

  const faqs = isFr
    ? [
        ["Que comprend l’essai gratuit de 7 jours ?", "L’essai dure 7 jours. La carte est recueillie par Stripe, jamais dans Avenqo. Le premier prélèvement a lieu après l’essai, sauf annulation."],
        ["Dois-je fournir une carte bancaire ?", "Oui, via Stripe Checkout. Avenqo ne saisit pas le numéro de carte. Pendant l’essai, le montant dû aujourd’hui est 0,00 $."],
        ["Quand serai-je facturé ?", "Après 7 jours, selon la périodicité mensuelle ou annuelle choisie, sauf annulation avant la fin de l’essai. Le premier prélèvement correspond au prix affiché. Un tarif Stripe différent est refusé."],
        ["Puis-je changer d’abonnement plus tard ?", "Un changement d’offre passe par le parcours d’abonnement. Les droits déjà acquis des entreprises existantes ne sont pas réécrits par cet aperçu."],
        ["Comment fonctionnent les crédits IA ?", "Base inclut 6 500 crédits par mois et Professional 20 000. Pendant l’essai proposé: 1 000 crédits Base et 3 000 Professional. Les packs restent des compléments."],
        ["Les appels téléphoniques sont-ils inclus ?", "Non, pas en illimité. Les minutes vocales doivent être plafonnées ou prépayées, séparément des crédits IA."],
        ["Puis-je ajouter des utilisateurs ou des modules ?", "Oui, depuis Personnaliser mon abonnement. Un utilisateur supplémentaire coûte 7,99 $, un site 14,99 $ et un module 19,99 $, en CAD avant taxes. Si Base plus options atteint Professional, un changement d’offre est recommandé, jamais appliqué sans votre accord."],
        ["Mes données sont-elles isolées ?", "Oui. Chaque entreprise est isolée par le contexte serveur. Le Super Admin n’accède pas au contenu métier."],
      ]
    : [
        ["What does the 7-day free trial include?", "The trial lasts 7 days. The card is collected by Stripe, never inside Avenqo. The first charge happens after the trial unless it is cancelled."],
        ["Do I need a credit card?", "Yes, through Stripe Checkout. Avenqo does not collect the card number. During the trial, the amount due today is 0.00."],
        ["When will I be billed?", "After 7 days, on the selected monthly or yearly period, unless the trial is cancelled first. The first charge matches the displayed price. A different Stripe price is refused."],
        ["Can I change plan later?", "A plan change goes through the subscription flow. Existing company rights are not rewritten by this preview."],
        ["How do AI credits work?", "Base includes 6,500 credits per month and Professional 20,000. Proposed trial credits: 1,000 for Base and 3,000 for Professional. Packs remain add-ons."],
        ["Are phone calls included?", "Not as unlimited usage. Voice minutes must be capped or prepaid, separately from AI credits."],
        ["Can I add users or modules?", "Yes, from Customize my subscription. An extra user is 7.99, a site 14.99, and a module 19.99, in CAD before tax. If Base plus options reaches Professional, a plan change is recommended and never applied without your consent."],
        ["Is my data isolated?", "Yes. Each company is isolated by the server context. Super Admin does not access business content."],
      ];

  return (
    <main>
      <Header />
      <section className="section pricing-page-hero" style={{ paddingTop: 140, paddingBottom: 36 }}>
        <div className="page-shell" style={{ textAlign: "center", maxWidth: 860, margin: "0 auto" }}>
          <span className="section-kicker">{isFr ? "TARIFICATION AVENQO" : "AVENQO PRICING"}</span>
          <h1 style={{ fontSize: "clamp(34px, 4.5vw, 54px)", margin: "14px 0 16px", fontWeight: 700, letterSpacing: "-0.02em" }}>
            {isFr ? "Choisissez le plan qui propulse votre entreprise." : "Choose the plan that moves your company forward."}
          </h1>
          <p style={{ fontSize: "clamp(16px, 2vw, 19px)", color: "var(--muted)", lineHeight: 1.6, maxWidth: 680, margin: "0 auto 24px" }}>
            {isFr ? "Une plateforme tout-en-un avec IA, données en temps réel, automatisation et connecteurs." : "An all-in-one platform with AI, real-time data, automation and connectors."}
          </p>
          <div style={{ display: "flex", justifyContent: "center", gap: 18, flexWrap: "wrap", fontSize: 14, color: "var(--muted)", marginBottom: 22 }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><Check size={16} color="#075fc6" /> {isFr ? "7 jours d’essai gratuit" : "7-day free trial"}</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><Zap size={16} color="#075fc6" /> {isFr ? "Paiement sécurisé par Stripe" : "Secure Stripe payment"}</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}><ShieldCheck size={16} color="#075fc6" /> {isFr ? "Données isolées" : "Isolated data"}</span>
          </div>
          <div role="group" aria-label={isFr ? "Périodicité" : "Billing period"} style={{ display: "inline-flex", padding: 4, borderRadius: 999, border: "1px solid var(--line)", background: "#fff", gap: 4 }}>
            <button type="button" aria-pressed={!annual} onClick={() => setInterval("month")} style={{ border: 0, borderRadius: 999, padding: "8px 16px", fontWeight: 700, background: !annual ? "#075fc6" : "transparent", color: !annual ? "#fff" : "#334155" }}>
              {isFr ? "Mensuel" : "Monthly"}
            </button>
            <button type="button" aria-pressed={annual} onClick={() => setInterval("year")} style={{ border: 0, borderRadius: 999, padding: "8px 16px", fontWeight: 700, background: annual ? "#075fc6" : "transparent", color: annual ? "#fff" : "#334155" }}>
              {isFr ? "Annuel" : "Yearly"}
            </button>
            <span style={{ alignSelf: "center", padding: "0 10px", fontSize: 12, fontWeight: 700, color: "#047857" }}>{isFr ? "Économisez jusqu’à 17 %" : "Save up to 17%"}</span>
          </div>
          <p style={{ marginTop: 16, fontSize: 13, color: "var(--muted)" }}>
            {isFr
              ? "Prix en CAD avant taxes. Les abonnements déjà actifs conservent leur tarif acquis. Le stockage cumulé n’est pas encore une garantie commerciale. Fichier individuel: 250 Mio."
              : "Prices in CAD before tax. Existing active subscriptions keep their acquired price. Cumulative storage is not yet a commercial guarantee. Individual file limit: 250 MiB."}
          </p>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell">
          <div className="pricing-grid">
            {plans.map((plan) => (
              <article key={plan.tier} className={`price-card ${plan.featured ? "featured-price" : ""}`}>
                {plan.featured && <div className="popular">{isFr ? "Recommandé" : "Recommended"}</div>}
                <span>{plan.tier}</span>
                <h3>{plan.title}</h3>
                <div style={{ margin: "16px 0 2px" }}>
                  <span style={{ fontSize: plan.tier === "Enterprise" ? 28 : 36, fontWeight: 800 }}>{plan.price}</span>
                  <span style={{ fontSize: 14, marginLeft: 6, opacity: 0.75 }}>{plan.period}</span>
                </div>
                <div style={{ fontSize: 13, marginBottom: 8 }}>{plan.equivalent}</div>
                {plan.savings && <div style={{ fontSize: 13, fontWeight: 700, color: plan.featured ? "#86efac" : "#047857", marginBottom: 10 }}>{plan.savings}</div>}
                <div style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 600, padding: "4px 10px", borderRadius: 9999, background: "rgba(7, 95, 198, 0.1)", color: plan.featured ? "#dbeafe" : "#075fc6", marginBottom: 8 }}>
                  <Sparkles size={13} /> {plan.credits}
                </div>
                <ul>
                  {plan.items.map((item) => (
                    <li key={item}><Check size={16} /> {item}</li>
                  ))}
                </ul>
                <Link
                  href={plan.href}
                  className={plan.featured ? "button button-primary" : "button"}
                  onClick={() => {
                    if (plan.tier !== "Enterprise") {
                      writeSignupIntent({ plan: plan.tier.toLowerCase(), interval, currency: "CAD", lang: locale });
                    }
                  }}
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, marginTop: "auto" }}
                >
                  {plan.action} <ArrowRight size={16} />
                </Link>
              </article>
            ))}
          </div>
          <p style={{ marginTop: 18, fontSize: 13, color: "var(--muted)" }}>
            {isFr
              ? "* Stockage proposé sous réserve de validation du stockage objet et de sa rentabilité. Fichier individuel: 250 Mio. Les anciens plafonds 500 Gio, 2 Tio et 100 Tio ne sont pas des garanties commerciales."
              : "* Proposed storage depends on object-storage validation and profitability. Individual file limit: 250 MiB. The old 500 GiB, 2 TiB and 100 TiB ceilings are not commercial guarantees."}
          </p>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell">
          <h2 style={{ fontSize: 28, marginBottom: 16 }}>{isFr ? "Comparer les offres" : "Compare plans"}</h2>
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 14 }}>
              <thead>
                <tr>
                  {[isFr ? "Inclus" : "Included", "Base", "Professional", "Enterprise"].map((heading) => (
                    <th key={heading} style={{ textAlign: "left", padding: "10px 8px", borderBottom: "1px solid var(--line)" }}>{heading}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(isFr
                  ? [
                      ["Modules", "2", "5", "Selon contrat"],
                      ["Crédits IA / mois", "6 500", "20 000", "Selon contrat"],
                      ["Utilisateurs", "3", "10", "Selon contrat"],
                      ["Sites", "1", "3", "Selon contrat"],
                      ["Connexions", "2", "5", "Selon contrat"],
                      ["Stockage proposé", "10 Gio*", "50 Gio*", "Selon contrat"],
                      ["Fichier max.", "250 Mio", "250 Mio", "250 Mio"],
                    ]
                  : [
                      ["Modules", "2", "5", "By contract"],
                      ["AI credits / month", "6,500", "20,000", "By contract"],
                      ["Users", "3", "10", "By contract"],
                      ["Sites", "1", "3", "By contract"],
                      ["Connections", "2", "5", "By contract"],
                      ["Proposed storage", "10 GiB*", "50 GiB*", "By contract"],
                      ["Max file", "250 MiB", "250 MiB", "250 MiB"],
                    ]
                ).map((row) => (
                  <tr key={row[0]}>
                    {row.map((cell, cellIndex) => <td key={`${row[0]}-${cellIndex}`} style={{ padding: "10px 8px", borderBottom: "1px solid var(--line)" }}>{cell}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="section" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell" style={{ textAlign: "center" }}>
          <h2 style={{ fontSize: 28, marginBottom: 8 }}>{isFr ? "Packs de crédits IA" : "AI credit packs"}</h2>
          <p style={{ color: "var(--muted)", marginBottom: 20 }}>
            {isFr ? "Starter 19,99 $, Growth 69,99 $, Scale 129,99 $. CAD avant taxes. Les packs s’ajoutent aux crédits inclus." : "Starter 19.99, Growth 69.99, Scale 129.99. CAD before tax. Packs are added on top of included credits."}
          </p>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 16 }}>
            {[
              ["Starter", "6 500", "19.99 CAD"],
              ["Growth", "25 000", "69.99 CAD"],
              ["Scale", "65 000", "129.99 CAD"],
            ].map(([name, credits, price]) => (
              <article key={name} className="price-card">
                <span>{name}</span>
                <h3>{credits} {isFr ? "crédits" : "credits"}</h3>
                <p style={{ fontSize: 24, fontWeight: 800 }}>{price}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="section faq-section" id="faq">
        <div className="page-shell faq-grid">
          <div>
            <span className="section-kicker">{t.faq.kicker}</span>
            <h2>{isFr ? "Tout ce qu’il faut savoir sur les abonnements." : "What you need to know about subscriptions."}</h2>
            <p>{t.faq.subtitle}</p>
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

      <section className="final-cta">
        <div className="page-shell final-cta-inner">
          <div>
            <span>{t.finalCta.label}</span>
            <h2>{isFr ? "Créez votre espace Avenqo." : "Create your Avenqo workspace."}</h2>
          </div>
          <div>
            <Link className="button white-button" href={signupHref("professional", interval, locale)}>
              {isFr ? "Essai gratuit 7 jours" : "7-day free trial"} <ArrowRight size={17} />
            </Link>
            <Link className="text-link" href="/contact">{isFr ? "Demander un devis" : "Request a quote"}</Link>
            <Link className="text-link" href="/billing/customize">{isFr ? "Personnaliser mon abonnement" : "Customize my subscription"}</Link>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
