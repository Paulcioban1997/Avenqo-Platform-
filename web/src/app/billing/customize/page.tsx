"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Lock, ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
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
      .then((body) => setOffers((body.offers || []).filter((offer: Offer) => offer.code !== "extra_user")))
      .catch(() => setMessage(fr ? "Catalogue indisponible." : "Catalog unavailable."));
    void apiFetch("/api/v1/billing/addons/capacity")
      .then((response) => (response.ok ? response.json() : null))
      .then((body) => {
        if (!body) return;
        setCapacity(
          fr
            ? `Capacité actuelle : ${body.active_users} utilisateur(s) sur ${body.max_users ?? "un nombre illimité"}. Sites : ${body.max_sites ?? "contrat"}.`
            : `Current capacity: ${body.active_users} user(s) of ${body.max_users ?? "unlimited"}. Sites: ${body.max_sites ?? "contract"}.`,
        );
      })
      .catch(() => undefined);
  }, [fr]);

  const recurringTotal = useMemo(
    () =>
      offers.reduce((sum, offer) => {
        if (!offer.purchase_enabled) return sum;
        const unit =
          interval === "year" && offer.annual_price_cad != null
            ? offer.annual_price_cad
            : offer.unit_price_cad;
        return sum + unit * (qty[offer.code] || 0);
      }, 0),
    [offers, qty, interval],
  );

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
        setMessage(
          response.status === 401
            ? fr
              ? "Connectez-vous pour obtenir un devis. Le catalogue reste visible."
              : "Sign in to request a quote. The catalog stays visible."
            : typeof body.detail === "string"
              ? body.detail
              : fr
                ? "Devis refusé."
                : "Quote refused.",
        );
        return;
      }
      setQuote(
        fr
          ? `Total options ${body.addon_monthly_cad} $ / mois. Abonnement ${body.plan_monthly_cad} $. Recommandation : ${body.recommended_plan || "aucune"}. Taxes calculées au paiement. Montant immédiat : ${body.immediate_charge_cad ?? "après confirmation Stripe"}. Aucun droit avant paiement.`
          : `Add-on total ${body.addon_monthly_cad} / month. Plan ${body.plan_monthly_cad}. Recommendation: ${body.recommended_plan || "none"}. Taxes at payment. Immediate amount: ${body.immediate_charge_cad ?? "after Stripe confirmation"}. No rights before payment.`,
      );
    } catch {
      setMessage(
        fr
          ? "Connectez-vous pour obtenir un devis. Le catalogue reste visible."
          : "Sign in to request a quote. The catalog stays visible.",
      );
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
      setMessage(
        typeof body.detail === "string"
          ? body.detail
          : fr
            ? "Confirmation refusée."
            : "Confirmation refused.",
      );
      return;
    }
    setMessage(
      fr
        ? "Demande enregistrée en attente de paiement. Les droits ne sont ajoutés qu’après confirmation Stripe."
        : "Request saved pending payment. Rights are added only after Stripe confirmation.",
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-4xl space-y-6 p-4 sm:p-6">
        {/* Cosmic Header */}
        <div className="rounded-3xl border border-cyan-400/20 bg-gradient-to-r from-[#06152c] via-[#09295b] to-[#07152b] p-6 text-white shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-cyan-300">
                {fr ? "PERSONNALISEZ VOTRE ABONNEMENT" : "CUSTOMIZE YOUR SUBSCRIPTION"}
              </p>
              <h1 className="mt-1.5 text-2xl font-extrabold sm:text-3xl">
                {fr ? "Votre entreprise grandit. Avenqo aussi." : "Your company grows. So does Avenqo."}
              </h1>
              <p className="mt-2 max-w-2xl text-sm text-blue-100/80">
                {fr
                  ? "Ajoutez uniquement les capacités disponibles et rentables. Tous les prix sont en CAD avant taxes."
                  : "Add only available, profitable capacity. All prices are in CAD before taxes."}
              </p>
            </div>
            <Link
              href="/billing"
              className="rounded-xl border border-cyan-300/30 bg-white/10 px-4 py-2 text-xs font-bold text-white hover:bg-white/20"
            >
              {fr ? "← Facturation" : "← Billing"}
            </Link>
          </div>
          {capacity && (
            <p className="mt-4 inline-flex items-center gap-2 rounded-full border border-emerald-400/30 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-200">
              <CheckCircle2 size={14} />
              {capacity}
            </p>
          )}
        </div>

        {/* Interval Switch */}
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 dark:border-cyan-400/15 dark:bg-[#0B132B]">
          <button
            type="button"
            onClick={() => setInterval("month")}
            className={`rounded-lg px-4 py-2 text-xs font-bold transition ${
              interval === "month"
                ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            {fr ? "Mensuel" : "Monthly"}
          </button>
          <button
            type="button"
            onClick={() => setInterval("year")}
            className={`rounded-lg px-4 py-2 text-xs font-bold transition ${
              interval === "year"
                ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            {fr ? "Annuel" : "Yearly"}
          </button>
        </div>

        {/* Add-on Offers */}
        <div className="space-y-3">
          {offers.map((offer) => (
            <article
              key={offer.code}
              className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-cyan-400/15 dark:bg-[#0B132B] sm:flex-row sm:items-center"
            >
              <div>
                <div className="flex items-center gap-2">
                  <strong className="text-base font-bold text-slate-900 dark:text-white">{offer.name}</strong>
                  {!offer.purchase_enabled && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-400/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-bold text-amber-700 dark:text-amber-300">
                      <Lock size={11} />
                      {fr ? "Indisponible" : "Unavailable"}
                    </span>
                  )}
                </div>
                <div className="mt-1 text-sm font-extrabold text-[#0076FF] dark:text-cyan-300">
                  {interval === "year" && offer.annual_price_cad != null
                    ? `${offer.annual_price_cad.toFixed(2)} $ / ${fr ? "an" : "year"}`
                    : `${offer.unit_price_cad.toFixed(2)} $${offer.billing === "month" ? (fr ? " / mois" : " / month") : ""}`}
                </div>
                {!offer.purchase_enabled && (
                  <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">
                    {unavailableLabel(offer.unavailable_reason, fr)}
                  </p>
                )}
              </div>
              <div className="flex items-center gap-2">
                {offer.purchase_enabled ? (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        setQty((current) => ({ ...current, [offer.code]: Math.max((current[offer.code] || 0) - 1, 0) }))
                      }
                      className="flex h-9 w-9 items-center justify-center rounded-xl border border-slate-300 bg-slate-50 text-base font-bold text-slate-800 hover:bg-slate-100 dark:border-white/15 dark:bg-white/10 dark:text-white dark:hover:bg-white/20"
                    >
                      −
                    </button>
                    <span className="min-w-[2rem] text-center text-sm font-extrabold text-slate-900 dark:text-white">
                      {qty[offer.code] || 0}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setQty((current) => ({ ...current, [offer.code]: (current[offer.code] || 0) + 1 }))
                      }
                      className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-base font-bold text-white shadow-sm hover:opacity-95"
                    >
                      +
                    </button>
                  </>
                ) : (
                  <span className="text-xs font-semibold text-slate-400">
                    {fr ? "Option bloquée" : "Option locked"}
                  </span>
                )}
              </div>
            </article>
          ))}
        </div>

        {/* Summary separating Recurring vs One-time */}
        <section className="space-y-4 rounded-2xl border border-cyan-400/25 bg-white p-6 shadow-sm dark:bg-[#0B132B]">
          <h2 className="text-base font-extrabold text-slate-900 dark:text-white">
            {fr ? "Récapitulatif tarifaire (CAD avant taxes)" : "Pricing summary (CAD before taxes)"}
          </h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-white/10 dark:bg-[#071124]">
              <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                {fr
                  ? interval === "year"
                    ? "Frais récurrents annuels (options)"
                    : "Frais récurrents mensuels (options)"
                  : interval === "year"
                    ? "Recurring annual add-ons"
                    : "Recurring monthly add-ons"}
              </p>
              <p className="mt-1 text-2xl font-extrabold text-[#0076FF] dark:text-cyan-300">
                {recurringTotal.toFixed(2)} $ CAD
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 dark:border-white/10 dark:bg-[#071124]">
              <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                {fr ? "Achats ponctuels (packs de crédits IA)" : "One-time purchases (AI credit packs)"}
              </p>
              <p className="mt-1 text-xs font-semibold text-amber-700 dark:text-amber-300">
                {fr
                  ? "Exclusivement disponibles en Stripe TEST jusqu'à validation rentabilité et fiscalité."
                  : "Available in Stripe TEST mode only until profitability and tax review is approved."}
              </p>
            </div>
          </div>

          <p className="flex items-start gap-2 text-xs text-slate-500 dark:text-slate-400">
            <ShieldCheck size={15} className="mt-0.5 shrink-0 text-cyan-500" />
            <span>
              {fr
                ? "Taxes calculées au paiement. Pendant l’essai, aucun achat supplémentaire n’est facturé sans confirmation. Une option retirée ne supprime ni utilisateurs, ni fichiers, ni données."
                : "Taxes are calculated at payment. During the trial, no extra purchase is charged without confirmation. Removing an option does not delete users, files, or data."}
            </span>
          </p>

          <div className="flex flex-wrap gap-3 pt-1">
            <button
              type="button"
              onClick={() => void requestQuote()}
              className="rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:opacity-95"
            >
              {fr ? "Voir le devis avant paiement" : "Review the quote before payment"}
            </button>
            <button
              type="button"
              onClick={() => void confirmChange()}
              className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-5 py-2.5 text-xs font-bold text-cyan-700 hover:bg-cyan-500/20 dark:text-cyan-200"
            >
              {fr ? "Confirmer sans activer les droits" : "Confirm without granting rights"}
            </button>
          </div>

          <label className="flex items-center gap-2 text-xs font-medium text-slate-700 dark:text-slate-200">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              className="h-4 w-4 rounded border-slate-300 accent-[#0076FF]"
            />
            {fr
              ? "Je confirme les quantités et le montant avant paiement."
              : "I confirm the quantities and amount before payment."}
          </label>

          {quote && (
            <p role="status" className="rounded-xl border border-emerald-400/30 bg-emerald-500/10 p-3 text-xs font-semibold text-emerald-700 dark:text-emerald-200">
              {quote}
            </p>
          )}
          {message && (
            <p role="status" className="rounded-xl border border-amber-400/30 bg-amber-500/10 p-3 text-xs font-semibold text-amber-800 dark:text-amber-200">
              {message}
            </p>
          )}
        </section>
      </div>
    </AppShell>
  );
}
