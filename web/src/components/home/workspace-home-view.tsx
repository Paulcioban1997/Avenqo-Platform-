"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Building2,
  Compass,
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
import { ProactiveIntelligencePanel } from "@/components/dashboard/proactive-intelligence-panel";
import { LiveHomeActivity } from "./live-home-activity";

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
  const [quotaResult, setQuotaResult] = useState<{ companyId: string; userId: string; data: QuotaSummary } | null>(null);
  const [crmEntitlement, setCrmEntitlement] = useState<{ companyId: string; userId: string; enabled: boolean } | null>(null);
  const companyId = session.identity?.company.id;
  const userId = session.identity?.user.id;
  const quota = quotaResult && quotaResult.companyId === companyId && quotaResult.userId === userId ? quotaResult.data : null;
  const permissions = session.identity?.user.permissions ?? [];
  const noSources = session.sourceContext?.state === "NO_SOURCES";
  const hasCrm = Boolean(crmEntitlement && crmEntitlement.companyId === companyId && crmEntitlement.userId === userId && crmEntitlement.enabled);
  const canWriteCrm = permissions.includes("crm:clients:write") || permissions.includes("crm:appointments:write");

  useEffect(() => {
    if (!noSources || !companyId || !userId || !canWriteCrm) return;
    let alive = true;
    void apiFetch("/api/v1/modules/entitlements").then(async response => {
      if (!response.ok) return;
      const payload = await response.json();
      if (alive) setCrmEntitlement({ companyId, userId, enabled: Array.isArray(payload.active_modules) && payload.active_modules.includes("crm") });
    }).catch(() => {});
    return () => { alive = false; };
  }, [noSources, companyId, userId, canWriteCrm]);

  const companyName = session.identity?.company.name ?? "";
  const sectorLabel = (session.identity?.company as { industry?: string } | undefined)?.industry ?? "";
  const planCode = (session.identity?.company.subscription_plan ?? "base").toUpperCase();
  const logoUrl = session.identity?.company.logo_url ?? "";
  const firstName = session.identity?.user.first_name ?? "";
  const credits = session.credits;
  const numFmt = new Intl.NumberFormat(isFr ? "fr-CA" : "en-CA");

  useEffect(() => {
    if (!companyId || !userId) return;
    let active = true;
    void (async () => {
      try {
        const qRes = await apiFetch("/api/v1/documents-vault/quota");
        if (!active || !qRes.ok) return;
        const data = (await qRes.json()) as QuotaSummary;
        if (active) setQuotaResult({ companyId, userId, data });
      } catch {
        /* Read-only summary cards degrade cleanly to unavailable state. */
      }
    })();
    return () => {
      active = false;
    };
  }, [companyId, userId]);

  const quickLinks = [
    { href: "/dashboard", icon: Globe2, title: isFr ? "Tableau de bord Global 3D" : "Global 3D Dashboard", desc: isFr ? "Portée globale, Temps réel et Historique" : "Global scope, Real-time and History" },
    { href: "/enterprise-intelligence", icon: Sparkles, title: isFr ? "Mon activité" : "My Business", desc: isFr ? "Espace adaptatif selon votre secteur et votre rôle" : "Adaptive workspace tailored to your sector and role" },
    { href: "/accounting", icon: ReceiptText, title: isFr ? "Comptabilité & Ventes" : "Accounting & Sales", desc: isFr ? "Grand Livre unique, Ventes & Reçus, Fiscalité" : "Unified Ledger, Sales & Receipts, Taxes" },
    { href: "/my-day", icon: Compass, title: isFr ? "Ma journée" : "My Day", desc: isFr ? "Horaires, priorités et tâches du jour" : "Schedule, priorities and daily tasks" },
    { href: "/documents-storage", icon: HardDrive, title: isFr ? "Documents & Données" : "Documents & Data", desc: isFr ? "Coffre privé S3, sources CSV et corbeille" : "Private S3 vault, CSV sources and trash" },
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
              {isFr ? `Bonjour${firstName ? `, ${firstName}` : ""}` : `Welcome${firstName ? `, ${firstName}` : ""}`}
            </h1>
            <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              <span className="inline-flex items-center gap-1 font-semibold text-slate-700 dark:text-slate-200">
                <Building2 size={13} /> {companyName || (isFr ? "Votre entreprise" : "Your company")}
              </span>
              {sectorLabel && <span>· {sectorLabel}</span>}
              <span>· {isFr ? "Forfait" : "Plan"} {planCode}</span>
              <span className="text-slate-500 dark:text-slate-400">
                · {isFr ? "Voici ce qui nécessite votre attention aujourd'hui." : "Here is what needs your attention today."}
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

      {noSources && (
        <section className="rounded-2xl border border-cyan-400/25 bg-white p-5 dark:bg-[#081730]">
          <h2 className="text-base font-bold">{isFr ? "Commencez avec vos propres données" : "Get started with your own data"}</h2>
          <p className="mt-1 text-sm text-slate-500">{isFr ? "Aucune source de données n’est disponible. Vous pouvez configurer votre espace sans données de démonstration." : "No data source is available. Set up your workspace without demo data."}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {permissions.includes("data:manage") && <>
              <Link className="rounded-lg border border-cyan-500/35 px-3 py-2 text-sm font-semibold" href="/documents-storage">{isFr ? "Importer mes données" : "Import my data"}</Link>
              <Link className="rounded-lg border border-cyan-500/35 px-3 py-2 text-sm font-semibold" href="/connections">{isFr ? "Connecter mes outils" : "Connect my tools"}</Link>
            </>}
            {hasCrm && permissions.includes("crm:clients:write") && <Link className="rounded-lg border border-cyan-500/35 px-3 py-2 text-sm font-semibold" href="/crm?tab=clients">{isFr ? "Ajouter mon premier client" : "Add my first client"}</Link>}
            {hasCrm && permissions.includes("crm:appointments:write") && <Link className="rounded-lg border border-cyan-500/35 px-3 py-2 text-sm font-semibold" href="/crm?tab=appointments">{isFr ? "Créer mon premier rendez-vous" : "Create my first appointment"}</Link>}
          </div>
        </section>
      )}

      <LiveHomeActivity companyId={session.identity?.company.id} userId={session.identity?.user.id} allowed={Boolean(session.identity?.user.permissions?.includes("live:read"))} />

      {/* Centerpiece: Proactive Business Intelligence */}
      <ProactiveIntelligencePanel revision={session.sourceRevision} />

      {/* Compact Account Resources Strip */}
      <section className="grid gap-3 sm:grid-cols-2">
        <Link href="/documents-storage" className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white px-4 py-3 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <div>
            <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Stockage utilisé" : "Storage used"}</p>
            <p className="mt-0.5 text-lg font-extrabold tabular-nums">
              {quota ? `${formatCommercialStorageBytes(quota.used_bytes, locale)} / ${formatCommercialStorageBytes(quota.quota_bytes, locale)}` : "—"}
            </p>
          </div>
          <span className="text-[11px] font-semibold text-cyan-600 dark:text-cyan-400">
            {quota ? (isFr ? `${quota.documents_count} doc. · max ${formatCommercialStorageBytes(quota.max_file_bytes, locale)}` : `${quota.documents_count} docs · max ${formatCommercialStorageBytes(quota.max_file_bytes, locale)}`) : (isFr ? "Indisponible" : "Unavailable")} →
          </span>
        </Link>

        <Link href="/billing" className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white px-4 py-3 transition hover:border-cyan-400/50 dark:border-white/10 dark:bg-[#081730]">
          <div>
            <p className="text-xs font-semibold text-slate-500 dark:text-slate-400">{isFr ? "Crédits IA disponibles" : "Available AI credits"}</p>
            <p className="mt-0.5 text-lg font-extrabold tabular-nums">
              {credits.remaining !== null ? numFmt.format(credits.remaining) : "—"}
            </p>
          </div>
          <span className="text-[11px] font-semibold text-cyan-600 dark:text-cyan-400">
            {credits.purchasedRemaining && credits.purchasedRemaining > 0
              ? (isFr ? `dont +${numFmt.format(credits.purchasedRemaining)} suppl.` : `incl. +${numFmt.format(credits.purchasedRemaining)} extra`)
              : (isFr ? "Inclus dans votre forfait" : "Included in your plan")} →
          </span>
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
