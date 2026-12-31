"use client";

import Image from "next/image";
import Link from "next/link";
import { motion } from "framer-motion";
import {
  ArrowRight, BarChart3, Bot, Building2, Check,
  CircleDollarSign, Factory, FileScan, FolderKanban, Megaphone, CalendarDays, Users,
  Mic2, Package, Play, ReceiptText, ShieldCheck, ShoppingBag,
  Sparkles, Workflow, Zap,
} from "lucide-react";
import { DashboardPreview } from "@/components/dashboard-preview";
import { Header } from "@/components/header";
import { AvenqoLiveExperience } from "@/components/live-experience/avenqo-live-experience";
import { SiteFooter } from "@/components/site-footer";
import { TrustSections } from "@/components/trust-sections";
import { AvenqoBusinessAdvisor } from "@/components/landing/avenqo-business-advisor";
import { useLocale, useTranslations } from "@/lib/i18n/locale-context";
import { useState } from "react";
import { COMMERCIAL_MODULE_KEYS } from "@/lib/i18n/commercial-module-names";
import { localizeModuleName, localizeModuleDescription } from "@/lib/i18n/status-labels";
import { COMMERCIAL_PREVIEW, formatBillingCad } from "@/lib/commercial-preview";
import { CommercialBillingPeriod } from "@/components/commercial-billing-period";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { commercialPlanCopy } from "@/lib/commercial-plan-copy";
import { PlanComparison } from "@/components/plan-comparison";
import { billingCountry, countryForLocale, formatLocalPrice, type MasterPlanCode } from "@/lib/master-local-prices";
import { useLocalPlanQuote } from "@/lib/use-local-plan-quote";
import { localPriceUnavailable } from "@/lib/i18n/local-price-status";

// Names and ordering come from the commercial catalog; details are keyed by stable IDs.
const moduleDetails = {
  retail: { icon: ShoppingBag, fr: ["Ventes, commandes et stocks", "Transactions et reçus des sources connectées", "Boutique : suivre les commandes ; restaurant : surveiller les ventes."], en: ["Sales, orders and inventory", "Transactions and receipts from connected sources", "Shop: follow orders; restaurant: monitor sales."] },
  crm: { icon: CalendarDays, fr: ["Fiches clients et suivi commercial", "Rendez-vous, disponibilités et annulations", "Salon : planifier les prestations ; garage : organiser les interventions."], en: ["Customer records and follow-ups", "Appointments, availability and cancellations", "Salon: schedule services; garage: organize repairs."] },
  accounting: { icon: ReceiptText, fr: ["Revenus, dépenses et factures à payer", "Rapports financiers et exports autorisés", "Garage : suivre les charges ; cabinet : préparer les rapports."], en: ["Revenue, expenses and unpaid invoices", "Financial reports and authorized exports", "Garage: track expenses; office: prepare reports."] },
  marketing: { icon: Megaphone, fr: ["Suivi des campagnes Google et Meta connectées", "Analyse des résultats publicitaires", "Restaurant : suivre une promotion ; boutique : comparer les campagnes."], en: ["Track connected Google and Meta campaigns", "Advertising performance analysis", "Restaurant: track a promotion; shop: compare campaigns."] },
  ocr: { icon: FileScan, fr: ["Importer et consulter des documents", "Extraire des informations et exporter les résultats", "Construction : retrouver les pièces ; commerce : traiter des justificatifs."], en: ["Import and view documents", "Extract information and export results", "Construction: find records; retailer: process receipts."] },
  hr: { icon: Users, fr: ["Dossiers employés et compétences", "Demandes de congés et évaluations", "Commerce : organiser les congés ; garage : suivre les compétences."], en: ["Employee records and skills", "Leave requests and reviews", "Retail: organize leave; garage: track skills."] },
  voice: { icon: Mic2, fr: ["Accueil téléphonique après configuration", "Assistance vocale selon les droits accordés", "Salon : orienter les clients ; services : répondre aux appels."], en: ["Phone reception once configured", "Voice assistance within granted permissions", "Salon: guide customers; services: answer calls."] },
  procurement: { icon: Package, fr: ["Fournisseurs et bons de commande", "Réceptions de marchandises et suivi", "Distribution : automatiser le réapprovisionnement."], en: ["Suppliers and purchase orders", "Goods receipts and tracking", "Distribution: streamline replenishment."] },
  projects: { icon: FolderKanban, fr: ["Projets, tâches et budgets", "Feuilles de temps et coûts réels", "Services : suivre la rentabilité par mandat."], en: ["Projects, tasks and budgets", "Timesheets and actual costs", "Services: track engagement profitability."] },
  manufacturing: { icon: Factory, fr: ["Nomenclatures (BOM) et ordres", "Contrôle qualité humain obligatoire", "Usine : assurer la traçabilité des lots."], en: ["Bills of material and work orders", "Mandatory human quality gates", "Plant: ensure batch traceability."] },
  trading: { icon: BarChart3, fr: ["Cours et graphiques des marchés crypto disponibles", "Listes de suivi et données publiques", "Entreprise : suivre un marché ; analyste : comparer les variations."], en: ["Available crypto market prices and charts", "Watchlists and public data", "Business: monitor a market; analyst: compare price movements."] },
} as const;

const usecaseIcons = [Building2, CircleDollarSign, ShoppingBag, Workflow];

const fadeUp = {
  initial: { opacity: 0, y: 24 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, margin: "-80px" },
  transition: { duration: 0.6, ease: "easeOut" as const },
};

export function LandingPage() {
  const t = useTranslations();
  const { locale, billingCountryCode } = useLocale();
  const country = billingCountry(billingCountryCode || "") ?? countryForLocale(locale) ?? billingCountry("CA")!;
  const { quote, pending } = useLocalPlanQuote(country.code === "CA" ? null : country.code);
  const localAvailable = country.code === "CA" || Boolean(quote);
  const unavailable = localPriceUnavailable(locale);
  const isEn = !locale.startsWith("fr");
  const [annual, setAnnual] = useState(false);
  const copy = commercialPlanCopy(locale);
  const billing = commercialBillingCopy(locale);
  const usecaseEntries = [t.usecases.direction, t.usecases.finance, t.usecases.commerce, t.usecases.operations];
  const resolvePrice = (code: MasterPlanCode, cad: number): string => {
    const val = quote?.plans[code]?.[annual ? "annual" : "monthly"];
    return country.code === "CA"
      ? formatBillingCad(cad, locale)
      : val != null
        ? formatLocalPrice(val, country.currency, locale)
        : pending
          ? "…"
          : unavailable;
  };
  const taxNote = billing.beforeTax.replace("CAD", country.currency);

  const planTiers = [
    {
      tier: "Base",
      price: resolvePrice("base", annual ? COMMERCIAL_PREVIEW.base.annual : COMMERCIAL_PREVIEW.base.monthly),
      conversionNote: taxNote,
      period: `/ ${annual ? billing.year : billing.month}`,
      action: billing.trial,
      href: `/signup?plan=base&interval=${annual ? "year" : "month"}&country=${encodeURIComponent(country.code)}&currency=${encodeURIComponent(country.currency)}&lang=${encodeURIComponent(locale)}`,
      featured: false,
    },
    {
      tier: "Professional",
      price: resolvePrice("professional", annual ? COMMERCIAL_PREVIEW.professional.annual : COMMERCIAL_PREVIEW.professional.monthly),
      conversionNote: taxNote,
      period: `/ ${annual ? billing.year : billing.month}`,
      action: billing.trial,
      href: `/signup?plan=professional&interval=${annual ? "year" : "month"}&country=${encodeURIComponent(country.code)}&currency=${encodeURIComponent(country.currency)}&lang=${encodeURIComponent(locale)}`,
      featured: true,
    },
    {
      tier: "Enterprise",
      price: resolvePrice("enterprise", annual ? COMMERCIAL_PREVIEW.enterprise.annual : COMMERCIAL_PREVIEW.enterprise.monthly),
      conversionNote: taxNote,
      period: `/ ${annual ? billing.year : billing.month}`,
      action: billing.trial,
      href: `/signup?plan=enterprise&interval=${annual ? "year" : "month"}&country=${encodeURIComponent(country.code)}&currency=${encodeURIComponent(country.currency)}&lang=${encodeURIComponent(locale)}`,
      featured: false,
    },
  ];

  return (
    <main>
      <Header />
      <section className="hero" id="accueil">
        <div className="hero-grid page-shell">
          <motion.div className="hero-copy" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, ease: "easeOut" }}>
            <div className="eyebrow"><span /> {t.hero.eyebrow}</div>
            <h1>{t.hero.titleLine1}<br /><span>{t.hero.titleLine2}</span></h1>
            <p>{t.hero.subtitle}</p>
            <div className="hero-actions">
              <Link className="button button-primary" href="/signup">{t.common.tryFree} <ArrowRight size={17} /></Link>
              <Link className="button button-secondary" href="#demonstration"><Play size={16} /> {t.common.watchDemo}</Link>
            </div>
            <div className="hero-proof"><span><Check size={14} /> {t.common.guidedSetup}</span><span><ShieldCheck size={14} /> {t.common.isolatedData}</span></div>
          </motion.div>
          <motion.div className="hero-product" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.12, ease: "easeOut" }}>
            <DashboardPreview />
          </motion.div>
        </div>
        <div className="trust-strip page-shell"><span>{t.hero.trustLabel}</span><strong>{t.hero.trustSell}</strong><i /><strong>{t.hero.trustUnderstand}</strong><i /><strong>{t.hero.trustAutomate}</strong><i /><strong>{t.hero.trustDecide}</strong></div>
      </section>

      <section className="section feature-section" id="fonctionnalites">
        <div className="page-shell">
          <motion.div className="section-heading center" {...fadeUp}><span className="section-kicker">{t.features.kicker}</span><h2>{t.features.title}</h2><p>{t.features.subtitle}</p></motion.div>
          <div className="feature-grid">
            <motion.article className="feature-large assistant-feature" id="assistant-demo" {...fadeUp}>
              <div className="feature-label"><Bot size={18} /> {t.features.assistantLabel}</div><h3>{t.features.assistantTitle}</h3><p>{t.features.assistantText}</p>
              <div className="chat-demo"><div className="question">{t.features.demoQuestion}</div><div className="answer"><span><Sparkles size={15} /></span><p>{t.features.demoAnswer}</p></div><div className="chat-actions"><Link href="/signup">{t.features.demoAction1}</Link><Link href="#demonstration">{isEn ? "View the analysis" : "Voir l'analyse"}</Link></div></div>
            </motion.article>
            <motion.article className="feature-small dark-feature" {...fadeUp} whileHover={{ y: -4 }}><Zap size={24} /><h3>{t.features.actionsTitle}</h3><p>{t.features.actionsText}</p><div className="action-line"><span>{t.features.actionsPriority}</span><strong>{t.features.actionsLine}</strong><ArrowRight size={17} /></div></motion.article>
            <motion.article className="feature-small" id="securite" {...fadeUp} whileHover={{ y: -4 }}><ShieldCheck size={24} /><h3>{t.features.securityTitle}</h3><p>{t.features.securityText}</p><div className="security-list"><span><Check /> {t.features.securityItem1}</span><span><Check /> {t.features.securityItem2}</span><span><Check /> {t.features.securityItem3}</span></div></motion.article>
          </div>
        </div>
      </section>

      <AvenqoLiveExperience />

      <TrustSections />

      <section className="section modules-section" id="modules">
        <div className="page-shell">
          <motion.div className="section-heading split" {...fadeUp}><div><span className="section-kicker">{t.modulesSection.kicker}</span><h2>{t.modulesSection.title}</h2></div><p>{t.modulesSection.subtitle}</p></motion.div>
          <div className="module-grid">
            {COMMERCIAL_MODULE_KEYS.map((key, index) => {
              const detail = moduleDetails[key as keyof typeof moduleDetails];
              const Icon = detail?.icon ?? ShoppingBag;
              const features = detail?.[isEn ? "en" : "fr"];
              const title = localizeModuleName(key, locale);
              const summary = localizeModuleDescription(key, locale);
              return (
                <motion.article
                  className="module-card"
                  key={key}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, margin: "-60px" }}
                  transition={{ duration: 0.5, delay: (index % 3) * 0.08, ease: "easeOut" }}
                  whileHover={{ y: -6 }}
                >
                  <div className="module-icon"><Icon size={21} /></div><h3>{title}</h3><p>{summary}</p>
                  {features && <details style={{ marginTop: 14 }}>
                    <summary style={{ cursor: "pointer", color: "var(--blue)", fontSize: 13, fontWeight: 700 }}>{isEn ? "Explore features" : "Découvrir les fonctionnalités"}</summary>
                    <ul style={{ paddingInlineStart: 18, fontSize: 13, lineHeight: 1.6 }}>
                      {features.slice(0, 2).map(feature => <li key={feature}>{feature}</li>)}
                    </ul>
                    <p>{features[2]}</p>
                  </details>}
                </motion.article>
              );
            })}
          </div>
        </div>
      </section>

      <section className="section steps-section" id="fonctionnement">
        <div className="page-shell">
          <motion.div className="section-heading center light" {...fadeUp}><span className="section-kicker">{t.steps.kicker}</span><h2>{t.steps.title}</h2></motion.div>
          <div className="steps-grid">
            {t.steps.items.map(({ number, title, text }, index) => (
              <motion.article key={number} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.5, delay: index * 0.08, ease: "easeOut" }}>
                <span>{number}</span><h3>{title}</h3><p>{text}</p>
              </motion.article>
            ))}
          </div>
          <div className="steps-cta"><span>{t.steps.ctaLabel}</span><Link href="/signup">{t.steps.ctaButton} <ArrowRight size={16} /></Link></div>
        </div>
      </section>

      <section className="section usecases-section" id="entreprise">
        <div className="page-shell usecases-grid">
          <motion.div className="usecases-copy" {...fadeUp}>
            <span className="section-kicker">{t.usecases.kicker}</span><h2>{t.usecases.title}</h2><p>{t.usecases.subtitle}</p>
            <div className="usecase-tabs">
              {usecaseEntries.map(({ title, text }, index) => {
                const Icon = usecaseIcons[index];
                return (
                  <article key={title}>
                    <Icon /><div><strong>{title}</strong><span>{text}</span></div>
                  </article>
                );
              })}
            </div>
          </motion.div>
          <motion.div className="brand-card-wrap" initial={{ opacity: 0, scale: 0.97 }} whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }} transition={{ duration: 0.6, ease: "easeOut" }}>
            <Image src="/brand/avenqo-card.png" alt={t.hero.titleLine1} width={1536} height={864} />
          </motion.div>
        </div>
      </section>

      <section className="section why-section">
        <div className="page-shell">
          <motion.div className="section-heading center" {...fadeUp}><span className="section-kicker">{t.why.kicker}</span><h2>{t.why.title}</h2></motion.div>
          <div className="why-grid">
            {t.why.items.map(({ number, title, text }, index) => (
              <motion.article key={number} initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.5, delay: index * 0.08, ease: "easeOut" }}>
                <span>{number}</span><h3>{title}</h3><p>{text}</p>
              </motion.article>
            ))}
          </div>
        </div>
      </section>

      <section className="section pricing-section" id="tarifs">
        <div className="page-shell">
          <motion.div className="section-heading center" {...fadeUp}><span className="section-kicker">{t.pricing.kicker}</span><h2>{t.pricing.title}</h2><p>{t.pricing.subtitle}</p></motion.div>
          <CommercialBillingPeriod locale={locale} interval={annual ? "year" : "month"} onChange={value => setAnnual(value === "year")} />
          <div className="pricing-grid">
            {planTiers.map((meta, index) => {
              const plan = copy[index];
              return (
                <PriceCard
                  key={meta.tier}
                  tier={meta.tier}
                  title={plan.title}
                  price={meta.price}
                  conversionNote={meta.conversionNote}
                  period={meta.period}
                  moduleCount={plan.moduleCount}
                  moduleSubtitle={plan.moduleSubtitle}
                  items={plan.items}
                  action={meta.action}
                  href={meta.href}
                  popularLabel={t.pricing.popular}
                  featured={meta.featured}
                />
              );
            })}
          </div>

          <PlanComparison locale={locale} interval={annual ? "year" : "month"} country={country.code} currency={country.currency} canSignup={localAvailable} />
          <div style={{ textAlign: "center", marginTop: 32, fontSize: "0.9rem", color: "var(--muted)" }}>
            <p>
              {isEn
                ? "✨ Choose a plan and create your Avenqo workspace. AI credits are included according to the selected plan."
                : "✨ Choisissez une offre et créez votre espace Avenqo. Les crédits IA dépendent de l'offre choisie."}
            </p>
          </div>
        </div>
      </section>

      <section className="section faq-section" id="faq">
        <div className="page-shell faq-grid">
          <motion.div {...fadeUp}><span className="section-kicker">{t.faq.kicker}</span><h2>{t.faq.title}</h2><p>{t.faq.subtitle}</p><Link href="/contact" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>{isEn ? "Contact our specialists" : "Parler à un conseiller"} <ArrowRight size={15} /></Link></motion.div>
          <motion.div className="faq-list" {...fadeUp}>
            {t.faq.items.map(({ question, answer }) => <details key={question}><summary>{question}<span>+</span></summary><p>{answer}</p></details>)}
          </motion.div>
        </div>
      </section>

      <section className="final-cta" id="contact">
        <div className="page-shell final-cta-inner">
          <div><span>{t.finalCta.label}</span><h2>{t.finalCta.title}</h2></div>
          <div><Link className="button white-button" href="/signup">{t.finalCta.tryFree} <ArrowRight size={17} /></Link><Link className="text-link" href="/contact">{t.finalCta.scheduleDemo}</Link></div>
        </div>
      </section>

      <SiteFooter />
      <AvenqoBusinessAdvisor />
    </main>
  );
}
function PriceCard({
  tier,
  title,
  price,
  conversionNote,
  period,
  moduleCount,
  moduleSubtitle,
  items,
  action,
  href,
  popularLabel,
  featured = false,
}: {
  tier: string;
  title: string;
  price: string;
  conversionNote?: string;
  period: string;
  moduleCount: string;
  moduleSubtitle: string;
  items: string[];
  action: string;
  href: string;
  popularLabel: string;
  featured?: boolean;
}) {
  return (
    <motion.article
      className={`price-card ${featured ? "featured-price" : ""}`}
      initial={{ opacity: 0, y: 20 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.5, ease: "easeOut" }}
      whileHover={{ y: -4 }}
    >
      {featured && <div className="popular">{popularLabel}</div>}
      <span>{tier}</span>
      <h3>{title}</h3>
      <div style={{ margin: "14px 0 2px" }}>
        <span style={{ fontSize: 34, fontWeight: 800, color: "var(--foreground)" }}>{price}</span>
        <span style={{ fontSize: 14, color: "var(--muted)", marginLeft: 6 }}>{period}</span>
      </div>
      {conversionNote && (
        <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 8, fontStyle: "italic" }}>
          {conversionNote}
        </div>
      )}
      <div style={{borderTop:"1px solid var(--border)", paddingTop:16, marginTop:12}}><strong style={{fontSize:22}}>{moduleCount}</strong><p style={{color:"var(--muted)"}}>{moduleSubtitle}</p></div>
      <ul>
        {items.map((item) => (
          <li key={item}>
            <Check size={16} /> {item}
          </li>
        ))}
      </ul>
      <Link href={href} className={featured ? "button button-primary" : "button"} style={{ display: "block", textAlign: "center", marginTop: "auto" }}>
        {action}
      </Link>
    </motion.article>
  );
}

