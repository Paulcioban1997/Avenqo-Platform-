"use client";

import Link from "next/link";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowUpRight,
  Building2,
  CreditCard,
  Download,
  FileCheck2,
  Fingerprint,
  Globe2,
  Hand,
  HeadphonesIcon,
  Layers3,
  LockKeyhole,
  ScanLine,
  ShieldCheck,
} from "lucide-react";
import { useLocale, useTranslations } from "@/lib/i18n/locale-context";
import { trustCenterCopyForLocale } from "@/lib/i18n/trust-center-copy";

const icons = [Layers3, Hand, ScanLine, Fingerprint, ShieldCheck, LockKeyhole];
const principleIndexes = [1, 2, 4, 2];
const categoryIcons = [
  ShieldCheck,
  Building2,
  ScanLine,
  FileCheck2,
  CreditCard,
  Download,
  Globe2,
  HeadphonesIcon,
];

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
            <Link className="trust-text-link" href="/trust">
              {trust.center}
              <ArrowUpRight size={18} />
            </Link>
          </motion.div>
          <div className="trust-grid">
            {trust.cards.map(([title, text], index) => {
              const Icon = icons[index];
              return (
                <motion.article key={title} className="trust-card" {...reveal}>
                  <span className="trust-icon">
                    <Icon size={22} aria-hidden="true" />
                  </span>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </motion.article>
              );
            })}
          </div>
        </div>
      </section>
      <section className="section responsible-section" aria-labelledby="responsible-heading">
        <div className="page-shell">
          <motion.div className="section-heading" {...reveal}>
            <h2 id="responsible-heading">{trust.responsible}</h2>
          </motion.div>
          <div className="principle-grid">
            {trust.principles.map((title, index) => (
              <motion.article className="trust-card principle-card" key={title} {...reveal}>
                <h3>{title}</h3>
                <p>{trust.cards[principleIndexes[index]][1]}</p>
              </motion.article>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}

export function TrustCenterContent() {
  const { trust } = useTranslations();
  const { locale } = useLocale();
  const copy = trustCenterCopyForLocale(locale);

  return (
    <>
      <section className="section trust-page-intro">
        <div className="page-shell">
          <span className="section-kicker">{copy.kicker}</span>
          <h1>{trust.center}</h1>
          <p style={{ maxWidth: 780, color: "var(--muted)", marginTop: 12, lineHeight: 1.65 }}>
            {copy.subtitle}
          </p>
          <p
            role="note"
            style={{
              maxWidth: 820,
              marginTop: 18,
              padding: "12px 16px",
              borderRadius: 12,
              border: "1px solid var(--border)",
              background: "rgba(56, 189, 248, 0.06)",
              color: "var(--text-secondary)",
              fontSize: 13.5,
              lineHeight: 1.6,
            }}
          >
            {copy.disclosure}
          </p>
          <nav className="trust-page-links" aria-label={copy.kicker}>
            {copy.navLinks.map((item) => (
              <Link key={item.href} href={item.href}>
                {item.label}
              </Link>
            ))}
          </nav>
        </div>
      </section>

      <section className="section trust-practices" id="categories">
        <div className="page-shell">
          <div className="trust-grid">
            {copy.categories.map((cat, index) => {
              const Icon = categoryIcons[index] ?? ShieldCheck;
              return (
                <article key={cat.id} id={cat.id} className="trust-card">
                  <span className="trust-icon">
                    <Icon size={22} aria-hidden="true" />
                  </span>
                  <h3>{cat.title}</h3>
                  <p>{cat.summary}</p>
                  <Link className="trust-text-link" href={cat.href} style={{ marginTop: 14 }}>
                    {cat.ctaLabel}
                    <ArrowUpRight size={15} />
                  </Link>
                </article>
              );
            })}
          </div>
        </div>
      </section>

      <TrustSections />
    </>
  );
}

export function PrivacyContent() {
  const { trust } = useTranslations();
  const { locale } = useLocale();
  const copy = trustCenterCopyForLocale(locale);

  return (
    <section className="section trust-page-intro">
      <div className="page-shell privacy-shell">
        <span className="section-kicker">AVENQO • PMC Solutions AI Inc.</span>
        <h1>{trust.privacy}</h1>
        <p style={{ color: "var(--muted)", marginTop: 10, lineHeight: 1.65 }}>
          {copy.privacyIntro}
        </p>
        <div
          role="note"
          style={{
            marginTop: 18,
            padding: "14px 18px",
            borderRadius: 12,
            border: "1px solid var(--border)",
            background: "rgba(56, 189, 248, 0.06)",
            fontSize: 13.5,
            lineHeight: 1.6,
          }}
        >
          {copy.privacyNote}
        </div>
        <div className="privacy-sections" style={{ marginTop: 28 }}>
          {copy.privacySections.map((section) => (
            <article key={section.id} id={section.id}>
              <h2>{section.title}</h2>
              <p>{section.body}</p>
            </article>
          ))}
        </div>
        <nav className="trust-page-links">
          <Link href="/contact">{trust.contact}</Link>
          <Link href="/trust">{trust.center}</Link>
          <Link href="/terms">{copy.navLinks[1]?.label ?? "Terms"}</Link>
          <Link href="/">{copy.backHome}</Link>
        </nav>
      </div>
    </section>
  );
}
