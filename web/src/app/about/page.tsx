"use client";

import Link from "next/link";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { useLocale } from "@/lib/i18n/locale-context";
import { Globe2, ShieldCheck, Sparkles, Building2 } from "lucide-react";

function institutionalUrl(value?: string): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export default function AboutPage() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const companySite = institutionalUrl(process.env.NEXT_PUBLIC_PMC_INSTITUTIONAL_URL);
  const values = [
    { icon: Sparkles, title: fr ? "La technologie au service des entreprises" : "Technology for businesses", text: fr ? "Rendre l’intelligence artificielle accessible, simplifier les opérations quotidiennes et automatiser les tâches répétitives." : "Make artificial intelligence accessible, simplify daily operations and automate repetitive tasks." },
    { icon: Building2, title: fr ? "Une plateforme adaptée à votre métier" : "A platform tailored to your business", text: fr ? "Accompagner la transformation numérique des entreprises de différents secteurs, selon leurs activités et leurs besoins." : "Support digital transformation across industries, based on each business’s activities and needs." },
    { icon: ShieldCheck, title: fr ? "Sécurité et confidentialité" : "Security and privacy", text: fr ? "Placer la protection des données et la maîtrise des accès au cœur du développement." : "Put data protection and access control at the heart of development." },
    { icon: Globe2, title: fr ? "Une vision internationale" : "An international vision", text: fr ? "Développer des solutions accessibles dans différents marchés et langues, avec une démarche d’innovation continue." : "Develop solutions for different markets and languages through continuous innovation." },
  ];
  return (
    <main className="min-h-screen flex flex-col">
      <Header />
      <section className="section" style={{ paddingTop: 144 }}>
        <div className="page-shell">
          <div className="section-heading center">
            <span className="section-kicker">PMC Solutions AI Inc. — Canada</span>
            <h1>{fr ? "À propos d’AVENQO" : "About AVENQO"}</h1>
            <p>{fr ? "AVENQO est une plateforme intelligente de gestion d’entreprise développée par PMC Solutions AI Inc., entreprise technologique canadienne." : "AVENQO is an intelligent business management platform developed by PMC Solutions AI Inc., a Canadian technology company."}</p>
          </div>
          <div className="module-grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(min(100%,280px),1fr))" }}>
            {values.map(({ icon: Icon, title, text }) => <article className="module-card" key={title}><div className="module-icon"><Icon size={24} /></div><h2>{title}</h2><p>{text}</p></article>)}
          </div>
          <div style={{ textAlign: "center", marginTop: 40 }}>
            {companySite ? <a href={companySite} className="button button-secondary">{fr ? "Site institutionnel" : "Corporate website"}</a> : <p>{fr ? "Site institutionnel — prochainement" : "Corporate website — coming soon"}</p>}
            <Link href="/contact" className="button button-primary" style={{ marginInlineStart: 8 }}>{fr ? "Contact" : "Contact us"}</Link>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
