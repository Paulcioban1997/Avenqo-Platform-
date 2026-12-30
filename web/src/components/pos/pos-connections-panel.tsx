"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Plug, RefreshCw, UploadCloud } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

interface PosProvider {
  key: string;
  name: string;
  tier: string;
  effective_status: string;
  partner_required: boolean;
  supports_webhooks: boolean;
  supports_csv_import: boolean;
  api_fees_note: string;
  capabilities: string[];
}

interface PosConn {
  id: string;
  provider: string;
  display_name: string;
  environment: string;
  status: string;
  records_synced: number;
  last_sync_at: string | null;
}

export function PosConnectionsPanel({ onSynced }: { onSynced?: () => void }) {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [providers, setProviders] = useState<PosProvider[]>([]);
  const [connections, setConnections] = useState<PosConn[]>([]);
  const [displayName, setDisplayName] = useState("Restaurant principal");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [catRes, conRes] = await Promise.all([
      apiFetch("/api/v1/pos/catalog"),
      apiFetch("/api/v1/pos/connections"),
    ]);
    if (catRes.ok) {
      const d = await catRes.json();
      setProviders(d.providers ?? []);
    }
    if (conRes.ok) {
      const d = await conRes.json();
      setConnections(d.connections ?? []);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const startSquareOAuth = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const redirectUri = `${window.location.origin}/api/v1/pos/oauth/square/callback`;
      const res = await apiFetch(`/api/v1/pos/oauth/square/start?redirect_uri=${encodeURIComponent(redirectUri)}&environment=sandbox`);
      if (res.ok) {
        const d = await res.json();
        if (d.authorize_url) window.location.href = d.authorize_url;
      } else {
        const err = await res.json().catch(() => ({}));
        setMsg(err.detail || (isFr ? "Clés Square Developer requises dans Railway Sandbox." : "Square Developer keys required in Railway Sandbox."));
      }
    } finally {
      setBusy(false);
    }
  };

  const handleFileUpload = async (file: File) => {
    setBusy(true);
    setMsg(null);
    try {
      let targetId = connections.find((c) => c.provider === "generic_pos_import")?.id;
      if (!targetId) {
        const createRes = await apiFetch("/api/v1/pos/connections", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: "generic_pos_import", display_name: displayName, environment: "sandbox" }),
        });
        if (!createRes.ok) {
          setMsg(isFr ? "Impossible de créer la connexion POS." : "Could not create POS connection.");
          return;
        }
        targetId = (await createRes.json()).id;
      }
      const fd = new FormData();
      fd.append("file", file);
      const upRes = await apiFetch(`/api/v1/pos/connections/${targetId}/import`, { method: "POST", body: fd });
      if (upRes.ok) {
        const out = await upRes.json();
        setMsg(
          isFr
            ? `Import réussi : ${out.ingested} enregistrement(s) ajouté(s), ${out.duplicates_skipped} doublon(s) ignoré(s).`
            : `Import succeeded: ${out.ingested} ingested, ${out.duplicates_skipped} duplicate(s) skipped.`,
        );
        await load();
        onSynced?.();
      } else {
        const err = await upRes.json().catch(() => ({}));
        setMsg(err.detail || (isFr ? "Échec de l'import POS." : "POS import failed."));
      }
    } finally {
      setBusy(false);
    }
  };

  const statusBadge = (st: string) => {
    if (st === "operational") return { label: isFr ? "Opérationnel" : "Operational", cls: "bg-emerald-500/20 text-emerald-300" };
    if (st === "adapter_ready_requires_keys") return { label: isFr ? "Prêt · clés requises" : "Ready · keys required", cls: "bg-cyan-500/20 text-cyan-200" };
    if (st === "uses_existing_shopify_connector") return { label: isFr ? "Via Shopify natif" : "Via native Shopify", cls: "bg-emerald-500/15 text-emerald-200" };
    if (st === "partner_required") return { label: isFr ? "Accès partenaire" : "Partner access", cls: "bg-amber-500/20 text-amber-200" };
    return { label: isFr ? "Extension future" : "Planned", cls: "bg-slate-500/20 text-slate-300" };
  };

  return (
    <div className="space-y-4 rounded-3xl border border-cyan-400/20 bg-[#07152a] p-5 text-slate-100" data-testid="pos-connections-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-base font-extrabold">
            <Plug size={18} className="text-cyan-400" />
            {isFr ? "Connecteurs POS universels (lecture seule)" : "Universal POS Connectors (read-only)"}
          </h3>
          <p className="text-xs text-slate-400">
            {isFr
              ? "Connectez Square POS (MVP 1) ou importez vos exports CSV / Excel / JSON sans remplacer votre caisse."
              : "Connect Square POS (MVP 1) or import CSV / Excel / JSON exports without replacing your register."}
          </p>
        </div>
        <button type="button" onClick={() => void load()} className="inline-flex items-center gap-1 rounded-xl border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-semibold hover:bg-white/10">
          <RefreshCw size={13} /> {isFr ? "Actualiser" : "Refresh"}
        </button>
      </div>

      {/* Quick actions: Square OAuth + CSV/Excel/JSON import */}
      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-2xl border border-cyan-400/25 bg-[#040d1b] p-4">
          <p className="text-xs font-bold text-cyan-200">MVP 1 — Square POS (OAuth 2.0)</p>
          <p className="mt-1 text-[11px] text-slate-400">
            {isFr ? "Lecture seule des commandes, paiements, remboursements, tables et équipes." : "Read-only access to orders, payments, refunds, tables, and staff."}
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void startSquareOAuth()}
            className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 px-3.5 py-2 text-xs font-bold text-[#04101f] hover:bg-cyan-400 disabled:opacity-50"
          >
            <ExternalLink size={13} /> {isFr ? "Connecter Square POS" : "Connect Square POS"}
          </button>
        </div>

        <div className="rounded-2xl border border-emerald-400/25 bg-[#040d1b] p-4">
          <p className="text-xs font-bold text-emerald-200">{isFr ? "Import universel CSV / Excel / JSON" : "Universal CSV / Excel / JSON Import"}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              aria-label={isFr ? "Nom de l'établissement" : "Location name"}
              className="min-w-[160px] flex-1 rounded-lg border border-white/15 bg-white/5 px-2.5 py-1.5 text-xs text-white"
            />
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl bg-emerald-500 px-3 py-1.5 text-xs font-bold text-[#04101f] hover:bg-emerald-400">
              <UploadCloud size={13} />
              <span>{isFr ? "Importer" : "Upload"}</span>
              <input
                type="file"
                accept=".csv,.xlsx,.xls,.json"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleFileUpload(f);
                  e.target.value = "";
                }}
              />
            </label>
          </div>
        </div>
      </div>

      {msg && <p className="rounded-xl border border-cyan-400/30 bg-cyan-500/10 px-3 py-2 text-xs text-cyan-100">{msg}</p>}

      {connections.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[11px] font-bold uppercase tracking-wider text-slate-400">{isFr ? "Connexions actives" : "Active connections"}</p>
          {connections.map((c) => (
            <div key={c.id} className="flex items-center justify-between rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-xs">
              <span className="flex items-center gap-2 font-semibold">
                <CheckCircle2 size={14} className="text-emerald-400" />
                {c.display_name} <span className="text-[10px] text-slate-400">({c.provider} · {c.environment})</span>
              </span>
              <span className="text-[11px] text-cyan-200">{c.records_synced} rec.</span>
            </div>
          ))}
        </div>
      )}

      {/* Honest 12-provider capability matrix */}
      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {providers.map((p) => {
          const b = statusBadge(p.effective_status);
          return (
            <div key={p.key} className="rounded-xl border border-white/10 bg-[#040d1b]/70 p-3 text-xs">
              <div className="flex items-start justify-between gap-2">
                <strong className="text-slate-100">{p.name}</strong>
                <span className={`shrink-0 rounded-full px-2 py-0.5 text-[9px] font-bold ${b.cls}`}>{b.label}</span>
              </div>
              <p className="mt-1 text-[10px] text-slate-400">{p.api_fees_note}</p>
            </div>
          );
        })}
      </div>
    </div>
  );
}
