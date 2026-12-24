"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Building2,
  Compass,
  CreditCard,
  Globe2,
  HardDrive,
  Home,
  Plug,
  ReceiptText,
  Sparkles,
  Users,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { useSession } from "@/lib/session-context";
import { formatCommercialStorageBytes } from "@/lib/commercial-preview";

interface MyDaySummary {
  missions_count?: number;
  active_missions?: number;
  tasks_count?: number;
  pending_tasks?: number;
  eld_stale_count?: number;
  ai_credits_consumed?: number;
}

interface QuotaSummary {
  plan_code: string;
  quota_bytes: number;
  max_file_bytes: number;
  used_bytes: number;
  available_bytes: number;
  used_percent: number;
  documents_count: number;
  storage_backend: string;
}

export function WorkspaceHomeView() {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const session = useSession();
  const [myDay, setMyDay] = useState<MyDaySummary | null>(null);
  const [quota, setQuota] = useState<QuotaSummary | null>(null);

  const companyName = session.identity?.company.name ?? "";
  const sectorLabel = (session.identity?.company as { industry?: string } | undefined)?.industry ?? "";
  const planCode = (session.identity?.company.subscription_plan ?? "base").toUpperCase();
  const logoUrl = session.identity?.company.logo_url ?? "";
  const firstName = session.identity?.user.first_name ?? "";
  const credits = session.credits;
  const numFmt = new Intl.NumberFormat(isFr ? "fr-CA" : "en-CA");

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const [mdRes, qRes] = await Promise.all([
          apiFetch("/api/v1/my-day"),
          apiFetch("/api/v1/documents-vault/quota"),
        ]);
        if (!active) return;
        if (mdRes.ok) setMyDay((await mdRes.json()) as MyDaySummary);
        if (qRes.ok) setQuota((await qRes.json()) as QuotaSummary);
      } catch {
        /* Read-only summary cards degrade cleanly to unavailable state. */
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const quickLinks = [
    { href: "/dashboard", icon: Globe2, title: isFr ? "Tableau de bord Global 3D" : "Global 3D Dashboard", desc: isFr ? "Historique, Live et planète interactive" : "History, Live and interactive planet" },
    { href: "/my-day", icon: Compass, title: isFr ? "Ma journée" : "My Day", desc: isFr ? "Horaires, missions et priorités" : "Schedule, missions and priorities" },
    { href: "/accounting", icon: ReceiptText, title: isFr ? "Comptabilité" : "Accounting", desc: isFr ? "Revenus, dépenses, Grand Livre et fiscalité" : "Revenue, expenses, ledger and taxes" },
    { href: "/transactions", icon: CreditCard, title: isFr ? "Transactions & Reçus" : "Transactions & Receipts", desc: isFr ? "Factures et relevés en marque blanche" : "White-label invoices and payment slips" },
    { href: "/documents-storage", icon: HardDrive, title: isFr ? "Documents & Stockage" : "Documents & Storage", desc: isFr ? "Coffre privé S3 chiffré et exports ZIP" : "Private S3 vault and ZIP exports" },
    { href: "/hr", icon: Users, title: isFr ? "Ressources humaines" : "Human Resources", desc: isFr ? "Équipe, horaires, congés et compétences" : "Team, schedules, leave and skills" },
    { href: "/connections", icon: Plug, title: isFr ? "Connexions" : "Connections", desc: isFr ? "E-commerce, POS, ERP, ELD et webhooks" : "E-commerce, POS, ERP, ELD and webhooks" },
    { href: "/billing", icon: Sparkles, title: isFr ? "Facturation & Crédits IA" : "Billing & AI Credits", desc: isFr ? "Forfait, quotas et packs supplémentaires" : "Plan, quotas and credit packs" },
  ];

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6">
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-cyan-400/20 bg-white p-5 shadow-xs dark:bg-[#081730]">
        <div className="flex items-center gap-4">
          {logoUrl ? (
            <img src={logoUrl} alt={companyName || "Logo"} className="size-12 rounded-xl border border-slate-200 object-contain p-1 dark:border-white/15" />
          ) : (
            <div className="flex size-12 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-500">
              <Home size={22} />
            </div>
          )}
          <div>
            <h1 className="text-xl font-extrabold sm:text-2xl">
              {isFr ? `Accueil${firstName ? ` — Bonjour ${firstName}` : ""}` : `Home${firstName ? ` — Welcome ${firstName}` : ""}`}
            </h1>
            <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              <span className="inline-flex items-center gap-1 font-semibold text-slate-700 dark:text-slate-200">
                <Building2 size={13} /> {companyName || (isFr ? "Votre entreprise" : "Your company")}
              </span>
              {sectorLabel && <span>· {sectorLabel}</span>}
              <span>· {isFr ? "Forfait" : "Plan"} {planCode}</span>
              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 font-semibold text-emerald-700 dark:text-emerald-300">
                {isFr ? "0 crédit IA consommé" : "0 AI credits consumed"}
              </span>
            </p>
          </div>
        </div>
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow"
        >
          {isFr ? "Ouvrir le Tableau de bord" : "Open Dashboard"} <ArrowRight size={14} />
        </Link>
      </header>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Link href="/my-day" className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Missions actives" : "Active missions"}</p>
          <p className="mt-1 text-2xl font-extrabold tabular-nums">
            {myDay ? (myDay.active_missions ?? myDay.missions_count ?? 0) : "—"}
          </p>
          <p className="mt-1 text-[11px] text-cyan-600 dark:text-cyan-400">{isFr ? "Voir Ma journée →" : "Open My Day →"}</p>
        </Link>

        <Link href="/documents-storage" className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Stockage utilisé" : "Storage used"}</p>
          <p className="mt-1 text-xl font-extrabold tabular-nums">
            {quota ? `${formatCommercialStorageBytes(quota.used_bytes, locale)} / ${formatCommercialStorageBytes(quota.quota_bytes, locale)}` : "—"}
          </p>
          <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
            {quota ? (isFr ? `${quota.documents_count} doc. · max ${formatCommercialStorageBytes(quota.max_file_bytes, locale)}/fichier` : `${quota.documents_count} docs · max ${formatCommercialStorageBytes(quota.max_file_bytes, locale)}/file`) : (isFr ? "Donnée indisponible" : "Unavailable")}
          </p>
        </Link>

        <Link href="/billing" className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Crédits IA disponibles" : "Available AI credits"}</p>
          <p className="mt-1 text-2xl font-extrabold tabular-nums">
            {credits.remaining !== null ? numFmt.format(credits.remaining) : "—"}
          </p>
          <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
            {credits.purchasedRemaining && credits.purchasedRemaining > 0
              ? (isFr ? `dont +${numFmt.format(credits.purchasedRemaining)} suppl.` : `incl. +${numFmt.format(credits.purchasedRemaining)} extra`)
              : (isFr ? "Inclus dans votre forfait" : "Included in your plan")}
          </p>
        </Link>

        <Link href="/connections" className="rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Alertes opérationnelles" : "Operational alerts"}</p>
          <p className="mt-1 text-2xl font-extrabold tabular-nums">
            {myDay?.eld_stale_count !== undefined ? myDay.eld_stale_count : "—"}
          </p>
          <p className="mt-1 text-[11px] text-cyan-600 dark:text-cyan-400">{isFr ? "Vérifier les sources →" : "Review sources →"}</p>
        </Link>
      </section>

      <section>
        <h2 className="mb-3 text-sm font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          {isFr ? "Accès rapide à votre espace" : "Quick workspace access"}
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {quickLinks.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className="group rounded-2xl border border-slate-200 bg-white p-4 transition hover:border-cyan-400/60 hover:shadow-md dark:border-white/10 dark:bg-[#081730]"
              >
                <div className="flex items-center justify-between">
                  <span className="flex size-9 items-center justify-center rounded-xl bg-cyan-500/10 text-cyan-500">
                    <Icon size={18} />
                  </span>
                  <ArrowRight size={14} className="text-slate-400 transition group-hover:translate-x-0.5 group-hover:text-cyan-400" />
                </div>
                <p className="mt-3 text-sm font-bold text-slate-900 dark:text-white">{item.title}</p>
                <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{item.desc}</p>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
