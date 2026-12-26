"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Download,
  FileText,
  Image as ImageIcon,
  RefreshCw,
  Sparkles,
  Video,
  AlertCircle,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";
import { isAnyModuleActive } from "@/lib/modules/entitlements-check";

interface MediaItem {
  id: string;
  kind: string;
  prompt: string;
  output_text: string;
  provider: string;
  credits_used: number;
  created_at: string | null;
}

const KINDS = [
  { id: "marketing_text", fr: "Texte marketing", en: "Marketing copy" },
  { id: "social_post", fr: "Publication sociale", en: "Social post" },
  { id: "email_campaign", fr: "Courriel client", en: "Customer email" },
  { id: "product_description", fr: "Fiche produit", en: "Product description" },
] as const;

export function MediaView() {
  const { locale } = useLocale();
  const isFr = locale.startsWith("fr");
  const [mediaEntitled, setMediaEntitled] = useState<boolean>(true);

  const [items, setItems] = useState<MediaItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<string>("marketing_text");
  const [filterKind, setFilterKind] = useState<string>("all");
  const [prompt, setPrompt] = useState("");
  const [generating, setGenerating] = useState(false);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const active = await isAnyModuleActive(["media", "marketing"]);
      if (!active) {
        setMediaEntitled(false);
        return;
      }
      setMediaEntitled(true);
      const res = await apiFetch("/api/v1/media/generations");
      if (!res.ok) {
        const j = await res.json().catch(() => null);
        throw new Error(j?.detail?.detail || j?.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      setItems(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : isFr ? "Historique indisponible." : "History unavailable.");
    } finally {
      setLoading(false);
    }
  }, [isFr]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (prompt.trim().length < 8) {
      setError(isFr ? "Veuillez saisir au moins 8 caractères." : "Please enter at least 8 characters.");
      return;
    }
    setGenerating(true);
    setError(null);
    try {
      const res = await apiFetch("/api/v1/media/generations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt: prompt.trim(), kind, period: "all" }),
      });
      if (!res.ok) {
        const j = await res.json().catch(() => null);
        throw new Error(
          typeof j?.detail === "string"
            ? j.detail
            : j?.detail?.detail || (isFr ? "Génération indisponible." : "Generation unavailable."),
        );
      }
      setPrompt("");
      await loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : isFr ? "Génération échouée." : "Generation failed.");
    } finally {
      setGenerating(false);
    }
  };

  const downloadText = (item: MediaItem) => {
    const blob = new Blob([item.output_text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `avenqo-media-${item.id.slice(0, 8)}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const visibleItems = filterKind === "all" ? items : items.filter((i) => i.kind === filterKind);
  const totalCredits = items.reduce((s, i) => s + (i.credits_used || 0), 0);

  if (!mediaEntitled) {
    return (
      <div className="space-y-6">
        <div className="rounded-3xl border border-slate-200 bg-white p-8 text-center dark:border-cyan-400/20 dark:bg-[#07152a]">
          <Sparkles className="mx-auto h-10 w-10 text-cyan-400" />
          <h1 className="mt-4 text-2xl font-extrabold text-slate-900 dark:text-white">
            {isFr ? "Module Médias non activé" : "Media module not active"}
          </h1>
          <p className="mx-auto mt-2 max-w-xl text-sm text-slate-500 dark:text-slate-300">
            {isFr
              ? "Activez le module Médias ou Marketing dans vos modules pour créer et organiser vos textes marketing basés sur vos données autorisées."
              : "Activate the Media or Marketing module to create and organize marketing copy grounded in your authorized data."}
          </p>
          <Link
            href="/workspace/modules"
            className="mt-5 inline-flex items-center rounded-xl bg-[#0076FF] px-4 py-2.5 text-sm font-bold text-white hover:bg-blue-600"
          >
            {isFr ? "Gérer mes modules" : "Manage modules"}
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-slate-200 bg-white p-6 dark:border-cyan-400/20 dark:bg-[#07152a]">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-cyan-500/10 px-3 py-1 text-[11px] font-bold uppercase tracking-wider text-cyan-600 dark:text-cyan-300">
            <Sparkles size={13} />
            {isFr ? "Studio Médias" : "Media Studio"}
          </span>
          <h1 className="mt-2 text-2xl font-extrabold text-slate-900 dark:text-white">
            {isFr ? "Médias & Contenus" : "Media & Content"}
          </h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-300">
            {isFr
              ? "Générez, organisez et téléchargez vos textes professionnels à partir des données réelles de votre entreprise."
              : "Generate, organize, and download business copy grounded in your real company data."}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs dark:border-white/10">
            <span className="block text-slate-500">{isFr ? "Contenus" : "Items"}</span>
            <strong className="text-base">{items.length}</strong>
          </div>
          <div className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs dark:border-white/10">
            <span className="block text-slate-500">{isFr ? "Crédits consommés" : "Credits used"}</span>
            <strong className="text-base">{totalCredits}</strong>
          </div>
          <button
            type="button"
            onClick={() => void loadHistory()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold hover:bg-slate-50 dark:border-white/10 dark:hover:bg-white/5"
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            {isFr ? "Actualiser" : "Refresh"}
          </button>
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-2xl border border-emerald-400/30 bg-emerald-500/5 p-4 text-xs">
          <div className="flex items-center gap-2 font-bold text-emerald-700 dark:text-emerald-300">
            <FileText size={15} />
            {isFr ? "Génération texte IA — Opérationnelle" : "AI text generation — Operational"}
          </div>
          <p className="mt-1 text-slate-600 dark:text-slate-300">
            {isFr ? "Connectée à la passerelle multi-fournisseurs AVENQO avec suivi réel des crédits." : "Connected to the AVENQO multi-provider gateway with real credit tracking."}
          </p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs dark:border-white/10 dark:bg-white/[0.02]">
          <div className="flex items-center gap-2 font-bold text-slate-700 dark:text-slate-200">
            <ImageIcon size={15} />
            {isFr ? "Génération d'images — Non configurée" : "Image generation — Not configured"}
          </div>
          <p className="mt-1 text-slate-500">
            {isFr ? "Aucun fournisseur image externe actif. Aucun crédit facturé." : "No external image provider enabled. Zero credits charged."}
          </p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 text-xs dark:border-white/10 dark:bg-white/[0.02]">
          <div className="flex items-center gap-2 font-bold text-slate-700 dark:text-slate-200">
            <Video size={15} />
            {isFr ? "Génération vidéo — Non configurée" : "Video generation — Not configured"}
          </div>
          <p className="mt-1 text-slate-500">
            {isFr ? "Aucun fournisseur vidéo externe actif. Aucun crédit facturé." : "No external video provider enabled. Zero credits charged."}
          </p>
        </div>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
        <h2 className="text-base font-bold text-slate-900 dark:text-white">
          {isFr ? "Créer un nouveau contenu texte" : "Create new text content"}
        </h2>
        <form onSubmit={handleGenerate} className="mt-4 space-y-3">
          <div className="flex flex-wrap gap-2">
            {KINDS.map((k) => (
              <button
                key={k.id}
                type="button"
                onClick={() => setKind(k.id)}
                className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                  kind === k.id
                    ? "bg-[#0076FF] text-white"
                    : "border border-slate-200 text-slate-600 dark:border-white/10 dark:text-slate-300"
                }`}
              >
                {isFr ? k.fr : k.en}
              </button>
            ))}
          </div>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={3}
            placeholder={
              isFr
                ? "Ex. : Rédige une publication pour promouvoir nos produits phares du trimestre..."
                : "E.g. Write a post promoting our top products this quarter..."
            }
            className="w-full rounded-xl border border-slate-200 bg-transparent p-3 text-sm dark:border-white/15"
            minLength={8}
            maxLength={4000}
            required
          />
          {error && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
              <AlertCircle size={14} />
              {error}
            </div>
          )}
          <button
            type="submit"
            disabled={generating}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white disabled:opacity-60"
          >
            <Sparkles size={14} />
            {generating ? (isFr ? "Génération en cours…" : "Generating…") : isFr ? "Générer le contenu" : "Generate content"}
          </button>
        </form>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-cyan-400/20 dark:bg-[#07152a]">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-bold text-slate-900 dark:text-white">
            {isFr ? "Historique des contenus" : "Content history"}
          </h2>
          <select
            value={filterKind}
            onChange={(e) => setFilterKind(e.target.value)}
            aria-label={isFr ? "Filtrer par type" : "Filter by type"}
            className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs dark:border-white/10 dark:bg-[#0b192a]"
          >
            <option value="all">{isFr ? "Tous les types" : "All types"}</option>
            {KINDS.map((k) => (
              <option key={k.id} value={k.id}>{isFr ? k.fr : k.en}</option>
            ))}
          </select>
        </div>
        {loading ? (
          <p className="text-sm text-slate-500">{isFr ? "Chargement…" : "Loading…"}</p>
        ) : visibleItems.length === 0 ? (
          <p className="text-sm text-slate-500">{isFr ? "Aucun contenu généré pour le moment." : "No content generated yet."}</p>
        ) : (
          <div className="space-y-3">
            {visibleItems.map((item) => (
              <article key={item.id} className="rounded-xl border border-slate-200 p-4 dark:border-white/10">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full bg-cyan-500/10 px-2.5 py-0.5 font-bold text-cyan-700 dark:text-cyan-300">
                      {item.kind}
                    </span>
                    <span>{item.provider}</span>
                    <span>· {item.credits_used} {isFr ? "crédit(s)" : "credit(s)"}</span>
                    {item.created_at && (
                      <span>· {new Date(item.created_at).toLocaleString(locale)}</span>
                    )}
                  </div>
                  <button
                    type="button"
                    onClick={() => downloadText(item)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50 dark:border-white/10 dark:text-slate-200 dark:hover:bg-white/5"
                  >
                    <Download size={12} />
                    {isFr ? "Télécharger .txt" : "Download .txt"}
                  </button>
                </div>
                <p className="mt-2 text-xs font-semibold text-slate-600 dark:text-slate-300">{item.prompt}</p>
                <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-sans text-xs text-slate-800 dark:bg-black/30 dark:text-slate-100">
                  {item.output_text}
                </pre>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
