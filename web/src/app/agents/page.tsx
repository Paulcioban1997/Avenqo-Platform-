"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldCheck, OctagonAlert, CheckCircle2, XCircle, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/shell/app-shell";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

type AgentRow = {
  slug: string;
  name_key: string;
  module_code?: string | null;
  executable: boolean;
  execution_level: string;
  emergency_stopped: boolean;
  max_credits_per_day?: number | null;
};

type ApprovalRow = {
  id: string;
  agent_slug: string;
  operation_name: string;
  module_code: string;
  payload_sha256: string;
  status: string;
  expires_at: string;
};

type AuditRow = {
  id: string;
  agent_slug: string;
  action: string;
  tool_name?: string | null;
  status: string;
  created_at: string;
};

export default function AutonomousErpPage() {
  const { locale } = useLocale();
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [emergencyStopped, setEmergencyStopped] = useState(false);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [audits, setAudits] = useState<AuditRow[]>([]);
  const [error, setError] = useState("");
  const [canManage, setCanManage] = useState(true);

  const load = useCallback(async () => {
    setError("");
    try {
      const aR = await apiFetch("/api/v1/agents", { cache: "no-store" });
      const aData = (await aR.json()) as { agents?: AgentRow[]; emergency_stopped?: boolean };
      setAgents(Array.isArray(aData.agents) ? aData.agents : []);
      setEmergencyStopped(Boolean(aData.emergency_stopped));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Impossible de charger les agents.", "Unable to load agents."));
    }
    try {
      const [apR, auR] = await Promise.all([
        apiFetch("/api/v1/agents/approvals", { cache: "no-store" }),
        apiFetch("/api/v1/agents/audit-logs?limit=40", { cache: "no-store" }),
      ]);
      setApprovals(((await apR.json()) as { approvals?: ApprovalRow[] }).approvals ?? []);
      setAudits(((await auR.json()) as { audit_logs?: AuditRow[] }).audit_logs ?? []);
      setCanManage(true);
    } catch {
      setCanManage(false);
    }
  }, [locale]);

  useEffect(() => { void load(); }, [load]);

  const toggleStop = async () => {
    try {
      await apiFetch("/api/v1/agents/emergency-stop", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stopped: !emergencyStopped, note: "Toggle via Autonomous ERP Console" }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Permission insuffisante.", "Insufficient permission."));
    }
  };

  const setLevel = async (slug: string, level: string) => {
    try {
      await apiFetch(`/api/v1/agents/policies/${slug}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ execution_level: level }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Échec de mise à jour de la politique.", "Failed to update policy."));
    }
  };

  const decide = async (approval: ApprovalRow, approve: boolean) => {
    try {
      await apiFetch(`/api/v1/agents/approvals/${approval.id}/${approve ? "approve" : "reject"}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ payload_sha256: approval.payload_sha256 }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("Action refusée.", "Decision failed."));
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-500/15 text-blue-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight">{t("Agents autonomes supervisés", "Supervised Autonomous Agents")}</h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {t("Orchestration intermodules (GPT, Claude, Gemini, Grok), approbations humaines, journal d’audit et arrêt d’urgence.", "Cross-module orchestration (GPT, Claude, Gemini, Grok), human approvals, audit trail, and emergency stop.")}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => void load()} className="inline-flex items-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold dark:border-white/10">
              <RefreshCw className="h-3.5 w-3.5" /> {t("Actualiser", "Refresh")}
            </button>
            {canManage && (
              <button
                type="button"
                onClick={() => void toggleStop()}
                data-testid="erp-emergency-stop-btn"
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold text-white ${emergencyStopped ? "bg-emerald-600 hover:bg-emerald-500" : "bg-rose-600 hover:bg-rose-500"}`}
              >
                <OctagonAlert className="h-4 w-4" />
                {emergencyStopped ? t("Lever l’arrêt d’urgence", "Release emergency stop") : t("Arrêt d’urgence", "Emergency stop")}
              </button>
            )}
          </div>
        </div>

        {emergencyStopped && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/15 p-3 text-sm font-semibold text-rose-700 dark:text-rose-200">
            {t("ARRÊT D’URGENCE ACTIF — Aucune exécution autonome ou approbation ne peut être lancée tant qu’il n’est pas levé.", "EMERGENCY STOP ACTIVE — All autonomous executions and approval triggers are blocked until released.")}
          </div>
        )}
        {error && <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-sm text-rose-700 dark:text-rose-200">{error}</div>}

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
          <h2 className="text-base font-semibold">{t("Agents autorisés selon vos modules actifs", "Authorized agents for active modules")}</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {agents.map((a) => (
              <article key={a.slug} className="rounded-xl border border-slate-100 p-4 dark:border-white/10">
                <div className="flex items-center justify-between gap-2">
                  <p className="font-semibold">{a.slug}</p>
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${a.executable ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300" : "bg-rose-500/15 text-rose-600 dark:text-rose-300"}`}>
                    {a.executable ? t("Actif", "Active") : t("Bloqué", "Halted")}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500">{t("Module", "Module")}: {a.module_code ?? "transversal"}</p>
                {canManage && (
                  <select
                    value={a.execution_level}
                    onChange={(e) => void setLevel(a.slug, e.target.value)}
                    className="mt-2 w-full rounded-lg border border-slate-200 bg-transparent px-2 py-1 text-xs dark:border-white/15"
                  >
                    <option value="observation">{t("Observation", "Observation")}</option>
                    <option value="recommendation">{t("Recommandation", "Recommendation")}</option>
                    <option value="approval_required">{t("Approbation humaine requise", "Approval required")}</option>
                    <option value="allowlisted_execution">{t("Exécution liste blanche", "Allowlisted execution")}</option>
                  </select>
                )}
              </article>
            ))}
          </div>
        </section>

        {canManage && (
          <div className="grid gap-6 lg:grid-cols-2">
            <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
              <h2 className="text-base font-semibold">{t("Approbations humaines", "Human approvals")}</h2>
              {approvals.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucune demande d’approbation en attente.", "No pending approvals.")}</p> : (
                <div className="mt-3 space-y-2">
                  {approvals.map((ap) => (
                    <div key={ap.id} className="rounded-xl border border-slate-100 p-3 dark:border-white/10">
                      <p className="text-sm font-semibold">{ap.operation_name} <span className="text-xs font-normal text-slate-500">({ap.agent_slug})</span></p>
                      <p className="font-mono text-[10px] text-slate-400">sha256: {ap.payload_sha256.slice(0, 16)}… · {ap.status}</p>
                      {ap.status === "pending" && (
                        <div className="mt-2 flex gap-2">
                          <button type="button" onClick={() => void decide(ap, true)} className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white"><CheckCircle2 className="h-3 w-3" /> {t("Approuver", "Approve")}</button>
                          <button type="button" onClick={() => void decide(ap, false)} className="inline-flex items-center gap-1 rounded-lg bg-rose-600 px-2.5 py-1 text-xs font-semibold text-white"><XCircle className="h-3 w-3" /> {t("Refuser", "Reject")}</button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-slate-200/80 bg-white p-5 dark:border-white/10 dark:bg-slate-900/60">
              <h2 className="text-base font-semibold">{t("Journal d’audit immuable", "Immutable audit log")}</h2>
              {audits.length === 0 ? <p className="mt-3 text-sm text-slate-500">{t("Aucun événement enregistré.", "No audit events recorded.")}</p> : (
                <div className="mt-3 max-h-72 space-y-1.5 overflow-y-auto text-xs">
                  {audits.map((au) => (
                    <div key={au.id} className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-2 dark:border-white/10">
                      <span><strong>{au.agent_slug}</strong> · {au.action}</span>
                      <span className="text-slate-500">{au.status}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </AppShell>
  );
}
