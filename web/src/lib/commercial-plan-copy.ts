import { COMMERCIAL_PREVIEW } from "./commercial-preview";
import { COMMERCIAL_MODULE_KEYS } from "./i18n/commercial-module-names";

export function commercialModuleCount(locale: string, cap: number | null, total: number = COMMERCIAL_MODULE_KEYS.length) {
  const fr = locale.startsWith("fr");
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  const count = num(cap === null ? total : Math.min(cap, total));
  return fr ? `${count} modules sur ${num(total)}` : `${count} of ${num(total)} modules`;
}

/** Common platform capabilities are distinct from the selected business modules. */
export function commercialPlanCopy(locale: string) {
  const fr = locale.startsWith("fr");
  const { base, professional } = COMMERCIAL_PREVIEW;
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  const users = (n: number) => fr ? `${n} utilisateurs inclus` : `${n} users included`;
  const credits = (n: number) => fr ? `${num(n)} crédits IA par mois` : `${num(n)} AI credits per month`;
  const common = fr ? ["Tableau de bord personnalisé", "Espace de travail adapté à votre activité", "Assistant intelligent sur vos données autorisées", "Rapports et exportation selon les modules choisis", "Protection des données et gestion sécurisée des accès"] : ["Personalized dashboard", "Workspace tailored to your business", "Intelligent assistant for your authorized data", "Reports and exports by selected module", "Data protection and secure access management"];
  const team = fr ? ["Espaces de travail adaptés aux postes", "Gestion des équipes et des permissions", "Collaboration entre employés", "Analyses et rapports selon les modules choisis"] : ["Role-specific workspaces", "Team and permission management", "Employee collaboration", "Analytics and reports by selected module"];
  return [
    {
      title: fr ? "Pour les indépendants et petites entreprises" : "For independent professionals and small businesses",
      moduleCount: commercialModuleCount(locale, base.modules),
      moduleSubtitle: fr ? "Au choix selon votre activité" : "Choose according to your business",
      items: [users(base.maxUsers), credits(base.monthlyCredits), fr ? "500 Go de stockage" : "500 GB of storage", ...common],
    },
    {
      title: fr ? "Pour les entreprises en croissance" : "For growing businesses",
      moduleCount: commercialModuleCount(locale, professional.modules),
      moduleSubtitle: fr ? "Au choix selon votre activité" : "Choose according to your business",
      items: [users(professional.maxUsers), credits(professional.monthlyCredits), fr ? "2 To de stockage" : "2 TB of storage", fr ? "Fonctionnalités communes du forfait Base" : "Common Base platform features", ...team],
    },
    {
      title: fr ? "Pour les organisations aux besoins avancés" : "For organizations with advanced needs",
      moduleCount: commercialModuleCount(locale, null),
      moduleSubtitle: fr ? "Accès à l’ensemble du catalogue AVENQO" : "Access to the entire AVENQO catalog",
      items: fr ? ["Fonctionnalités communes du forfait Professional", "Nombre d’utilisateurs adapté à votre organisation", "Crédits IA adaptés à votre utilisation", "Stockage adapté aux besoins de l’entreprise", "Configuration de l’organisation et des équipes", "Personnalisation des espaces professionnels", "Contrôle des accès par poste", "Capacités détaillées dans votre offre commerciale"] : ["Common Professional platform features", "User capacity tailored to your organization", "AI credits tailored to your usage", "Storage tailored to business needs", "Organization and team configuration", "Personalized workspaces", "Role-based access control", "Capacities detailed in your commercial offer"],
    },
  ];
}
