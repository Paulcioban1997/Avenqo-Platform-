"use client";

import { useState, useEffect, FormEvent } from "react";
import Link from "next/link";
import { Header } from "@/components/header";
import { useLocale } from "@/lib/i18n/locale-context";
import { commercialBillingCopy } from "@/lib/i18n/commercial-billing-copy.generated";
import { responseCommitmentForLocale } from "@/lib/i18n/trust-center-copy";
import { COMMERCIAL_PREVIEW, formatBillingCad } from "@/lib/commercial-preview";
import { SiteFooter } from "@/components/site-footer";
import { Mail, Phone, MapPin, CheckCircle2, AlertCircle, ArrowRight, LoaderCircle, Sparkles, Clock, ShieldCheck } from "lucide-react";

export default function ContactPage() {
  const { locale } = useLocale();
  const isEn = !locale.startsWith("fr");
  const contactEmail = "info@avenqo.ca";
  const headquarters = "Montréal, QC, Canada";
  const billing = commercialBillingCopy(locale);
  const [enterprisePeriod, setEnterprisePeriod] = useState<"month" | "year" | null>(null);

  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState("");

  const [formData, setFormData] = useState({
    name: "",
    email: "",
    company: "",
    phone: "",
    need: "demo",
    message: "",
  });

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("plan") !== "enterprise") return;
    setEnterprisePeriod(params.get("interval") === "year" ? "year" : "month");
    setFormData(prev => ({ ...prev, need: "enterprise" }));
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");

    try {
      const response = await fetch("/api/contact", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...formData, billingPeriod: formData.need === "enterprise" ? enterprisePeriod : null }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || (isEn ? "Failed to send message." : "Impossible d'envoyer le message."));
      }

      setSuccess(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : (isEn ? "An unexpected error occurred." : "Une erreur est survenue."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="min-h-screen flex flex-col bg-background text-foreground">
      <Header />

      <section className="section page-shell" style={{ paddingTop: 140, paddingBottom: 80, maxWidth: 1100, margin: "0 auto" }}>
        <div style={{ textAlign: "center", maxWidth: 720, margin: "0 auto 50px" }}>
          <span className="section-kicker">
            {isEn ? "Contact & Live Demonstration" : "Contact & Démonstration"}
          </span>
          <h1 style={{ fontSize: "clamp(32px, 4vw, 50px)", fontWeight: 800, letterSpacing: "-0.02em", margin: "14px 0" }}>
            {isEn ? "Let's discuss your enterprise needs." : "Parlons de votre entreprise."}
          </h1>
          <p style={{ fontSize: "clamp(16px, 1.8vw, 18px)", color: "var(--muted)", lineHeight: 1.6 }}>
            {isEn
              ? "Schedule a dedicated demonstration or speak with our solutions architect to build your custom business intelligence suite."
              : "Planifiez une démonstration sur mesure ou échangez avec notre équipe pour configurer la suite d'intelligence adaptée à vos opérations."}
          </p>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 40, alignItems: "start" }}>
          {/* Left Column: Direct Info & Value Props */}
          <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
            <div
              style={{
                background: "var(--card-bg, rgba(255,255,255,0.03))",
                border: "1px solid var(--border)",
                borderRadius: 16,
                padding: 32,
              }}
            >
              <h3 style={{ fontSize: "1.25rem", fontWeight: 700, marginBottom: 20 }}>
                {isEn ? "Direct Coordinates" : "Coordonnées directes"}
              </h3>

              <div style={{ display: "flex", flexDirection: "column", gap: 18, fontSize: "0.95rem" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <div style={{ padding: 10, borderRadius: 10, background: "rgba(56, 189, 248, 0.1)", color: "#38bdf8" }}>
                    <Mail size={18} />
                  </div>
                  <div>
                    <span style={{ fontSize: "0.8rem", color: "var(--muted)", display: "block" }}>{isEn ? "Email" : "Courriel"}</span>
                    <a href={`mailto:${contactEmail}`} style={{ color: "var(--foreground)", fontWeight: 600, textDecoration: "none" }}>
                      {contactEmail}
                    </a>
                  </div>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <div style={{ padding: 10, borderRadius: 10, background: "rgba(56, 189, 248, 0.1)", color: "#38bdf8" }}>
                    <MapPin size={18} />
                  </div>
                  <div>
                    <span style={{ fontSize: "0.8rem", color: "var(--muted)", display: "block" }}>
                      {isEn ? "Headquarters" : "Siège"}
                    </span>
                    <span style={{ fontWeight: 600 }}>{headquarters}</span>
                  </div>
                </div>

                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <div style={{ padding: 10, borderRadius: 10, background: "rgba(56, 189, 248, 0.1)", color: "#38bdf8" }}>
                    <Clock size={18} />
                  </div>
                  <div>
                    <span style={{ fontSize: "0.8rem", color: "var(--muted)", display: "block" }}>
                      {isEn ? "Response commitment" : "Engagement de réponse"}
                    </span>
                    <span style={{ fontWeight: 600 }}>
                      {responseCommitmentForLocale(locale)}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div
              style={{
                background: "var(--card-bg, rgba(255,255,255,0.03))",
                border: "1px solid var(--border)",
                borderRadius: 16,
                padding: 28,
              }}
            >
              <h4 style={{ fontSize: "1rem", fontWeight: 700, display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
                <ShieldCheck size={20} color="#38bdf8" />
                {isEn ? "Data Security & Privacy" : "Sécurité et protection des données"}
              </h4>
              <p style={{ fontSize: "0.88rem", color: "var(--muted)", lineHeight: 1.6 }}>
                {isEn
                  ? "Your data remains confidential, isolated within your dedicated tenant space with RBAC controls, and protected according to industry security standards and privacy practices applicable in Quebec and Canada."
                  : "Vos données restent strictement confidentielles, cloisonnées dans votre espace entreprise (multi-tenant) avec contrôle d'accès RBAC et gérées selon les bonnes pratiques de protection de la vie privée applicables au Québec et au Canada."}
              </p>
            </div>
          </div>

          {/* Right Column: Form */}
          <div
            style={{
              background: "var(--card-bg, rgba(255,255,255,0.03))",
              border: "1px solid var(--border)",
              borderRadius: 16,
              padding: 36,
            }}
          >
            {success ? (
              <div style={{ textAlign: "center", padding: "40px 10px" }}>
                <CheckCircle2 size={54} color="#10b981" style={{ margin: "0 auto 16px" }} />
                <h3 style={{ fontSize: "1.4rem", fontWeight: 700, marginBottom: 12 }}>
                  {isEn ? "Thank you for reaching out!" : "Merci pour votre message !"}
                </h3>
                <p style={{ color: "var(--muted)", fontSize: "0.95rem", lineHeight: 1.6, maxWidth: 420, margin: "0 auto 24px" }}>
                  {isEn
                    ? "Your request has been accepted for delivery to our team. Avenqo will review your requirements."
                    : "Votre demande a été acceptée pour transmission à notre équipe. AVENQO analysera vos besoins."}
                </p>
                <Link
                  href="/"
                  className="button button-primary"
                  style={{ display: "inline-flex", alignItems: "center", gap: 8 }}
                >
                  {isEn ? "Back to Homepage" : "Retour à l'accueil"} <ArrowRight size={16} />
                </Link>
              </div>
            ) : (
              <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 18 }}>
                <h3 style={{ fontSize: "1.3rem", fontWeight: 700, marginBottom: 6 }}>
                  {enterprisePeriod ? `Enterprise — ${billing.quote}` : isEn ? "Request a Demo or Enterprise Quote" : "Demander une démo ou un devis"}
                </h3>

                {enterprisePeriod && formData.need === "enterprise" && (
                  <div className="price-card" style={{ padding: 16 }}>
                    <strong>{billing.allSubtitle}</strong>
                    <p>{billing.from} {formatBillingCad(enterprisePeriod === "year" ? COMMERCIAL_PREVIEW.enterprise.annual : COMMERCIAL_PREVIEW.enterprise.monthly, locale)} / {enterprisePeriod === "year" ? billing.year : billing.month}</p>
                    <ul>{billing.benefits[2].map(item => <li key={item}>{item}</li>)}</ul>
                  </div>
                )}

                {error && (
                  <div className="auth-message error" style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.9rem" }}>
                    <AlertCircle size={18} /> {error}
                  </div>
                )}

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                  <label className="auth-field">
                    <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Full Name *" : "Nom complet *"}</span>
                    <input
                      type="text"
                      required
                      placeholder={isEn ? "Jane Doe" : "Alexandre Tremblay"}
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", color: "inherit" }}
                    />
                  </label>
                  <label className="auth-field">
                    <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Work Email *" : "Email professionnel *"}</span>
                    <input
                      type="email"
                      required
                      placeholder={isEn ? "name@company.ca" : "nom@entreprise.ca"}
                      value={formData.email}
                      onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                      style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", color: "inherit" }}
                    />
                  </label>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                  <label className="auth-field">
                    <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Company Name" : "Nom de l'entreprise"}</span>
                    <input
                      type="text"
                      placeholder={isEn ? "Acme Corp" : "Entreprise Inc."}
                      value={formData.company}
                      onChange={(e) => setFormData({ ...formData, company: e.target.value })}
                      style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", color: "inherit" }}
                    />
                  </label>
                  <label className="auth-field">
                    <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Phone (optional)" : "Téléphone (optionnel)"}</span>
                    <input
                      type="tel"
                      placeholder="+1 (514) 000-0000"
                      value={formData.phone}
                      onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                      style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", color: "inherit" }}
                    />
                  </label>
                </div>

                <label className="auth-field">
                  <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Inquiry Objective" : "Type de projet / Besoin"}</span>
                  <select
                    value={formData.need}
                    onChange={(e) => setFormData({ ...formData, need: e.target.value })}
                    style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--background)", color: "inherit" }}
                  >
                    <option value="demo">{isEn ? "Live Personalized Demo" : "Démonstration personnalisée"}</option>
                    <option value="enterprise">{isEn ? "Enterprise Custom Contract" : "Devis Entreprise sur mesure"}</option>
                    <option value="commerce">{isEn ? "Sales & E-commerce" : "Ventes et connexions e-commerce"}</option>
                    <option value="clients">{isEn ? "Customers & workflows" : "Clients et automatisation"}</option>
                    <option value="other">{isEn ? "Partnership / Other" : "Partenariat / Autre demande"}</option>
                  </select>
                </label>

                <label className="auth-field">
                  <span style={{ fontSize: "0.85rem", fontWeight: 600 }}>{isEn ? "Message or Priorities *" : "Votre message ou priorités métier *"}</span>
                  <textarea
                    required
                    rows={4}
                    placeholder={
                      isEn
                        ? "Describe your current tools (Shopify, WooCommerce, CRM) and your main automation goals..."
                        : "Décrivez vos outils actuels (Shopify, WooCommerce, ERP, etc.) et vos objectifs clés..."
                    }
                    value={formData.message}
                    onChange={(e) => setFormData({ ...formData, message: e.target.value })}
                    style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", color: "inherit", resize: "vertical" }}
                  />
                </label>

                <button
                  type="submit"
                  disabled={busy}
                  className="button button-primary"
                  style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8, padding: "14px 20px", marginTop: 8 }}
                >
                  {busy ? (
                    <>
                      <LoaderCircle className="animate-spin" size={18} /> {isEn ? "Sending inquiry..." : "Envoi en cours..."}
                    </>
                  ) : (
                    <>
                      {isEn ? "Send inquiry" : "Envoyer ma demande"} <ArrowRight size={17} />
                    </>
                  )}
                </button>

                <p style={{ fontSize: "0.78rem", color: "var(--muted)", textAlign: "center", marginTop: 4 }}>
                  {isEn
                    ? "By submitting, you agree to our Privacy Policy. No spam guaranteed."
                    : "En soumettant ce formulaire, vous acceptez notre politique de confidentialité. Aucun spam."}
                </p>
              </form>
            )}
          </div>
        </div>
      </section>

      <SiteFooter />
    </main>
  );
}
