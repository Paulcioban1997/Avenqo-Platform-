"use client";

import Link from "next/link";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowUpRight, Fingerprint, Hand, Layers3, LockKeyhole, ScanLine, ShieldCheck } from "lucide-react";
import { useTranslations } from "@/lib/i18n/locale-context";

const icons = [Layers3, Hand, ScanLine, Fingerprint, ShieldCheck, LockKeyhole];
const principleIndexes = [1, 2, 4, 2];

export function TrustSections() {
  const { trust } = useTranslations();
  const reducedMotion = useReducedMotion();
  const reveal = {
    initial: { opacity: 0, y: reducedMotion ? 0 : 12 },
    whileInView: { opacity: 1, y: 0 },
    viewport: { once: true },
    transition: { duration: reducedMotion ? 0 : 0.35 },
  };

  return (
    <>
      <section className="section trust-section" id="trust" aria-labelledby="trust-heading">
        <div className="page-shell">
          <motion.div className="section-heading trust-heading" {...reveal}>
            <h2 id="trust-heading">{trust.heading}</h2>
            <Link className="trust-text-link" href="/trust">{trust.center}<ArrowUpRight size={18} /></Link>
          </motion.div>
          <div className="trust-grid">
            {trust.cards.map(([title, text], index) => {
              const Icon = icons[index];
              return (
                <motion.article key={title} className="trust-card" {...reveal}>
                  <span className="trust-icon"><Icon size={22} aria-hidden="true" /></span>
                  <h3>{title}</h3><p>{text}</p>
                </motion.article>
              );
            })}
          </div>
        </div>
      </section>
      <section className="section responsible-section" aria-labelledby="responsible-heading">
        <div className="page-shell">
          <motion.div className="section-heading" {...reveal}><h2 id="responsible-heading">{trust.responsible}</h2></motion.div>
          <div className="principle-grid">
            {trust.principles.map((title, index) => (
              <motion.article className="trust-card principle-card" key={title} {...reveal}>
                <span className="principle-number" aria-hidden="true">0{index + 1}</span>
                <h3>{title}</h3><p>{trust.cards[principleIndexes[index]][1]}</p>
              </motion.article>
            ))}
          </div>
          <motion.aside className="research-note" {...reveal}>
            <div><h3>{trust.research[0]}</h3><p>{trust.research[1]}</p></div>
            <a className="trust-text-link" href="https://lawzero.org/" target="_blank" rel="noopener noreferrer">LawZero<ArrowUpRight size={16} /></a>
            <p className="research-disclosure">{trust.research[2]}</p>
          </motion.aside>
        </div>
      </section>
    </>
  );
}

export function TrustCenterContent() {
  const { trust } = useTranslations();
  const sections = [
    {
      title: "1. Politique de confidentialité (Loi 25 Québec, LPRPDE / PIPEDA & RGPD)",
      body: "AVENQO applique des principes de minimisation, de finalité déterminée et de transparence alignés sur la Loi 25 du Québec, la LPRPDE fédérale canadienne et, selon les marchés, le RGPD. Ce document décrit nos pratiques techniques réelles et doit faire l'objet d'une validation juridique finale avant commercialisation définitive.",
      href: "/privacy",
    },
    {
      title: "2. Conditions d'utilisation et règles commerciales",
      body: "Essai gratuit de 7 jours sans prélèvement automatique sans confirmation explicite. Comptes employés illimités commercialement. Conservation des droits acquis pour les clients historiques.",
      href: "/terms",
    },
    {
      title: "3. Sécurité des données et isolation multi-tenant",
      body: "Chiffrement TLS en transit, chiffrement au repos (base PostgreSQL, stockage objet S3 et sauvegardes), hachage Argon2 des mots de passe, authentification multifacteur (MFA), RBAC strict côté serveur et isolation PostgreSQL FORCE ROW LEVEL SECURITY sur 156+ tables. Aucun numéro complet de carte bancaire ni CVC n'est stocké par AVENQO (délégués à Stripe).",
      href: "/security",
    },
    {
      title: "4. Contrats et signatures électroniques OTP",
      body: "Quatre accords professionnels : MUTUAL_NDA, SAAS_SUBSCRIPTION (MSA), DATA_PROCESSING_ADDENDUM (DPA) et PRIVATE_LICENSE. Vérification par code OTP à usage unique, consentement explicite, horodatage UTC, empreinte SHA-256, PDF archivé et piste d'audit.",
      href: "/settings/contracts",
    },
    {
      title: "5. Gestion des consentements",
      body: "Consentements transactionnels strictement séparés des communications promotionnelles facultatives. Consentement explicite obligatoire avant toute activation payante post-essai ou signature contractuelle.",
      href: "/settings",
    },
    {
      title: "6. Sous-traitants, fournisseurs IA et transferts internationaux",
      body: "Hébergement applicatif et base : Railway / Render (Amérique du Nord). Paiements : Stripe (PCI-DSS niveau 1). Courriels : Resend (TLS/DKIM/DMARC). Fournisseurs IA autorisés (API entreprise, zéro entraînement par défaut selon conditions API — à vérifier contractuellement et documenter par EFVP) : OpenAI, Anthropic, Google Gemini et xAI. Aucune certification externe d'audit de sécurité non obtenue n'est revendiquée à ce jour.",
      href: "/security",
    },
    {
      title: "7. Exportation des données",
      body: "Chaque entreprise autorisée peut exporter ses documents, fichiers et enregistrements structurés depuis Documents & Données avant toute fermeture ou résiliation.",
      href: "/data",
    },
    {
      title: "8. Conservation et suppression des données",
      body: "Aucune donnée n'est supprimée à l'expiration de l'essai gratuit. Les suppressions sur demande sont auditées, révoquent sessions et connecteurs, et respectent les obligations légales de conservation fiscale et les cycles d'expiration des sauvegardes chiffrées.",
      href: "/settings",
    },
    {
      title: "9. Demandes d'accès et de rectification",
      body: "Toute demande d'accès, de rectification ou de portabilité est traitée via notre équipe de confidentialité : info@avenqo.ca (et via le formulaire de contact sécurisé).",
      href: "/contact",
    },
    {
      title: "10. Gestion des incidents de confidentialité",
      body: "Journalisation sécurisée des accès administratifs, rotation des secrets et procédure de registre des incidents de confidentialité conforme aux principes de notification de la Loi 25.",
      href: "/contact",
    },
  ];
  return (
    <>
      <section className="section trust-page-intro"><div className="page-shell">
        <span className="section-kicker">AVENQO Trust &amp; Privacy Center</span>
        <h1>{trust.center}</h1>
        <p style={{ maxWidth: 760, color: "var(--muted)", marginTop: 12 }}>
          Centre de confiance, de sécurité et de confidentialité de PMC Solutions AI Inc.
          Transparence factuelle sur nos contrôles techniques, sans revendication de certification externe non obtenue.
        </p>
        <nav className="trust-page-links">
          <Link href="/privacy">{trust.privacy}</Link>
          <Link href="/terms">Conditions</Link>
          <Link href="/security">Sécurité</Link>
          <Link href="/settings/contracts">Contrats</Link>
          <Link href="/data">Exporter</Link>
          <Link href="/contact">{trust.contact}</Link>
        </nav>
      </div></section>
      <section className="section trust-practices"><div className="page-shell">
        <div className="trust-grid">
          {sections.map((s) => (
            <article key={s.title} className="trust-card">
              <h3>{s.title}</h3>
              <p>{s.body}</p>
              <Link className="trust-text-link" href={s.href} style={{ marginTop: 10 }}>
                Consulter<ArrowUpRight size={15} />
              </Link>
            </article>
          ))}
        </div>
      </div></section>
      <TrustSections />
    </>
  );
}

export function PrivacyContent() {
  const { trust } = useTranslations();
  return <section className="section trust-page-intro"><div className="page-shell privacy-shell">
    <span className="section-kicker">Avenqo</span><h1>{trust.privacy}</h1>
    <div className="privacy-sections">{trust.data.map(([title, text]) => <article key={title}><h2>{title}</h2><p>{text}</p></article>)}</div>
    <nav className="trust-page-links"><Link href="/contact">{trust.contact}</Link><Link href="/trust">{trust.center}</Link></nav>
  </div></section>;
}