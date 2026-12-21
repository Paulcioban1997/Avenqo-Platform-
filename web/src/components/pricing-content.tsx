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
          ? ["Jusqu’à 2 modules métier au choix", "6 500 crédits IA / mois", "Jusqu’à 3 utilisateurs · 1 site", "IA Central incluse", "Support standard"]
          : ["Up to 2 business modules of your choice", "6,500 AI credits / month", "Up to 3 users · 1 site", "IA Central included", "Standard support"],
        href: signupHref("base", interval, locale),
        action: isFr ? "Essai gratuit 7 jours" : "7-day free trial",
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
          ? ["Jusqu’à 5 modules métier au choix", "20 000 crédits IA / mois", "Jusqu’à 10 utilisateurs · 3 sites", "IA Central et agents IA", "Support prioritaire"]
          : ["Up to 5 business modules of your choice", "20,000 AI credits / month", "Up to 10 users · 3 sites", "IA Central and AI agents", "Priority support"],
        href: signupHref("professional", interval, locale),
        action: isFr ? "Essai gratuit 7 jours" : "7-day free trial",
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
          ? ["Modules selon contrat", "Crédits IA personnalisés", "Utilisateurs et sites selon contrat", "Connecteurs selon contrat", "Gouvernance et SLA contractuels"]
          : ["Modules by contract", "Custom AI credits", "Users and sites by contract", "Connectors by contract", "Contractual governance and SLA"],
        href: `/contact?${new URLSearchParams({ plan: "enterprise", interval, lang: locale }).toString()}`,
        action: isFr ? "Demander un devis" : "Request a quote",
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
        ["Comment fonctionnent les crédits IA ?", "Base inclut 6 500 crédits par mois. Professional inclut 20 000. Les packs Starter, Growth et Scale s’ajoutent ensuite, sans remise annuelle."],
        ["Puis-je ajouter un utilisateur, un site ou un module ?", "Les utilisateurs et sites supplémentaires restent disponibles à 7,99 $ et 14,99 $ par mois, CAD avant taxes. Les nouveaux modules sont limités à 2 (Base), 5 (Professional) ou au contrat Enterprise. Les droits acquis sont conservés."],
        ["Enterprise est-il facturé tout de suite ?", "Non. Vous créez l’entreprise et configurez l’espace, puis les conditions contractuelles sont validées avant facturation."],
        ["Les anciens abonnements changent-ils de prix ?", "Non. Les abonnements déjà liés à Stripe à 29,99 $ ou 49,99 $ conservent leur tarif acquis."],
        ["Les minutes vocales et le stockage sont-ils inclus ?", "Les minutes vocales restent prépayées ou facturées à part. Le fichier individuel reste limité à 250 Mio sur toutes les offres. Les cibles de stockage cumulé sont 10 Gio pour Base, 50 Gio pour Professional et une capacité contractuelle pour Enterprise. Elles ne sont pas activées tant que le stockage objet n'est pas validé. Les extensions payantes restent fermées."],
        ["Mes données sont-elles isolées ?", "Oui. Chaque entreprise est isolée par le contexte serveur. Le Super Admin n’accède pas au contenu métier."],
      ]
    : [
        ["What does the 7-day trial include?", "Base and Professional start with a 7-day trial. The card is stored by Stripe. The first charge happens after 7 days unless cancelled. The amount and date are shown before payment."],
        ["Does the selector change the billed price?", "Yes. Monthly prepares 39.99 or 89.99. Yearly prepares 399.99 or 899.99. A different Stripe price is refused."],
        ["What are the yearly savings?", "Base saves 79.89 per year. Professional saves 179.89. Enterprise, from the displayed price, saves 499.89."],
        ["Can I cancel before the first charge?", "Yes. Cancelling before the trial ends prevents the first subscription charge."],
        ["How do AI credits work?", "Base includes 6,500 credits per month. Professional includes 20,000. Starter, Growth and Scale packs are added later, with no yearly discount."],
        ["Can I add a user, a site or a module?", "Additional users and sites remain available at CAD 7.99 and 14.99 per month before tax. New module selections are limited to 2 (Base), 5 (Professional), or the Enterprise contract. Existing paid rights are retained."],
        ["Is Enterprise billed immediately?", "No. You create the company and configure the workspace, then contractual terms are confirmed before billing."],
        ["Do existing subscriptions change price?", "No. Subscriptions already linked to Stripe at 29.99 or 49.99 keep their acquired price."],
        ["Are voice minutes and storage included?", "Voice minutes stay prepaid or billed separately. Individual files stay limited to 250 MiB on every plan. Cumulative storage targets are 10 GiB for Base, 50 GiB for Professional, and a contract capacity for Enterprise. They stay inactive until object storage is validated. Paid storage extensions stay closed."],
        ["Is my data isolated?", "Yes. Each company is isolated by the server context. Super Admin does not access business content."],
      ];

  return (
    <main className="avq-commercial-pricing">
      <Header />
      <section className="section pricing-page-hero" style={{ paddingTop: 140, paddingBottom: 28 }}>
        <div className="page-shell" style={{ textAlign: "center", maxWidth: 760, margin: "0 auto" }}>
          <h1 style={{ fontSize: "clamp(28px, 4vw, 42px)", margin: "0 0 10px", fontWeight: 700, letterSpacing: "-0.02em" }}>
            {isFr ? "Choisissez le plan qui propulse votre entreprise." : "Choose the plan that moves your company forward."}
          </h1>
          <p style={{ color: "var(--muted)", marginBottom: 22 }}>
            {isFr ? "Tarifs CAD avant taxes · Total taxes comprises présenté avant confirmation" : "CAD prices before tax · Tax-inclusive total shown before confirmation"}
          </p>
          <div role="group" className="avq-billing-period" aria-label={isFr ? "Périodicité" : "Billing period"}>
            <button type="button" aria-pressed={!annual} onClick={() => setInterval("month")}>
              {isFr ? "Mensuel" : "Monthly"}
            </button>
            <button type="button" aria-pressed={annual} onClick={() => setInterval("year")}>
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
                {plan.featured && <span className="avq-pricing-recommended">{isFr ? "Recommandé" : "Recommended"}</span>}
                <span>{plan.tier}</span>
                <h3>{plan.title}</h3>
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
                  onClick={() => { if (plan.code !== "enterprise") writeSignupIntent({ plan: plan.code, interval, currency: "CAD", lang: locale, pack: null }); }}
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, marginTop: "auto" }}
                >
                  {plan.action} <ArrowRight size={16} />
                </Link>
              </article>
            ))}
          </div>
          <p style={{ marginTop: 16, fontSize: 13, color: "var(--muted)", textAlign: "center" }}>
            {isFr
              ? "Les abonnements déjà actifs conservent leur tarif acquis. Fichier individuel : 250 Mio. Les cibles cumulées de 10 Gio et 50 Gio ne sont pas encore activées."
              : "Existing active subscriptions keep their acquired price. Individual file limit: 250 MiB. The 10 GiB and 50 GiB cumulative targets are not yet active."}
          </p>
        </div>
      </section>

      <section className="section avq-comparison" aria-labelledby="pricing-comparison-title" style={{ paddingTop: 0, paddingBottom: 48 }}>
        <div className="page-shell">
          <h2 id="pricing-comparison-title">{isFr ? "Comparer les offres" : "Compare plans"}</h2>
          <div className="avq-comparison-scroll" tabIndex={0} role="region" aria-label={isFr ? "Comparaison des forfaits" : "Plan comparison"}>
            <table>
              <thead><tr><th scope="col">{isFr ? "Fonctionnalité" : "Feature"}</th><th scope="col">Base</th><th scope="col">Professional</th><th scope="col">Enterprise</th></tr></thead>
              <tbody>
                {[
                  [isFr ? "Modules au choix" : "Selectable modules", "≤ 2", isFr ? "Jusqu’à 5" : "Up to 5", isFr ? "Selon contrat" : "By contract"],
                  [isFr ? "Crédits IA / mois" : "AI credits / month", "6 500", "20 000", isFr ? "Sur mesure" : "Custom"],
                  [isFr ? "Utilisateurs inclus" : "Included users", "3", "10", isFr ? "Selon contrat" : "By contract"],
                  [isFr ? "Sites inclus" : "Included sites", "1", "3", isFr ? "Selon contrat" : "By contract"],
                  [isFr ? "Taille maximale par fichier" : "Maximum file size", isFr ? "250 Mio" : "250 MiB", isFr ? "250 Mio" : "250 MiB", isFr ? "250 Mio" : "250 MiB"],
                  [isFr ? "Cible de stockage (non activée)" : "Storage target (not active)", isFr ? "10 Gio" : "10 GiB", isFr ? "50 Gio" : "50 GiB", isFr ? "Selon contrat" : "By contract"],
                  [isFr ? "Essai" : "Trial", isFr ? "7 jours" : "7 days", isFr ? "7 jours" : "7 days", isFr ? "Selon contrat" : "By contract"],
                  ["Support", "Standard", isFr ? "Prioritaire" : "Priority", isFr ? "Dédié" : "Dedicated"],
                ].map(([label, base, pro, enterprise]) => <tr key={label}><th scope="row">{label}</th><td>{base}</td><td>{pro}</td><td>{enterprise}</td></tr>)}
              </tbody>
            </table>
          </div>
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
              ["Starter", "credits_6500", "6 500", formatCad(19.99, locale)],
              ["Growth", "credits_25000", "25 000", formatCad(69.99, locale)],
              ["Scale", "credits_65000", "65 000", formatCad(129.99, locale)],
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
            <Link className="text-link" href="/billing/customize">{isFr ? "Personnaliser mon abonnement" : "Customize my subscription"}</Link>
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
