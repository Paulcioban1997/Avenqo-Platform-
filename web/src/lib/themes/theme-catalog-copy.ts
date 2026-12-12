import { getApplicationCatalog } from "@/lib/i18n/generated-app-catalogs";

export type ThemeCatalogCopy = {
  title: string;
  subtitle: string;
  recommended: string;
  recommendedBadge: string;
  explorer: string;
  explorerHint: string;
  searchPlaceholder: string;
  all: string;
  dark: string;
  light: string;
  favorites: string;
  favoritesEmpty: string;
  categoryAll: string;
  categories: Record<string, string>;
  selected: string;
  preview: string;
  saving: string;
  saved: string;
  favoriteAdd: string;
  favoriteRemove: string;
  personalNote: string;
  contrastOk: string;
  noResults: string;
  loading: string;
  saveFailed: string;
};

const FALLBACK_EN: ThemeCatalogCopy = {
  title: "Premium visual themes",
  subtitle: "Browse all 30 official Avenqo universes. Preview instantly, save favorites, and apply across your workspace.",
  recommended: "Top 5 recommended",
  recommendedBadge: "Diversity & prestige",
  explorer: "Explore the 30 Avenqo universes",
  explorerHint: "Unlimited access to the full official catalog (30 available).",
  searchPlaceholder: "Search name, #…",
  all: "All",
  dark: "Dark",
  light: "Light",
  favorites: "Favorites",
  favoritesEmpty: "Star themes to pin them here.",
  categoryAll: "All styles",
  categories: {
    corporate: "Corporate",
    luxury: "Luxury",
    tech: "Tech",
    creative: "Creative",
    nature: "Nature",
  },
  selected: "Selected",
  preview: "Live preview",
  saving: "Saving…",
  saved: "Theme saved for your account.",
  favoriteAdd: "Add to favorites",
  favoriteRemove: "Remove from favorites",
  personalNote: "This choice is personal to your account. Company branding remains the organization default.",
  contrastOk: "WCAG AA contrast verified",
  noResults: "No themes match these filters.",
  loading: "Loading themes…",
  saveFailed: "An unexpected error occurred. Your theme was not saved.",
};

const FALLBACK_FR: ThemeCatalogCopy = {
  title: "Thèmes visuels premium",
  subtitle: "Parcourez les 30 univers officiels Avenqo. Prévisualisez instantanément, enregistrez des favoris et appliquez-les à votre espace.",
  recommended: "Top 5 recommandés",
  recommendedBadge: "Diversité & prestige",
  explorer: "Explorer les 30 univers Avenqo",
  explorerHint: "Accès illimité à l'intégralité du catalogue officiel (30 disponibles).",
  searchPlaceholder: "Rechercher nom, #…",
  all: "Tous",
  dark: "Sombre",
  light: "Clair",
  favorites: "Favoris",
  favoritesEmpty: "Marquez des thèmes d'une étoile pour les épingler ici.",
  categoryAll: "Tous les styles",
  categories: {
    corporate: "Corporate",
    luxury: "Luxe",
    tech: "Tech",
    creative: "Créatif",
    nature: "Nature",
  },
  selected: "Sélectionné",
  preview: "Aperçu en direct",
  saving: "Enregistrement…",
  saved: "Thème enregistré pour votre compte.",
  favoriteAdd: "Ajouter aux favoris",
  favoriteRemove: "Retirer des favoris",
  personalNote: "Ce choix est personnel à votre compte. L'identité de marque entreprise reste le défaut organisationnel.",
  contrastOk: "Contraste WCAG AA vérifié",
  noResults: "Aucun thème ne correspond à ces filtres.",
  loading: "Chargement des thèmes…",
  saveFailed: "Une erreur inattendue est survenue. Votre thème n'a pas été enregistré.",
};

export function getThemeCatalogCopy(locale: string): ThemeCatalogCopy {
  const company = getApplicationCatalog(locale)?.company as Record<string, unknown> | undefined;
  const base = locale.toLowerCase().startsWith("fr") ? FALLBACK_FR : FALLBACK_EN;
  if (!company) return base;
  const pick = (key: string, fallback: string) => {
    const value = company[`themeCatalog${key}`];
    return typeof value === "string" && value.length > 0 ? value : fallback;
  };
  return {
    title: pick("Title", base.title),
    subtitle: pick("Subtitle", base.subtitle),
    recommended: pick("Recommended", base.recommended),
    recommendedBadge: pick("RecommendedBadge", base.recommendedBadge),
    explorer: pick("Explorer", base.explorer),
    explorerHint: pick("ExplorerHint", base.explorerHint),
    searchPlaceholder: pick("SearchPlaceholder", base.searchPlaceholder),
    all: pick("All", base.all),
    dark: pick("Dark", base.dark),
    light: pick("Light", base.light),
    favorites: pick("Favorites", base.favorites),
    favoritesEmpty: pick("FavoritesEmpty", base.favoritesEmpty),
    categoryAll: pick("CategoryAll", base.categoryAll),
    categories: {
      corporate: pick("CatCorporate", base.categories.corporate),
      luxury: pick("CatLuxury", base.categories.luxury),
      tech: pick("CatTech", base.categories.tech),
      creative: pick("CatCreative", base.categories.creative),
      nature: pick("CatNature", base.categories.nature),
    },
    selected: pick("Selected", base.selected),
    preview: pick("Preview", base.preview),
    saving: pick("Saving", base.saving),
    saved: pick("Saved", base.saved),
    favoriteAdd: pick("FavoriteAdd", base.favoriteAdd),
    favoriteRemove: pick("FavoriteRemove", base.favoriteRemove),
    personalNote: pick("PersonalNote", base.personalNote),
    contrastOk: pick("ContrastOk", base.contrastOk),
    noResults: pick("NoResults", base.noResults),
    loading: pick("Loading", base.loading),
    saveFailed: pick("SaveFailed", typeof company.connectionsGenericError === "string" && company.connectionsGenericError ? company.connectionsGenericError : base.saveFailed),
  };
}
