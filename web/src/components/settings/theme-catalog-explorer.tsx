"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Check, Heart, Moon, Palette, Search, Sparkles, Sun } from "lucide-react";
import {
  ALL_30_THEMES,
  getRecommendedThemes,
  DEFAULT_THEME,
  type ThemeDefinition,
} from "@/lib/themes/theme-catalog";
import { getThemeCatalogCopy, type ThemeCatalogCopy } from "@/lib/themes/theme-catalog-copy";
import {
  applyThemePreferences,
  hasPersonalTheme,
  previewPremiumTheme,
  restoreActiveTheme,
  setPersonalTheme,
  toPremiumColors,
} from "@/lib/themes/theme-runtime";
import { contrastRatio, readableText } from "@/lib/themes/theme-contrast";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { useLocale } from "@/lib/i18n/locale-context";

const CATEGORIES = ["corporate", "luxury", "tech", "creative", "nature"] as const;

type Props = {
  /** When true, also persist company branding (owner/admin branding surface). */
  syncCompanyBranding?: boolean;
  compact?: boolean;
};

function ThemeCard({
  theme,
  large = false,
  isSelected,
  isFavorite,
  copy,
  onPreview,
  onLeavePreview,
  onSelect,
  onToggleFavorite,
}: {
  theme: ThemeDefinition;
  large?: boolean;
  isSelected: boolean;
  isFavorite: boolean;
  copy: ThemeCatalogCopy;
  onPreview: (theme: ThemeDefinition) => void;
  onLeavePreview: () => void;
  onSelect: (theme: ThemeDefinition) => void;
  onToggleFavorite: (themeId: string, event: React.MouseEvent) => void;
}) {
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={() => onSelect(theme)}
        onMouseEnter={() => onPreview(theme)}
        onFocus={() => onPreview(theme)}
        onMouseLeave={onLeavePreview}
        onBlur={onLeavePreview}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            onSelect(theme);
          }
        }}
        className={`rounded-xl border text-left transition-all cursor-pointer flex flex-col justify-between ${
          large ? "p-3" : "p-2.5"
        } ${
          isSelected
            ? "bg-slate-50 dark:bg-[#111D3D] border-[#0076FF] shadow-sm ring-2 ring-[#0076FF]"
            : "bg-white dark:bg-[#0B132B]/60 border-slate-200 dark:border-white/[0.08] hover:border-slate-300"
        }`}
      >
        <div>
          <div
            className={`${large ? "h-14" : "h-10"} rounded-lg mb-2 p-1.5 flex items-start justify-between border border-white/10`}
            style={{ background: theme.preview_gradient }}
          >
            <span className="text-[9px] font-bold uppercase px-1.5 py-0.5 rounded bg-black/50 text-white">
              #{theme.number} {theme.mode === "dark" ? copy.dark : copy.light}
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label={isFavorite ? copy.favoriteRemove : copy.favoriteAdd}
                onClick={(event) => onToggleFavorite(theme.id, event)}
                className="rounded-full bg-black/40 p-1 text-white hover:bg-black/60"
              >
                <Heart className={`w-3 h-3 ${isFavorite ? "fill-rose-400 text-rose-400" : ""}`} />
              </button>
              {isSelected && <Check className="w-3.5 h-3.5 text-white" />}
            </div>
          </div>
          <h4 className={`font-bold text-slate-900 dark:text-white ${large ? "text-xs" : "text-[11px]"} truncate`}>
            {theme.name}
          </h4>
          <p className={`text-slate-500 dark:text-slate-400 ${large ? "text-[11px] line-clamp-1 mt-0.5" : "text-[10px] truncate"}`}>
            {large ? theme.description : `${theme.mode === "dark" ? copy.dark : copy.light} • ${copy.categories[theme.category] || theme.category}`}
          </p>
        </div>
        <div className="flex items-center gap-1 mt-2">
          <span className="w-2.5 h-2.5 rounded-full border border-black/20" style={{ background: theme.primary_color }} />
          <span className="w-2.5 h-2.5 rounded-full border border-black/20" style={{ background: theme.secondary_color }} />
          <span className="w-2.5 h-2.5 rounded-full border border-black/20" style={{ background: theme.accent_color }} />
        </div>
      </div>
    );
}

export function ThemeCatalogExplorer({ syncCompanyBranding = false, compact = false }: Props) {
  const { locale } = useLocale();
  const copy = useMemo(() => getThemeCatalogCopy(locale), [locale]);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState(DEFAULT_THEME.id);
  const [favorites, setFavorites] = useState<string[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [modeFilter, setModeFilter] = useState<"all" | "dark" | "light">("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [showFavoritesOnly, setShowFavoritesOnly] = useState(false);
  const [previewTheme, setPreviewTheme] = useState<ThemeDefinition>(DEFAULT_THEME);

  const load = useCallback(async () => {
    try {
      const headers = getAuthHeaders();
      const res = await apiFetch("/api/v1/theme-preferences", { headers });
      if (res.ok) {
        const data = await res.json();
        const themeId = data.theme_id || DEFAULT_THEME.id;
        const theme = ALL_30_THEMES.find((item) => item.id === themeId) || DEFAULT_THEME;
        setSelectedId(theme.id);
        setFavorites(Array.isArray(data.favorite_theme_ids) ? data.favorite_theme_ids : []);
        setPreviewTheme(theme);
        applyThemePreferences(data);
      }
    } catch {
      setErrorMessage(copy.saveFailed);
    } finally {
      setIsLoading(false);
    }
  }, [copy.saveFailed]);

  useEffect(() => {
    void load();
  }, [load]);

  const persist = async (next: { theme_id?: string; toggle_favorite?: string }): Promise<boolean> => {
    setIsSaving(true);
    setErrorMessage(null);
    try {
      const res = await apiFetch("/api/v1/theme-preferences", {
        method: "PUT",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify(next),
      });
      if (!res.ok) throw new Error("save_failed");
      const data = await res.json();
      setSelectedId(data.theme_id || selectedId);
      setFavorites(Array.isArray(data.favorite_theme_ids) ? data.favorite_theme_ids : favorites);
      setSaveSuccess(true);
      setTimeout(() => setSaveSuccess(false), 2500);

      if (syncCompanyBranding && next.theme_id) {
        const theme = ALL_30_THEMES.find((item) => item.id === next.theme_id) || DEFAULT_THEME;
        await apiFetch("/api/v1/onboarding/branding", {
          method: "PUT",
          headers: { "Content-Type": "application/json", ...getAuthHeaders() },
          body: JSON.stringify({
            theme_id: theme.id,
            primary_color: theme.primary_color,
            secondary_color: theme.secondary_color,
            accent_color: theme.accent_color,
            mode: theme.mode,
            background_style: theme.background_style,
          }),
        }).catch(() => undefined);
      }
      return true;
    } catch {
      setErrorMessage(copy.saveFailed);
      return false;
    } finally {
      setIsSaving(false);
    }
  };

  const selectedTheme = useMemo(
    () => ALL_30_THEMES.find((item) => item.id === selectedId) || DEFAULT_THEME,
    [selectedId],
  );

  const handlePreview = (theme: ThemeDefinition) => {
    setPreviewTheme(theme);
    previewPremiumTheme(toPremiumColors(theme));
  };

  const handleLeavePreview = () => {
    setPreviewTheme(selectedTheme);
    restoreActiveTheme();
  };

  const handleSelect = async (theme: ThemeDefinition) => {
    const previous = selectedTheme;
    const hadPersonal = hasPersonalTheme();
    setPreviewTheme(theme);
    setSelectedId(theme.id);
    setPersonalTheme(toPremiumColors(theme));
    const saved = await persist({ theme_id: theme.id });
    if (!saved) {
      setSelectedId(previous.id);
      setPreviewTheme(previous);
      setPersonalTheme(hadPersonal ? toPremiumColors(previous) : null);
    }
  };

  const handleToggleFavorite = (themeId: string, event: React.MouseEvent) => {
    event.stopPropagation();
    void persist({ toggle_favorite: themeId });
  };

  const recommendedThemes = useMemo(() => getRecommendedThemes(), []);
  const filteredThemes = useMemo(() => {
    return ALL_30_THEMES.filter((theme) => {
      const query = searchQuery.trim().toLowerCase();
      const matchesSearch =
        query === "" ||
        theme.name.toLowerCase().includes(query) ||
        theme.description.toLowerCase().includes(query) ||
        `#${theme.number}`.includes(query) ||
        `${theme.number}` === query;
      const matchesMode = modeFilter === "all" || theme.mode === modeFilter;
      const matchesCategory = categoryFilter === "all" || theme.category === categoryFilter;
      const matchesFavorite = !showFavoritesOnly || favorites.includes(theme.id);
      return matchesSearch && matchesMode && matchesCategory && matchesFavorite;
    });
  }, [searchQuery, modeFilter, categoryFilter, showFavoritesOnly, favorites]);

  const contrastPass = contrastRatio(readableText(previewTheme.secondary_color), previewTheme.secondary_color) >= 4.5;

  if (isLoading) {
    return <div className="p-4 text-xs text-slate-400">{copy.loading}</div>;
  }

  return (
    <div className={`space-y-6 ${compact ? "" : ""}`} data-avenqo-form>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900 dark:text-white">
            <Palette className="h-5 w-5 text-[#0076FF]" />
            <span>{copy.title}</span>
          </h2>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{copy.subtitle}</p>
          <p className="mt-1 text-[11px] text-slate-400">{copy.personalNote}</p>
        </div>
        <div
          className="min-w-[220px] rounded-xl border border-slate-200 p-3 dark:border-white/10"
          style={{ background: previewTheme.preview_gradient }}
          data-avenqo-card
        >
          <div className="text-[10px] font-bold uppercase tracking-wide text-white/90">{copy.preview}</div>
          <div className="mt-1 text-sm font-semibold text-white drop-shadow">{previewTheme.name}</div>
          <div className="mt-2 flex gap-2">
            <div className="h-8 flex-1 rounded-md bg-white/15 backdrop-blur" data-avenqo-chart />
            <div className="h-8 w-10 rounded-md" style={{ background: previewTheme.primary_color }} />
            <div className="h-8 w-10 rounded-md" style={{ background: previewTheme.accent_color }} />
          </div>
          {contrastPass && (
            <div className="mt-2 text-[10px] font-medium text-emerald-100">{copy.contrastOk}</div>
          )}
        </div>
      </div>

      {saveSuccess && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800 dark:border-emerald-800/40 dark:bg-emerald-950/30 dark:text-emerald-300">
          {copy.saved}
        </div>
      )}
      {errorMessage && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800 dark:border-rose-800/40 dark:bg-rose-950/30 dark:text-rose-300">
          {errorMessage}
        </div>
      )}
      {isSaving && <div className="text-xs text-slate-400">{copy.saving}</div>}

      <div className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-400">
            <Sparkles className="h-3.5 w-3.5 text-amber-400" />
            {copy.recommended}
            <span className="rounded-full border border-blue-500/20 bg-blue-500/10 px-2 py-0.5 text-[10px] font-semibold text-[#0076FF]">
              {copy.recommendedBadge}
            </span>
          </span>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {recommendedThemes.map((theme) => (
            <ThemeCard key={theme.id} theme={theme} large isSelected={selectedId === theme.id} isFavorite={favorites.includes(theme.id)} copy={copy} onPreview={handlePreview} onLeavePreview={handleLeavePreview} onSelect={(item) => void handleSelect(item)} onToggleFavorite={handleToggleFavorite} />
          ))}
        </div>
      </div>

      <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-white/[0.08]">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">{copy.explorer}</h3>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">{copy.explorerHint}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder={copy.searchPlaceholder}
                className="w-44 rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-[#0076FF] dark:border-white/10 dark:bg-slate-900 dark:text-white"
              />
            </div>
            <div className="flex items-center rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-[11px] dark:border-white/10 dark:bg-slate-900/60">
              {(["all", "dark", "light"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setModeFilter(mode)}
                  className={`flex items-center gap-1 rounded-md px-2 py-1 font-medium cursor-pointer ${
                    modeFilter === mode ? "bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-white" : "text-slate-400"
                  }`}
                >
                  {mode === "dark" ? <Moon className="h-3 w-3" /> : null}
                  {mode === "light" ? <Sun className="h-3 w-3" /> : null}
                  {mode === "all" ? copy.all : mode === "dark" ? copy.dark : copy.light}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => setShowFavoritesOnly((value) => !value)}
              className={`flex items-center gap-1 rounded-lg border px-2 py-1.5 text-[11px] font-semibold cursor-pointer ${
                showFavoritesOnly
                  ? "border-rose-300 bg-rose-50 text-rose-700 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-300"
                  : "border-slate-200 text-slate-500 dark:border-white/10 dark:text-slate-400"
              }`}
            >
              <Heart className={`h-3 w-3 ${showFavoritesOnly ? "fill-current" : ""}`} />
              {copy.favorites}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap gap-1.5">
          <button
            type="button"
            onClick={() => setCategoryFilter("all")}
            className={`rounded-full px-2.5 py-1 text-[11px] font-semibold cursor-pointer ${
              categoryFilter === "all"
                ? "bg-[#0076FF] text-white"
                : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
            }`}
          >
            {copy.categoryAll}
          </button>
          {CATEGORIES.map((category) => (
            <button
              key={category}
              type="button"
              onClick={() => setCategoryFilter(category)}
              className={`rounded-full px-2.5 py-1 text-[11px] font-semibold cursor-pointer ${
                categoryFilter === category
                  ? "bg-[#0076FF] text-white"
                  : "bg-slate-100 text-slate-600 dark:bg-white/5 dark:text-slate-300"
              }`}
            >
              {copy.categories[category]}
            </button>
          ))}
        </div>

        {showFavoritesOnly && favorites.length === 0 ? (
          <p className="text-xs text-slate-400">{copy.favoritesEmpty}</p>
        ) : filteredThemes.length === 0 ? (
          <p className="text-xs text-slate-400">{copy.noResults}</p>
        ) : (
          <div className="grid max-h-[420px] grid-cols-2 gap-2.5 overflow-y-auto pr-1 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6" data-avenqo-viewer>
            {filteredThemes.map((theme) => (
              <ThemeCard key={theme.id} theme={theme} isSelected={selectedId === theme.id} isFavorite={favorites.includes(theme.id)} copy={copy} onPreview={handlePreview} onLeavePreview={handleLeavePreview} onSelect={(item) => void handleSelect(item)} onToggleFavorite={handleToggleFavorite} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
