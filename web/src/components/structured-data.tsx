import { COMMERCIAL_PREVIEW } from "@/lib/commercial-preview";

export function StructuredData() {
  const { base, professional, enterprise } = COMMERCIAL_PREVIEW;
  const organizationSchema = {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "PMC Solutions AI Inc.",
    alternateName: "Avenqo",
    url: "https://avenqo.ca",
    logo: "https://avenqo.ca/brand/avenqo-logo.png",
    description:
      "Éditeur de la plateforme internationale Avenqo — système intelligent d'analyse et de gestion d'entreprise.",
    contactPoint: {
      "@type": "ContactPoint",
      contactType: "customer service",
      email: "info@avenqo.ca",
      availableLanguage: ["French", "English"],
    },
    sameAs: [],
  };

  const softwareApplicationSchema = {
    "@context": "https://schema.org",
    "@type": "SoftwareApplication",
    name: "Avenqo",
    applicationCategory: "BusinessApplication",
    operatingSystem: "Web Browser",
    url: "https://avenqo.ca",
    description:
      "Plateforme internationale modulaire d'analyse et de gestion d'entreprise combinant données, connecteurs, automatisations supervisées et assistants IA.",
    author: {
      "@type": "Organization",
      name: "PMC Solutions AI Inc.",
      url: "https://avenqo.ca",
    },
    offers: {
      "@type": "AggregateOffer",
      offerCount: "3",
      offers: [
        {
          "@type": "Offer",
          name: "Base",
          price: base.monthly.toFixed(2),
          priceCurrency: "CAD",
          description: `Offre Base : ${base.monthly.toFixed(2)} CAD / mois (${base.annual.toFixed(2)} CAD / an) — ${base.modules} modules sur 11, ${base.monthlyCredits} crédits IA mensuels.`,
          url: "https://avenqo.ca/pricing",
        },
        {
          "@type": "Offer",
          name: "Professional",
          price: professional.monthly.toFixed(2),
          priceCurrency: "CAD",
          description: `Offre Professional : ${professional.monthly.toFixed(2)} CAD / mois (${professional.annual.toFixed(2)} CAD / an) — ${professional.modules} modules sur 11, ${professional.monthlyCredits} crédits IA mensuels.`,
          url: "https://avenqo.ca/pricing",
        },
        {
          "@type": "Offer",
          name: "Enterprise",
          price: enterprise.monthly.toFixed(2),
          priceCurrency: "CAD",
          description: `Offre Enterprise : ${enterprise.monthly.toFixed(2)} CAD / mois (${enterprise.annual.toFixed(2)} CAD / an) — ${enterprise.modules} modules sur 11, ${enterprise.monthlyCredits} crédits IA mensuels.`,
          url: "https://avenqo.ca/pricing",
        },
      ],
    },
  };

  const webSiteSchema = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: "Avenqo",
    url: "https://avenqo.ca",
    publisher: {
      "@type": "Organization",
      name: "PMC Solutions AI Inc.",
    },
    inLanguage: "fr",
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(organizationSchema) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(softwareApplicationSchema),
        }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(webSiteSchema) }}
      />
    </>
  );
}
