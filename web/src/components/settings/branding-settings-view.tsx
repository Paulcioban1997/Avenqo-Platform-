"use client";

import React, { useState, useEffect, useRef } from "react";
import {
  Palette,
  Upload,
  RotateCcw,
  Save,
  CheckCircle2,
} from "lucide-react";
import {
  DEFAULT_THEME,
} from "@/lib/themes/theme-catalog";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { ThemeCatalogExplorer } from "@/components/settings/theme-catalog-explorer";

export function BrandingSettingsView() {
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const logoInputRef = useRef<HTMLInputElement>(null);
  const emblemInputRef = useRef<HTMLInputElement>(null);

  const [designState, setDesignState] = useState({
    theme_id: DEFAULT_THEME.id,
    primary_color: DEFAULT_THEME.primary_color,
    secondary_color: DEFAULT_THEME.secondary_color,
    accent_color: DEFAULT_THEME.accent_color,
    mode: DEFAULT_THEME.mode as "dark" | "light",
    background_style: DEFAULT_THEME.background_style,
    company_logo_url: "",
    company_emblem_url: "",
    logo_placement: "both" as "header" | "sidebar" | "both",
    display_name: "",
  });

  const fetchBranding = async () => {
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/onboarding/branding", { headers });
      if (res.ok) {
        const data = await res.json();
        setDesignState({
          theme_id: data.theme_id || DEFAULT_THEME.id,
          primary_color: data.primary_color || DEFAULT_THEME.primary_color,
          secondary_color: data.secondary_color || DEFAULT_THEME.secondary_color,
          accent_color: data.accent_color || DEFAULT_THEME.accent_color,
          mode: data.mode || DEFAULT_THEME.mode,
          background_style: data.background_style || DEFAULT_THEME.background_style,
          company_logo_url: data.company_logo_url || "",
          company_emblem_url: data.company_emblem_url || "",
          logo_placement: data.logo_placement === "header" || data.logo_placement === "sidebar" ? data.logo_placement : "both",
          display_name: data.display_name || "",
        });
        window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: data }));
      }
    } catch (err) {
      console.error("Erreur de chargement de la marque:", err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    void fetchBranding();
  }, []);

  const brandingHeaders = () => ({ "Content-Type": "application/json", ...getAuthHeaders() });

  const persistDesign = async (next: typeof designState) => {
    setIsSaving(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch("/api/v1/onboarding/branding", {
        method: "PUT",
        headers: brandingHeaders(),
        body: JSON.stringify(next),
      });
      if (!res.ok) throw new Error("Erreur lors de l'enregistrement de l'apparence.");
      const saved = await res.json();
      window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: saved }));
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err: any) {
      setErrorMessage(err.message || "Erreur d'enregistrement.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>, field: "company_logo_url" | "company_emblem_url") => {
    const file = e.target.files?.[0];
    if (!file) return;

    if (file.size > 5 * 1024 * 1024) {
      setErrorMessage("L'image ne doit pas dépasser 5 Mo.");
      return;
    }

    setErrorMessage(null);
    try {
      const body = new FormData();
      body.append("file", file);
      const kind = field === "company_emblem_url" ? "emblem" : "logo";

      const res = await apiFetch(`/api/v1/onboarding/upload-asset?kind=${kind}`, {
        method: "POST",
        headers: getAuthHeaders(),
        body,
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => null);
        throw new Error(errData?.detail || errData?.error?.message || "Échec du téléversement");
      }

      const resData = await res.json();
      const next = { ...designState, [field]: resData.asset_url };
      setDesignState(next);
      await persistDesign(next);
    } catch (err: any) {
      setErrorMessage(err.message || "Erreur de téléversement");
    } finally {
      e.target.value = "";
    }
  };

  const handleDeleteLogo = async (field: "company_logo_url" | "company_emblem_url") => {
    const kind = field === "company_emblem_url" ? "emblem" : "logo";
    setIsSaving(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch(`/api/v1/onboarding/company-logo?kind=${kind}`, {
        method: "DELETE",
        headers: getAuthHeaders(),
      });
      if (!res.ok) throw new Error("Impossible de supprimer l'image.");
      const next = { ...designState, [field]: "" };
      setDesignState(next);
      window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: next }));
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 3000);
    } catch (err: any) {
      setErrorMessage(err.message || "Erreur lors de la suppression.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleSave = async () => {
    setIsSaving(true);
    setSaveSuccess(false);
    setErrorMessage(null);
    window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: designState }));
    try {
      const res = await apiFetch("/api/v1/onboarding/branding", {
        method: "PUT",
        headers: brandingHeaders(),
        body: JSON.stringify(designState),
      });
      if (res.ok) {
        const saved = await res.json();
        window.dispatchEvent(new CustomEvent("avenqo-branding", { detail: saved }));
        setSaveSuccess(true);
        setTimeout(() => setSaveSuccess(false), 3000);
      } else {
        throw new Error("Erreur lors de l'enregistrement de l'apparence.");
      }
    } catch (err: any) {
      setErrorMessage(err.message || "Erreur d'enregistrement.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = async () => {
    setIsSaving(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch("/api/v1/onboarding/branding", {
        method: "PUT",
        headers: brandingHeaders(),
        body: JSON.stringify({ reset: true }),
      });
      if (res.ok) {
        await fetchBranding();
        setSaveSuccess(true);
        setTimeout(() => setSaveSuccess(false), 3000);
      }
    } catch (err: any) {
      setErrorMessage(err.message || "Erreur lors de la réinitialisation.");
    } finally {
      setIsSaving(false);
    }
  };

  if (isLoading) {
    return <div className="text-xs text-slate-400 p-4">Chargement de la personnalisation…</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
            <Palette className="w-5 h-5 text-[#0076FF]" />
            <span>Apparence et Identité de Marque</span>
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Personnalisez le thème (30 univers officiels), les couleurs et les logos de votre espace locataire exclusif.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => void handleReset()}
            disabled={isSaving}
            className="px-3 py-1.5 rounded-xl border border-slate-200 dark:border-white/10 hover:bg-slate-100 dark:hover:bg-white/[0.04] text-xs font-semibold text-slate-600 dark:text-slate-300 flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Réinitialiser</span>
          </button>

          <button
            type="button"
            onClick={() => void handleSave()}
            disabled={isSaving}
            className="px-4 py-1.5 rounded-xl bg-[#0076FF] hover:bg-blue-600 text-xs font-bold text-white shadow-xs flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
          >
            <Save className="w-3.5 h-3.5" />
            <span>{isSaving ? "Enregistrement…" : "Enregistrer"}</span>
          </button>
        </div>
      </div>

      {saveSuccess && (
        <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/40 text-xs text-emerald-800 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Apparence mise à jour et appliquée avec succès à votre espace entreprise.</span>
        </div>
      )}

      {errorMessage && (
        <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-800/40 text-xs text-rose-800 dark:text-rose-300">
          {errorMessage}
        </div>
      )}

      <ThemeCatalogExplorer syncCompanyBranding />

      {/* Colors & Logo Controls */}
      <div className="bg-slate-50 dark:bg-[#0B132B]/60 border border-slate-200 dark:border-white/[0.08] rounded-2xl p-5 space-y-5">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label htmlFor="branding_primary_color" className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Couleur Principale
            </label>
            <div className="flex items-center gap-2">
              <input
                id="branding_primary_color"
                type="color"
                value={designState.primary_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, primary_color: e.target.value }))}
                className="w-8 h-8 rounded-lg bg-transparent border border-slate-300 dark:border-white/20 cursor-pointer"
              />
              <input
                type="text"
                value={designState.primary_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, primary_color: e.target.value }))}
                className="flex-1 px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-white/10 text-xs text-slate-900 dark:text-white font-mono"
              />
            </div>
          </div>

          <div>
            <label htmlFor="branding_secondary_color" className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Couleur Secondaire
            </label>
            <div className="flex items-center gap-2">
              <input
                id="branding_secondary_color"
                type="color"
                value={designState.secondary_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, secondary_color: e.target.value }))}
                className="w-8 h-8 rounded-lg bg-transparent border border-slate-300 dark:border-white/20 cursor-pointer"
              />
              <input
                type="text"
                value={designState.secondary_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, secondary_color: e.target.value }))}
                className="flex-1 px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-white/10 text-xs text-slate-900 dark:text-white font-mono"
              />
            </div>
          </div>

          <div>
            <label htmlFor="branding_accent_color" className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Couleur d&apos;Accent
            </label>
            <div className="flex items-center gap-2">
              <input
                id="branding_accent_color"
                type="color"
                value={designState.accent_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, accent_color: e.target.value }))}
                className="w-8 h-8 rounded-lg bg-transparent border border-slate-300 dark:border-white/20 cursor-pointer"
              />
              <input
                type="text"
                value={designState.accent_color}
                onChange={(e) => setDesignState((prev) => ({ ...prev, accent_color: e.target.value }))}
                className="flex-1 px-3 py-1.5 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-white/10 text-xs text-slate-900 dark:text-white font-mono"
              />
            </div>
          </div>
        </div>

        <div className="pt-4 border-t border-slate-200 dark:border-white/[0.08]">
          <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5" htmlFor="logo-placement">
            Emplacement du logo
          </label>
          <select
            id="logo-placement"
            value={designState.logo_placement}
            onChange={(event) => {
              const logo_placement: "header" | "sidebar" | "both" = event.target.value === "header" || event.target.value === "sidebar" ? event.target.value : "both";
              const next = { ...designState, logo_placement };
              setDesignState(next);
              void persistDesign(next);
            }}
            className="w-full max-w-xs px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-white/[0.04] text-xs"
          >
            <option value="both">En-tête et barre latérale</option>
            <option value="header">En-tête seulement</option>
            <option value="sidebar">Barre latérale seulement</option>
          </select>
        </div>

        <div className="pt-4 border-t border-slate-200 dark:border-white/[0.08] grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Logo de l&apos;entreprise
            </label>
            <div className="flex items-center gap-3">
              <input
                type="file"
                ref={logoInputRef}
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => void handleFileUpload(e, "company_logo_url")}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => logoInputRef.current?.click()}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-white/[0.04] text-xs font-semibold text-slate-700 dark:text-white flex items-center gap-2 cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5 text-[#0076FF]" />
                <span>Téléverser logo</span>
              </button>
              {designState.company_logo_url && (
                <>
                  <img
                    src={designState.company_logo_url}
                    alt="Logo"
                    className="w-8 h-8 rounded-lg object-contain border border-slate-200 dark:border-white/10 p-0.5"
                  />
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => void handleDeleteLogo("company_logo_url")}
                    className="px-2.5 py-1.5 rounded-lg border border-rose-300/60 dark:border-rose-500/40 text-xs font-semibold text-rose-600 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/10 cursor-pointer disabled:opacity-50"
                  >
                    Supprimer le logo
                  </button>
                </>
              )}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1.5">
              Emblème / Favicon
            </label>
            <div className="flex items-center gap-3">
              <input
                type="file"
                ref={emblemInputRef}
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => void handleFileUpload(e, "company_emblem_url")}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => emblemInputRef.current?.click()}
                className="px-3 py-2 rounded-xl border border-slate-200 dark:border-white/10 bg-white dark:bg-white/[0.04] text-xs font-semibold text-slate-700 dark:text-white flex items-center gap-2 cursor-pointer"
              >
                <Upload className="w-3.5 h-3.5 text-purple-400" />
                <span>Téléverser emblème</span>
              </button>
              {designState.company_emblem_url && (
                <img
                  src={designState.company_emblem_url}
                  alt="Emblème"
                  className="w-8 h-8 rounded-lg object-contain border border-slate-200 dark:border-white/10 p-0.5"
                />
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
