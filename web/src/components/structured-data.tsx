export function StructuredData() {
  const organizationSchema = {
    "@context": "https://schema.org",
    "@type": "Organization",
    name: "PMC Solutions AI",
    alternateName: "Avenqo",
    url: "https://avenqo.ca",
    logo: "https://avenqo.ca/brand/avenqo-logo.png",
    description:
      "Éditeur de la plateforme Avenqo — AI Business Operating System pour PME et entreprises.",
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
      "Plateforme SaaS B2B modulaire combinant Retail Intelligence, intégrations directes (Shopify, WooCommerce), automatisations et décisions stratégiques unifiées.",
    author: {
      "@type": "Organization",
      name: "PMC Solutions AI",
      url: "https://avenqo.ca",
    },
    offers: {
      "@type": "AggregateOffer",
      offerCount: "3",
      offers: [
        {
          "@type": "Offer",
          name: "Base",
          price: "39.99",
          priceCurrency: "CAD",
          description: "Offre Base : 39.99 CAD / mois avec exactement 2 modules IA au choix, 6 500 crédits IA inclus, IA Central inclus",
          url: "https://avenqo.ca/pricing",
        },
        {
          "@type": "Offer",
          name: "Professional",
          price: "89.99",
          priceCurrency: "CAD",
          description:
            "Offre Professional : 89.99 CAD / mois avec exactement 5 modules IA au choix, 25 000 crédits IA inclus, IA Central inclus",
          url: "https://avenqo.ca/pricing",
        },
        {
          "@type": "Offer",
          name: "Enterprise",
          price: "249.99",
          priceCurrency: "CAD",
          description:
            "Offre Enterprise : à partir de 249,99 $ CAD / mois ou 2 499,99 $ CAD / an, configuration et devis personnalisés, jusqu'à 100 To selon contrat.",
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
      name: "PMC Solutions AI",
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
