import type { Metadata } from "next";
import Link from "next/link";
import { Header } from "@/components/header";
import { SiteFooter } from "@/components/site-footer";
import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";

export const metadata: Metadata = {
  title: "Conditions d'utilisation",
  description:
    "Conditions générales d'utilisation de la plateforme internationale Avenqo éditée par PMC Solutions AI Inc.",
  alternates: { canonical: "/terms" },
  openGraph: {
    title: "Conditions d'utilisation | Avenqo",
    description: "Conditions d'utilisation et cadre des abonnements Avenqo par PMC Solutions AI Inc.",
    url: "https://avenqo.ca/terms",
    images: ["/brand/avenqo-card.png"],
  },
};

export default function TermsPage() {
  const { base, professional, enterprise } = COMMERCIAL_PREVIEW;
  const fmtCad = (n: number) =>
    new Intl.NumberFormat("fr-CA", { style: "currency", currency: "CAD" }).format(n);
  const fmtInt = (n: number) => new Intl.NumberFormat("fr-CA").format(n);

  return (
    <main className="min-h-screen flex flex-col bg-background text-foreground">
      <Header />
      <section className="section" style={{ paddingTop: 140, paddingBottom: 80 }}>
        <div className="page-shell" style={{ maxWidth: 860, margin: "0 auto" }}>
          <span className="section-kicker">Cadre contractuel &amp; Abonnements</span>
          <h1 style={{ margin: "12px 0 10px", fontSize: "clamp(32px, 4vw, 44px)", fontWeight: 800 }}>
            Conditions d&apos;utilisation
          </h1>
          <p style={{ color: "var(--muted)", fontSize: 14, marginBottom: 32 }}>
            Dernière mise à jour : 1er janvier 2027 • Éditeur : PMC Solutions AI Inc. (Canada)
          </p>

          <div
            role="note"
            style={{
              padding: "14px 18px",
              borderRadius: 12,
              border: "1px solid var(--border)",
              background: "rgba(56, 189, 248, 0.08)",
              fontSize: 13.5,
              lineHeight: 1.6,
              marginBottom: 28,
            }}
          >
            <strong>Transparence contractuelle :</strong> Ce document résume le fonctionnement commercial
            actuel d&apos;AVENQO. Le texte final des contrats commerciaux fait l&apos;objet d&apos;une
            validation juridique professionnelle avant activation commerciale définitive.
          </div>

          <div style={{ color: "var(--foreground)", opacity: 0.92, fontSize: 15, lineHeight: 1.8, display: "flex", flexDirection: "column", gap: 24 }}>
            <p>
              Les présentes Conditions d&apos;utilisation régissent l&apos;accès et l&apos;utilisation de
              la plateforme logicielle <strong>Avenqo</strong>, développée et exploitée par{" "}
              <strong>PMC Solutions AI Inc.</strong>, destinée aux entreprises internationales.
            </p>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>1. Objet du service</h2>
              <p>
                Avenqo est une plateforme modulaire d&apos;analyse et de gestion d&apos;entreprise réunissant
                onze modules métiers sélectionnables selon le forfait souscrit, des connecteurs autorisés,
                la gestion documentaire et des assistants IA encadrés. Chaque entreprise dispose d&apos;un
                espace strictement séparé des autres clients.
              </p>
            </div>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>2. Comptes, accès et sécurité</h2>
              <p>
                L&apos;ouverture d&apos;un espace professionnel nécessite une adresse courriel vérifiée et
                un représentant autorisé. Les accès employés sont configurables par l&apos;entreprise et
                sans plafond commercial artificiel. Chaque organisation demeure responsable de la gestion
                de ses utilisateurs et de la confidentialité de ses identifiants.
              </p>
            </div>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>3. Essai gratuit de 7 jours et abonnements</h2>
              <ul style={{ listStyleType: "disc", paddingLeft: 24, marginTop: 8, display: "flex", flexDirection: "column", gap: 8 }}>
                <li>
                  <strong>Essai gratuit sans prélèvement automatique :</strong> Un moyen de paiement est
                  enregistré de façon sécurisée via Stripe à l&apos;inscription, sans aucun encaissement
                  immédiat. À la fin des 7 jours, aucun prélèvement n&apos;est déclenché sans la
                  confirmation explicite de l&apos;entreprise.
                </li>
                <li>
                  <strong>Base :</strong> {fmtCad(base.monthly)} / mois ou {fmtCad(base.annual)} / an avant
                  taxes ({base.modules} modules sur 11, {fmtInt(base.monthlyCredits)} crédits IA mensuels).
                </li>
                <li>
                  <strong>Professional :</strong> {fmtCad(professional.monthly)} / mois ou{" "}
                  {fmtCad(professional.annual)} / an avant taxes ({professional.modules} modules sur 11,{" "}
                  {fmtInt(professional.monthlyCredits)} crédits IA mensuels).
                </li>
                <li>
                  <strong>Enterprise :</strong> {fmtCad(enterprise.monthly)} / mois ou{" "}
                  {fmtCad(enterprise.annual)} / an avant taxes ({enterprise.modules} modules sur 11,{" "}
                  {fmtInt(enterprise.monthlyCredits)} crédits IA mensuels). Extensions de capacité
                  personnalisées disponibles sur devis.
                </li>
                <li>
                  <strong>Crédits mensuels et abonnements annuels :</strong> Les crédits IA inclus sont
                  distribués chaque mois, y compris pour les abonnements annuels, et mutualisés au sein
                  de l&apos;entreprise. Les opérations courantes sans IA facturable ne consomment pas de
                  crédits IA.
                </li>
                <li>
                  <strong>Droits acquis des clients existants :</strong> Les entreprises déjà abonnées
                  conservent intégralement leur tarif contractuel, leurs crédits prépayés et leurs droits
                  acquis.
                </li>
              </ul>
            </div>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>4. Propriété et exportation des données</h2>
              <p>
                Chaque client conserve la pleine propriété de ses données, documents et enregistrements.
                Les fonctions d&apos;exportation restent disponibles avant toute résiliation ou fermeture
                de compte. PMC Solutions AI Inc. n&apos;utilise pas les données métier des clients pour
                entraîner des modèles d&apos;IA publics.
              </p>
            </div>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>5. Résiliation et réactivation</h2>
              <p>
                Le renouvellement automatique peut être désactivé à tout moment depuis les paramètres de
                facturation. L&apos;accès reste maintenu jusqu&apos;à la fin de la période payée, avec
                possibilité de réactivation avant expiration. Les paiements déjà encaissés sont traités
                selon les conditions applicables et les lois de protection locales.
              </p>
            </div>

            <div>
              <h2 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 8 }}>6. Droit applicable et juridiction</h2>
              <p>
                Sous réserve des dispositions impératives applicables dans le pays d&apos;établissement du
                client, les présentes conditions sont régies par les lois de la province de Québec et les
                lois fédérales du Canada. Pour toute question contractuelle :{" "}
                <a href="mailto:info@avenqo.ca" style={{ color: "var(--blue)", textDecoration: "underline" }}>
                  info@avenqo.ca
                </a>.
              </p>
            </div>

            <div style={{ paddingTop: 16, display: "flex", gap: 12, flexWrap: "wrap" }}>
              <Link href="/trust" className="button button-secondary">Centre de confiance</Link>
              <Link href="/privacy" className="button button-secondary">Confidentialité</Link>
              <Link href="/contact" className="button button-secondary">Nous contacter</Link>
            </div>
          </div>
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}
