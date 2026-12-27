"""Additional AVENQO business activities, not official statistical codes.

Coverage is informed by NAICS Canada 2022, ISIC Rev.4 and NACE Rev.2.1.
The identifiers remain AVENQO identifiers; no official concordance is implied.
The extension translations are explicit for the 44 supported locales; linguistic review is pending.
"""
from functools import lru_cache
from pathlib import Path

# code, English label, French label, existing intelligence engine, suggestions, subactivities
EXTENDED_SECTORS = (
    ("forestry", "Forestry and timber", "Foresterie et bois", "agriculture", ("accounting", "ocr", "hr"), (("logging", "Logging", "Exploitation forestière"), ("nurseries", "Forest nurseries", "Pépinières forestières"))),
    ("fish_aquaculture", "Fishing and aquaculture", "Pêche et aquaculture", "agriculture", ("accounting", "ocr", "hr"), (("fishing", "Commercial fishing", "Pêche commerciale"), ("aquaculture", "Aquaculture", "Aquaculture"))),
    ("mining_resources", "Mining and natural resources", "Mines et ressources naturelles", "custom", ("ocr", "accounting", "hr"), (("mining", "Mining", "Extraction minière"), ("quarrying", "Quarrying", "Carrières"))),
    ("energy_utilities", "Energy and utilities", "Énergie et services publics", "custom", ("ocr", "accounting", "hr"), (("renewables", "Renewable energy", "Énergies renouvelables"), ("distribution", "Power distribution", "Distribution électrique"))),
    ("environment_waste", "Environment and waste management", "Environnement et gestion des déchets", "custom", ("crm", "ocr", "accounting"), (("recycling", "Recycling", "Recyclage"), ("remediation", "Environmental remediation", "Réhabilitation environnementale"))),
    ("architecture_engineering", "Architecture and engineering", "Architecture et ingénierie", "professional_services", ("crm", "ocr", "accounting"), (("architecture", "Architecture", "Architecture"), ("engineering", "Engineering", "Ingénierie"))),
    ("civil_infrastructure", "Civil engineering and infrastructure", "Génie civil et infrastructures", "construction", ("ocr", "accounting", "hr"), (("roads", "Road infrastructure", "Infrastructures routières"), ("water", "Water infrastructure", "Infrastructures hydrauliques"))),
    ("online_commerce", "E-commerce and digital marketplaces", "Commerce électronique et places de marché", "ecommerce", ("retail", "crm", "marketing", "accounting"), (("online", "Online store", "Boutique en ligne"), ("marketplace", "Marketplace", "Place de marché"))),
    ("banking", "Banking and financial services", "Banques et services financiers", "professional_services", ("accounting", "ocr", "crm"), (("bank", "Banking", "Services bancaires"), ("investment", "Investment services", "Services de placement"))),
    ("accountancy", "Accounting and taxation", "Comptabilité et fiscalité", "professional_services", ("accounting", "ocr", "crm"), (("bookkeeping", "Bookkeeping", "Tenue de livres"), ("tax", "Tax services", "Fiscalité"))),
    ("scientific_research", "Scientific research and development", "Recherche et développement scientifiques", "custom", ("ocr", "hr", "accounting"), (("lab", "Laboratory research", "Recherche en laboratoire"), ("applied", "Applied research", "Recherche appliquée"))),
    ("artificial_intelligence", "Artificial intelligence and data science", "Intelligence artificielle et science des données", "tech_saas", ("ocr", "crm", "accounting"), (("ml", "Machine learning", "Apprentissage automatique"), ("analytics", "Data analytics", "Analyse de données"))),
    ("robotics", "Robotics and industrial automation", "Robotique et automatisation industrielle", "manufacturing_industry", ("ocr", "crm", "accounting"), (("robotics", "Robotics", "Robotique"), ("automation", "Automation", "Automatisation"))),
    ("cybersecurity", "Cybersecurity", "Cybersécurité", "tech_saas", ("ocr", "crm", "accounting"), (("audit", "Security consulting", "Conseil en sécurité"), ("operations", "Security operations", "Opérations de sécurité"))),
    ("media_journalism", "Media and journalism", "Médias et journalisme", "custom", ("marketing", "ocr", "crm"), (("news", "News publishing", "Presse et actualités"), ("broadcast", "Broadcasting", "Radiodiffusion"))),
    ("aviation_aerospace", "Aviation and aerospace", "Aviation et aérospatiale", "custom", ("ocr", "hr", "accounting"), (("aviation", "Aviation services", "Services aéronautiques"), ("aerospace", "Aerospace engineering", "Ingénierie aérospatiale"))),
    ("maritime", "Maritime transport and ports", "Transport maritime et ports", "transport_logistics", ("ocr", "crm", "hr"), (("shipping", "Shipping", "Navigation commerciale"), ("ports", "Port services", "Services portuaires"))),
    ("rail", "Rail transport", "Transport ferroviaire", "transport_logistics", ("ocr", "crm", "hr"), (("freight", "Rail freight", "Fret ferroviaire"), ("passenger", "Passenger services", "Services voyageurs"))),
    ("arts_entertainment", "Arts and entertainment", "Arts et divertissement", "custom", ("crm", "marketing", "accounting"), (("visual", "Visual arts", "Arts visuels"), ("performing", "Performing arts", "Arts de la scène"))),
    ("fashion_textile", "Fashion and textiles", "Mode et textile", "manufacturing_industry", ("retail", "marketing", "ocr"), (("fashion", "Fashion design", "Création de mode"), ("textile", "Textile production", "Production textile"))),
    ("private_security", "Private security services", "Sécurité privée", "professional_services", ("hr", "crm", "ocr"), (("guarding", "Guarding services", "Gardiennage"), ("monitoring", "Security monitoring", "Surveillance de sécurité"))),
    ("community_nonprofit", "Community and nonprofit organizations", "Organismes communautaires et sans but lucratif", "custom", ("crm", "accounting", "ocr"), (("community", "Community services", "Services communautaires"), ("charity", "Charitable organizations", "Organismes caritatifs"))),
    ("home_services", "Home and personal services", "Services à domicile et à la personne", "professional_services", ("crm", "voice", "accounting"), (("maintenance", "Home maintenance", "Entretien à domicile"), ("personal", "Personal assistance", "Assistance personnelle"))),
    ("crafts", "Artisan crafts and repair", "Artisanat et réparation", "custom", ("crm", "accounting", "ocr"), (("craft", "Artisan production", "Production artisanale"), ("repair", "Specialized repair", "Réparation spécialisée"))),
)

@lru_cache(maxsize=1)
def _translation_rows() -> tuple[str, ...]:
    return tuple(line for line in Path(__file__).with_name("company_sector_extension_translations.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#"))


def extension_labels(code: str, sub_index: int | None = None) -> dict[str, str]:
    """Return explicit translations, with no English fallback for new entries."""
    index = next(i for i, entry in enumerate(EXTENDED_SECTORS) if entry[0] == code)
    entry = EXTENDED_SECTORS[index]
    if sub_index is None:
        labels = {"en": entry[1], "fr": entry[2]}
    else:
        _, en, fr = entry[5][sub_index]
        labels = {"en": en, "fr": fr}
    for line in _translation_rows():
        locale, *columns = line.split("|")
        if len(columns) != len(EXTENDED_SECTORS) or locale in labels:
            raise ValueError("Invalid extension translation row")
        triple = columns[index].split("~")
        if len(triple) != 3 or not all(triple):
            raise ValueError("Incomplete extension translation")
        labels[locale] = triple[0 if sub_index is None else sub_index + 1]
    labels.update({"en-GB": labels["en"], "fr-FR": labels["fr"], "ar-EG": labels["ar"]})
    return labels
