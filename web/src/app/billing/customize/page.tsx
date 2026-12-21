"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

type Offer = {
  code: string;
  name: string;
  unit_price_cad: number;
  annual_price_cad: number | null;
  billing: string;
  purchase_enabled: boolean;
  unavailable_reason: string | null;
};

function unavailableLabel(reason: string | null, fr: boolean): string {
  const labels: Record<string, [string, string]> = {
    module_plan_cap_upgrade_required: ["Limite du forfait : choisissez une offre supérieure. Les droits acquis sont préservés.", "Plan limit: choose a higher plan. Existing paid rights are preserved."],
    object_storage_not_proven: ["Stockage objet non prouvé. Option non proposée.", "Object storage is not proven. This option is not offered."],
    connection_quota_not_enforced: ["Quota de connexions non appliqué. Option non proposée.", "Connection quota is not enforced. This option is not offered."],
    proposed_price_below_70_percent_margin: ["Prix proposé sous la marge cible. Option non proposée.", "Proposed price is below the target margin. This option is not offered."],
    premium_support_not_certified: ["Support Premium non certifié. Option non proposée.", "Premium Support is not certified. This option is not offered."],
  };
  const pair = reason ? labels[reason] : undefined;
  if (!pair) return fr ? "Option non proposée." : "This option is not offered.";
  return fr ? pair[0] : pair[1];
}

export default function CustomizeSubscriptionPage() {
  const { locale } = useLocale();
  const fr = locale.startsWith("fr");
  const [offers, setOffers] = useState<Offer[]>([]);
  const [qty, setQty] = useState<Record<string, number>>({});
  const [interval, setInterval] = useState<"month" | "year">("month");
  const [message, setMessage] = useState("");
  const [quote, setQuote] = useState<string>("");
  const [capacity, setCapacity] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  useEffect(() => {
    void fetch("/api/v1/billing/addons", { cache: "no-store" })
      .then((response) => response.json())
      .then((body) => setOffers(body.offers || []))
      .catch(() => setMessage(fr ? "Catalogue indisponible." : "Catalog unavailable."));
    void apiFetch("/api/v1/billing/addons/capacity")
      .then((response) => response.ok ? response.json() : null)
      .then((body) => {
        if (!body) return;
        setCapacity(fr
          ? `Capacité actuelle: ${body.active_users} utilisateur(s) sur ${body.max_users ?? "contrat"}. Sites: ${body.max_sites ?? "contrat"}.`
          : `Current capacity: ${body.active_users} user(s) of ${body.max_users ?? "contract"}. Sites: ${body.max_sites ?? "contract"}.`);
      })
      .catch(() => undefined);
  }, [fr]);

  const monthly = useMemo(() => offers.reduce((sum, offer) => {
    if (!offer.purchase_enabled || offer.billing !== "month") return sum;
    return sum + offer.unit_price_cad * (qty[offer.code] || 0);
  }, 0), [offers, qty]);

  async function requestQuote() {
    setMessage("");
    try {
      const response = await apiFetch("/api/v1/billing/addons/quote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantities: qty, interval }),
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) {
        setMessage(response.status === 401
          ? (fr ? "Connectez-vous pour obtenir un devis. Le catalogue reste visible." : "Sign in to request a quote. The catalog stays visible.")
          : (typeof body.detail === "string" ? body.detail : (fr ? "Devis refusé." : "Quote refused.")));
        return;
      }
      setQuote(fr
        ? `Total options ${body.addon_monthly_cad} $ / mois. Abonnement ${body.plan_monthly_cad} $. Recommandation: ${body.recommended_plan || "aucune"}. Taxes calculées au paiement. Montant immédiat: ${body.immediate_charge_cad ?? "après confirmation Stripe"}. Aucun droit avant paiement.`
        : `Add-on total ${body.addon_monthly_cad} / month. Plan ${body.plan_monthly_cad}. Recommendation: ${body.recommended_plan || "none"}. Taxes at payment. Immediate amount: ${body.immediate_charge_cad ?? "after Stripe confirmation"}. No rights before payment.`);
    } catch {
      setMessage(fr ? "Connectez-vous pour obtenir un devis. Le catalogue reste visible." : "Sign in to request a quote. The catalog stays visible.");
    }
  }

  async function confirmChange() {
    if (!confirmed) {
      setMessage(fr ? "Confirmez avant tout paiement." : "Confirm before any payment.");
      return;
    }
    const response = await apiFetch("/api/v1/billing/addons/confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantities: qty, interval, confirmed: true }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      setMessage(typeof body.detail === "string" ? body.detail : (fr ? "Confirmation refusée." : "Confirmation refused."));
      return;
    }
    setMessage(fr
      ? "Demande enregistrée en attente de paiement. Les droits ne sont ajoutés qu’après confirmation Stripe."
      : "Request saved pending payment. Rights are added only after Stripe confirmation.");
  }

  return (
    <main style={{ minHeight: "100vh", background: "#fff", color: "#0f172a" }}>
      <header style={{ background: "#05070b", color: "#fff", padding: "16px 24px", display: "flex", justifyContent: "space-between" }}>
        <strong>Avenqo</strong>
        <Link href="/billing" style={{ color: "#fff" }}>{fr ? "Abonnement & options" : "Subscription & options"}</Link>
      </header>
      <section style={{ maxWidth: 760, margin: "32px auto", padding: "0 20px" }}>
        <p style={{ color: "#075fc6", fontWeight: 700, letterSpacing: "0.08em", fontSize: 12 }}>{fr ? "PERSONNALISEZ VOTRE ABONNEMENT" : "CUSTOMIZE YOUR SUBSCRIPTION"}</p>
        <h1 style={{ fontSize: 32, margin: "8px 0" }}>{fr ? "Votre entreprise grandit. Avenqo aussi." : "Your company grows. So does Avenqo."}</h1>
        <p style={{ color: "#64748b" }}>{fr ? "Ajoutez seulement les capacités disponibles et rentables. Les prix sont en CAD avant taxes." : "Add only available, profitable capacity. Prices are CAD before tax."}</p>
        <div style={{ display: "flex", gap: 8, margin: "16px 0" }}>
          <button type="button" onClick={() => setInterval("month")}>{fr ? "Mensuel" : "Monthly"}</button>
          <button type="button" onClick={() => setInterval("year")}>{fr ? "Annuel" : "Yearly"}</button>
        </div>
        {offers.map((offer) => (
          <article key={offer.code} style={{ display: "flex", justifyContent: "space-between", gap: 16, padding: "16px 0", borderBottom: "1px solid #e2e8f0" }}>
            <div>
              <strong>{offer.name}</strong>
              <div style={{ color: "#075fc6", fontWeight: 700 }}>
                {interval === "year" && offer.annual_price_cad != null ? `${offer.annual_price_cad.toFixed(2)} $ / an` : `${offer.unit_price_cad.toFixed(2)} $`}
                {offer.billing === "month" && interval === "month" ? (fr ? " / mois" : " / month") : ""}
              </div>
              {!offer.purchase_enabled && <div style={{ fontSize: 13, color: "#b45309" }}>{unavailableLabel(offer.unavailable_reason, fr)}</div>}
            </div>
            <div>
              {offer.purchase_enabled ? (
                <>
                  <button type="button" onClick={() => setQty((current) => ({ ...current, [offer.code]: Math.max((current[offer.code] || 0) - 1, 0) }))}>−</button>
                  <span style={{ margin: "0 8px" }}>{qty[offer.code] || 0}</span>
                  <button type="button" onClick={() => setQty((current) => ({ ...current, [offer.code]: (current[offer.code] || 0) + 1 }))}>+</button>
                </>
              ) : (
                <span style={{ fontSize: 13, color: "#64748b" }}>{fr ? "Indisponible" : "Unavailable"}</span>
              )}
            </div>
          </article>
        ))}
        {capacity && <p style={{ marginTop: 16 }}>{capacity}</p>}
        <p style={{ marginTop: 16 }}>{fr ? "Total mensuel des options" : "Monthly add-on total"}: {monthly.toFixed(2)} $</p>
        <p style={{ fontSize: 13, color: "#64748b" }}>{fr ? "Taxes calculées au paiement. Pendant l’essai, aucun achat supplémentaire n’est facturé sans confirmation. Une option retirée ne supprime ni utilisateurs, ni fichiers, ni données." : "Taxes are calculated at payment. During the trial, no extra purchase is charged without confirmation. Removing an option does not delete users, files, or data."}</p>
        <button type="button" onClick={() => void requestQuote()} style={{ marginTop: 12, background: "#075fc6", color: "#fff", border: 0, borderRadius: 8, padding: "10px 16px" }}>
          {fr ? "Voir le devis avant paiement" : "Review the quote before payment"}
        </button>
        <label style={{ display: "flex", gap: 8, marginTop: 12 }}>
          <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
          {fr ? "Je confirme les quantités et le montant avant paiement." : "I confirm the quantities and amount before payment."}
        </label>
        <button type="button" onClick={() => void confirmChange()} style={{ marginTop: 12, background: "#05070b", color: "#fff", border: 0, borderRadius: 8, padding: "10px 16px" }}>
          {fr ? "Confirmer sans activer les droits" : "Confirm without granting rights"}
        </button>
        {quote && <p role="status">{quote}</p>}
        {message && <p role="status">{message}</p>}
      </section>
    </main>
  );
}
