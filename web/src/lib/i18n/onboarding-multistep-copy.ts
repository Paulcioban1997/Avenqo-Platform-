import type { LocaleCode } from "./types";
import { globalV3Text } from "./global-v3-copy";

export interface OnboardingMultistepCopy {
  steps: {
    company: string;
    modules: string;
    design: string;
    preview: string;
    contracts: string;
    subscription: string;
    checkout: string;
    complete: string;
  };
  navigation: {
    back: string;
    continue: string;
    saveAndContinue: string;
    saving: string;
    saved: string;
    stepOf: string; // "Étape {current} sur {total}"
    goToDashboard: string;
  };
  company: {
    title: string;
    subtitle: string;
    commercialName: string;
    legalName: string;
    country: string;
    region: string;
    timezone: string;
    industry: string;
    teamSize: string;
    website: string;
    description: string;
    repFirstName: string;
    repLastName: string;
    repTitle: string;
  };
  modules: {
    title: string;
    subtitle: string;
    centralAiNotice: string;
    limitNoticeBase: string;
    limitNoticePro: string;
    selectedCount: string;
  };
  design: {
    title: string;
    subtitle: string;
    candidateThemesTitle: string;
    approvedPresetsTitle: string;
    recommendedBadge: string;
    availableCount: string;
    searchPlaceholder: string;
    filterAll: string;
    filterDark: string;
    filterLight: string;
    customColors: string;
    primaryColor: string;
    secondaryColor: string;
    accentColor: string;
    modeDark: string;
    modeLight: string;
    uploadLogo: string;
    uploadEmblem: string;
    resetTheme: string;
  };
  preview: {
    title: string;
    subtitle: string;
    bannerNotice: string;
    editDesign: string;
    proceedToContracts: string;
  };
  contracts: {
    title: string;
    subtitle: string;
    tos: string;
    saasAgreement: string;
    privacyDpa: string;
    nda: string;
    acceptLabel: string;
    marketingConsent: string;
  };
  subscription: {
    title: string;
    subtitle: string;
    planBase: string;
    planPro: string;
    planEnterprise: string;
    priceCad: string;
    priceUsd: string;
    monthlyCredits: string;
    modulesIncluded: string;
    contactSales: string;
  };
  checkout: {
    title: string;
    subtitle: string;
    secureStripeNotice: string;
    payWithStripe: string;
    simulatedSuccessNotice: string;
  };
  complete: {
    title: string;
    subtitle: string;
    readyNotice: string;
    recapTitle: string;
  };
}

export const ONBOARDING_MULTISTEP_COPY: Record<string, OnboardingMultistepCopy> = {
  fr: {
    steps: {
      company: "Entreprise",
      modules: "Modules",
      design: "Personnalisation",
      preview: "Aperçu",
      contracts: "Contrats",
      subscription: "Abonnement",
      checkout: "Paiement",
      complete: "Activation",
    },
    navigation: {
      back: "Précédent",
      continue: "Continuer",
      saveAndContinue: "Enregistrer & Continuer",
      saving: "Enregistrement…",
      saved: "Enregistré automatiquement",
      stepOf: "Étape {current} sur {total}",
      goToDashboard: "Accéder à mon espace Avenqo",
    },
    company: {
      title: "Bienvenue sur Avenqo — Identité de l'entreprise",
      subtitle: "Configurez l'environnement exclusif et sécurisé de votre société en quelques minutes.",
      commercialName: "Nom commercial de l'entreprise",
      legalName: "Dénomination légale officielle (si différente)",
      country: "Pays du siège social",
      region: "Province / Région",
      timezone: "Fuseau horaire d'exploitation",
      industry: "Secteur d'activité principal",
      teamSize: "Taille de l'équipe",
      website: "Site Web (facultatif)",
      description: "Description et objectifs stratégiques",
      repFirstName: "Prénom du représentant autorisé",
      repLastName: "Nom de famille",
      repTitle: "Fonction / Titre (ex. Président, Directeur)",
    },
    modules: {
      title: "Choix de vos Modules & Intelligence Métier",
      subtitle: "Sélectionnez les capacités opérationnelles actives pour votre organisation.",
      centralAiNotice: "Central AI est inclus sans frais additionnels comme socle transversal d'intelligence.",
      limitNoticeBase: "Plan Base : jusqu'à 2 modules inclus.",
      limitNoticePro: "Plan Professional : jusqu'à 5 modules inclus avec crédits étendus.",
      selectedCount: "modules sélectionnés",
    },
    design: {
      title: "Choisissez votre univers Avenqo",
      subtitle: "Découvrez les styles recommandés ou explorez librement les 30 thèmes.",
      candidateThemesTitle: "Explorer les 30 thèmes disponibles",
      approvedPresetsTitle: "Les 5 styles recommandés pour votre entreprise",
      recommendedBadge: "Recommandé",
      availableCount: "30 disponibles",
      searchPlaceholder: "Rechercher parmi les 30 thèmes...",
      filterAll: "Tous les modes",
      filterDark: "Sombre",
      filterLight: "Clair",
      customColors: "Studio de Personnalisation & Identité de Marque",
      primaryColor: "Couleur principale",
      secondaryColor: "Couleur secondaire",
      accentColor: "Couleur d'accentuation",
      modeDark: "Mode Sombre",
      modeLight: "Mode Clair",
      uploadLogo: "Téléverser le Logo officiel (PNG, SVG, max 5 Mo)",
      uploadEmblem: "Téléverser l'Emblème / Favicon",
      resetTheme: "Réinitialiser le style",
    },
    preview: {
      title: "Aperçu Interactif de votre Futur Espace",
      subtitle: "Visualisez votre environnement sur mesure avant l'activation finale.",
      bannerNotice: "Mode Aperçu — aucune donnée client inventée. Seule l'apparence est montrée.",
      editDesign: "Modifier l'apparence",
      proceedToContracts: "Continuer vers les contrats",
    },
    contracts: {
      title: "Accords d'Entreprise & Acceptation Légale",
      subtitle: "Consultez et acceptez les documents contractuels officiels d'Avenqo et PMC Solutions AI.",
      tos: "Conditions Générales d'Utilisation",
      saasAgreement: "Contrat d'Abonnement SaaS d'Entreprise",
      privacyDpa: "Politique de Confidentialité & Addenda Protection des Données (Loi 25 / RGPD)",
      nda: "Accord de Confidentialité Mutuel (NDA)",
      acceptLabel: "J'ai lu, compris et j'accepte les termes exécutoires de cet accord.",
      marketingConsent: "J'accepte de recevoir des communications informatives et des mises à jour produits d'Avenqo (facultatif).",
    },
    subscription: {
      title: "Choix de votre Abonnement Professionnel",
      subtitle: "Tarification transparente, sans frais cachés, adaptée à l'envergure de votre société.",
      planBase: "Base",
      planPro: "Professional",
      planEnterprise: "Enterprise Sur Devis",
      priceCad: "29,99 $ CAD / mois",
      priceUsd: "21,99 $ USD / mois",
      monthlyCredits: "crédits IA inclus chaque mois",
      modulesIncluded: "modules métier inclus",
      contactSales: "Contacter l'équipe commerciale",
    },
    checkout: {
      title: "Paiement Sécurisé de votre Abonnement",
      subtitle: "Transactions chiffrées de bout en bout et protégées par Stripe.",
      secureStripeNotice: "Vos coordonnées de paiement sont directement transmises à Stripe avec chiffrement bancaire TLS 1.3.",
      payWithStripe: "Procéder au règlement via Stripe Checkout",
      simulatedSuccessNotice: "En environnement Sandbox / Test Mode, la validation s'effectue automatiquement.",
    },
    complete: {
      title: "Félicitations ! Votre Espace Avenqo est Prêt",
      subtitle: "Votre compte entreprise a été validé, vos modules configurés et votre environnement activé.",
      readyNotice: "Toutes les étapes d'onboarding ont été complétées avec succès.",
      recapTitle: "Récapitulatif de votre organisation",
    },
  },
  en: {
    steps: {
      company: "Company",
      modules: "Modules",
      design: "Branding",
      preview: "Preview",
      contracts: "Contracts",
      subscription: "Subscription",
      checkout: "Checkout",
      complete: "Activation",
    },
    navigation: {
      back: "Back",
      continue: "Continue",
      saveAndContinue: "Save & Continue",
      saving: "Saving…",
      saved: "Saved automatically",
      stepOf: "Step {current} of {total}",
      goToDashboard: "Open my Avenqo workspace",
    },
    company: {
      title: "Welcome to Avenqo — Company identity",
      subtitle: "Configure your company's exclusive and secure environment in a few minutes.",
      commercialName: "Company trade name",
      legalName: "Official legal name (if different)",
      country: "Headquarters country",
      region: "Province / Region",
      timezone: "Operating timezone",
      industry: "Primary industry",
      teamSize: "Team size",
      website: "Website (optional)",
      description: "Description and strategic goals",
      repFirstName: "Authorized representative first name",
      repLastName: "Last name",
      repTitle: "Role / Title (e.g. President, Director)",
    },
    modules: {
      title: "Choose your modules and business intelligence",
      subtitle: "Select the operational capabilities active for your organization.",
      centralAiNotice: "Central AI is included at no extra cost as the transversal intelligence layer.",
      limitNoticeBase: "Base plan: up to 2 included modules.",
      limitNoticePro: "Professional plan: up to 5 included modules with extended credits.",
      selectedCount: "modules selected",
    },
    design: {
      title: "Choose your Avenqo look",
      subtitle: "Review recommended styles or explore all 30 themes.",
      candidateThemesTitle: "Explore the 30 available themes",
      approvedPresetsTitle: "The 5 recommended styles for your company",
      recommendedBadge: "Recommended",
      availableCount: "30 available",
      searchPlaceholder: "Search among the 30 themes...",
      filterAll: "All modes",
      filterDark: "Dark",
      filterLight: "Light",
      customColors: "Brand identity and customization studio",
      primaryColor: "Primary color",
      secondaryColor: "Secondary color",
      accentColor: "Accent color",
      modeDark: "Dark mode",
      modeLight: "Light mode",
      uploadLogo: "Upload the official logo (PNG, SVG, max 5 MB)",
      uploadEmblem: "Upload the emblem / favicon",
      resetTheme: "Reset style",
    },
    preview: {
      title: "Interactive preview of your future workspace",
      subtitle: "Review your customized environment before final activation.",
      bannerNotice: "Preview mode — no invented client data. Only the appearance is shown.",
      editDesign: "Edit appearance",
      proceedToContracts: "Continue to contracts",
    },
    contracts: {
      title: "Company agreements and legal acceptance",
      subtitle: "Review and accept the official Avenqo and PMC Solutions AI contracts.",
      tos: "Terms of Service",
      saasAgreement: "Enterprise SaaS subscription agreement",
      privacyDpa: "Privacy policy and data protection addendum (Law 25 / GDPR)",
      nda: "Mutual non-disclosure agreement (NDA)",
      acceptLabel: "I have read, understood, and accept the binding terms of this agreement.",
      marketingConsent: "I agree to receive informational communications and product updates from Avenqo (optional).",
    },
    subscription: {
      title: "Choose your professional subscription",
      subtitle: "Transparent pricing, with no hidden fees, sized to your company.",
      planBase: "Base",
      planPro: "Professional",
      planEnterprise: "Enterprise custom quote",
      priceCad: "29.99 CAD / month",
      priceUsd: "21.99 USD / month",
      monthlyCredits: "AI credits included each month",
      modulesIncluded: "business modules included",
      contactSales: "Contact the sales team",
    },
    checkout: {
      title: "Secure subscription checkout",
      subtitle: "End-to-end encrypted transactions protected by Stripe.",
      secureStripeNotice: "Your payment details are sent directly to Stripe with bank-grade TLS 1.3 encryption.",
      payWithStripe: "Pay with Stripe Checkout",
      simulatedSuccessNotice: "In Sandbox / Test Mode, confirmation is applied automatically.",
    },
    complete: {
      title: "Congratulations! Your Avenqo workspace is ready",
      subtitle: "Your company account was validated, your modules configured, and your environment activated.",
      readyNotice: "All onboarding steps were completed successfully.",
      recapTitle: "Organization recap",
    },
  },
};

function localizeCopy(
  locale: string,
  french: OnboardingMultistepCopy,
  english: OnboardingMultistepCopy,
): OnboardingMultistepCopy {
  const walk = (frNode: unknown, enNode: unknown): unknown => {
    if (typeof frNode === "string" && typeof enNode === "string") {
      return globalV3Text(locale, frNode, enNode);
    }
    if (frNode && enNode && typeof frNode === "object" && typeof enNode === "object") {
      const out: Record<string, unknown> = {};
      for (const key of Object.keys(enNode as object)) {
        out[key] = walk((frNode as Record<string, unknown>)[key], (enNode as Record<string, unknown>)[key]);
      }
      return out;
    }
    return enNode;
  };
  return walk(french, english) as OnboardingMultistepCopy;
}

export function getOnboardingCopy(locale: string): OnboardingMultistepCopy {
  const french = ONBOARDING_MULTISTEP_COPY.fr;
  const english = ONBOARDING_MULTISTEP_COPY.en;
  if (locale.startsWith("fr")) return french;
  if (locale.startsWith("en")) return english;
  return localizeCopy(locale, french, english);
}

