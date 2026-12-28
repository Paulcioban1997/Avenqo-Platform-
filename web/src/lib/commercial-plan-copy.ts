import { COMMERCIAL_PREVIEW } from "./commercial-preview";

/** Commercial benefits only. Module-specific actions require selection and permission. */
export function commercialPlanCopy(locale: string) {
  const fr = locale.startsWith("fr");
  const { base, professional } = COMMERCIAL_PREVIEW;
  const num = (n: number) => new Intl.NumberFormat(locale).format(n);
  const modules = (n: number) => fr ? `${n} modules professionnels au choix` : `${n} business modules of your choice`;
  const users = (n: number) => fr ? `${n} utilisateurs inclus` : `${n} users included`;
  const credits = (n: number) => fr ? `${num(n)} crédits IA par mois` : `${num(n)} AI credits per month`;
  return [
    {
      title: fr ? "Pour les indépendants et petites entreprises" : "For independent professionals and small businesses",
      items: [modules(base.modules), users(base.maxUsers), credits(base.monthlyCredits),
        ...(fr ? ["Tableaux de bord adaptés à votre activité", "Assistance sur vos données autorisées", "Rapports et exports selon les modules", "Gestion sécurisée des accès"] : ["Dashboards tailored to your business", "Assistance with your authorized data", "Reports and exports by selected module", "Secure access management"])],
    },
    {
      title: fr ? "Pour les entreprises en croissance" : "For growing businesses",
      items: [modules(professional.modules), users(professional.maxUsers), credits(professional.monthlyCredits),
        ...(fr ? ["Espaces adaptés aux postes", "Collaboration entre équipes", "Gestion multisite", "Analyses et rapports selon les modules"] : ["Role-specific workspaces", "Team collaboration", "Multi-location management", "Analytics and reports by selected module"])],
    },
    {
      title: fr ? "Pour les organisations aux besoins avancés" : "For organizations with advanced needs",
      items: fr ? ["Tous les modules disponibles, sans plafond numérique", "Configuration de l’organisation", "Capacité d’utilisateurs personnalisée", "Crédits IA personnalisés", "Gestion des équipes et permissions", "Gestion multisite avancée"] : ["All available modules, with no numerical cap", "Organization configuration", "Custom user capacity", "Custom AI credits", "Team and permission management", "Advanced multi-location management"],
    },
  ];
}
