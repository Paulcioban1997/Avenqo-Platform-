"""Canonical company subsectors nested under the primary sector codes.

Each primary sector has a closed list. Codes are ``{sector}.{slug}``. Labels
for legacy entries exist in English and French; extended entries cover all 44 locales. A company may leave the subsector unset at signup or onboarding.
"""

from __future__ import annotations

from dataclasses import dataclass

from shared.company_sector_extensions import EXTENDED_SECTORS, extension_labels


@dataclass(frozen=True, slots=True)
class CompanySubsector:
    code: str
    sector_code: str
    labels: dict[str, str]


def _sub(sector: str, slug: str, en: str, fr: str) -> CompanySubsector:
    return CompanySubsector(f"{sector}.{slug}", sector, {"en": en, "fr": fr})


COMPANY_SUBSECTORS: tuple[CompanySubsector, ...] = (
    _sub("auto", "dealership", "Dealership", "Concession"),
    _sub("auto", "repair", "Repair garage", "Garage de réparation"),
    _sub("auto", "tires", "Tires and service", "Pneus et entretien"),
    _sub("auto", "other", "Other automotive", "Autre automobile"),
    _sub("medical", "clinic", "Clinic", "Clinique"),
    _sub("medical", "dental", "Dental", "Dentaire"),
    _sub("medical", "physio", "Physiotherapy", "Physiothérapie"),
    _sub("medical", "other", "Other medical", "Autre médical"),
    _sub("restaurant", "restaurant", "Restaurant", "Restaurant"),
    _sub("restaurant", "cafe", "Café", "Café"),
    _sub("restaurant", "bakery", "Bakery", "Boulangerie"),
    _sub("restaurant", "catering", "Catering", "Traiteur"),
    _sub("restaurant", "other", "Other restaurant", "Autre restauration"),
    _sub("retail", "store", "Physical store", "Boutique physique"),
    _sub("retail", "ecommerce", "E-commerce", "Commerce en ligne"),
    _sub("retail", "grocery", "Grocery", "Alimentation"),
    _sub("retail", "other", "Other retail", "Autre commerce"),
    _sub("transport", "trucking", "Trucking", "Camionnage"),
    _sub("transport", "freight", "Freight", "Fret"),
    _sub("transport", "fleet", "Fleet", "Flotte"),
    _sub("transport", "other", "Other transport", "Autre transport"),
    _sub("real_estate", "residential", "Residential sales", "Vente résidentielle"),
    _sub("real_estate", "rental", "Rentals", "Location"),
    _sub("real_estate", "other", "Other real estate", "Autre immobilier"),
    _sub("hospitality", "hotel", "Hotel", "Hôtel"),
    _sub("hospitality", "inn", "Inn or lodge", "Auberge"),
    _sub("hospitality", "tourism", "Tourism", "Tourisme"),
    _sub("hospitality", "other", "Other hospitality", "Autre hébergement"),
    _sub("beauty", "hair", "Hair salon", "Salon de coiffure"),
    _sub("beauty", "barber", "Barber", "Barbier"),
    _sub("beauty", "spa", "Spa and aesthetics", "Spa et esthétique"),
    _sub("beauty", "nails", "Nails", "Onglerie"),
    _sub("beauty", "other", "Other beauty", "Autre beauté"),
    _sub("construction", "general", "General contractor", "Entrepreneur général"),
    _sub("construction", "plumbing", "Plumbing", "Plomberie"),
    _sub("construction", "electrical", "Electrical", "Électricité"),
    _sub("construction", "roofing", "Roofing", "Toiture"),
    _sub("construction", "other", "Other construction", "Autre construction"),
    _sub("finance", "accounting", "Accounting", "Comptabilité"),
    _sub("finance", "banking", "Banking", "Banque"),
    _sub("finance", "tax", "Tax services", "Services fiscaux"),
    _sub("finance", "other", "Other finance", "Autre finance"),
    _sub("insurance", "brokerage", "Brokerage", "Courtage"),
    _sub("insurance", "claims", "Claims", "Sinistres"),
    _sub("insurance", "other", "Other insurance", "Autre assurance"),
    _sub("legal", "law_firm", "Law firm", "Cabinet d'avocats"),
    _sub("legal", "notary", "Notary", "Notariat"),
    _sub("legal", "other", "Other legal", "Autre juridique"),
    _sub("education", "school", "School", "École"),
    _sub("education", "tutoring", "Tutoring", "Tutorat"),
    _sub("education", "training", "Professional training", "Formation professionnelle"),
    _sub("education", "other", "Other education", "Autre éducation"),
    _sub("hr_recruitment", "staffing", "Staffing", "Placement"),
    _sub("hr_recruitment", "recruiting", "Recruiting", "Recrutement"),
    _sub("hr_recruitment", "other", "Other HR", "Autre RH"),
    _sub("it_services", "software", "Software", "Logiciel"),
    _sub("it_services", "web_agency", "Web agency", "Agence web"),
    _sub("it_services", "support", "IT support", "Support TI"),
    _sub("it_services", "other", "Other IT", "Autre TI"),
    _sub("manufacturing", "factory", "Factory", "Usine"),
    _sub("manufacturing", "fabrication", "Fabrication", "Fabrication"),
    _sub("manufacturing", "other", "Other manufacturing", "Autre fabrication"),
    _sub("agriculture", "farm", "Farm", "Ferme"),
    _sub("agriculture", "livestock", "Livestock", "Élevage"),
    _sub("agriculture", "vineyard", "Vineyard", "Vigne"),
    _sub("agriculture", "other", "Other agriculture", "Autre agriculture"),
    _sub("wholesale", "wholesale", "Wholesale", "Grossiste"),
    _sub("wholesale", "distribution", "Distribution", "Distribution"),
    _sub("wholesale", "import_export", "Import and export", "Import-export"),
    _sub("wholesale", "other", "Other wholesale", "Autre gros"),
    _sub("pharmacy", "pharmacy", "Pharmacy", "Pharmacie"),
    _sub("pharmacy", "parapharmacy", "Parapharmacy", "Parapharmacie"),
    _sub("pharmacy", "other", "Other pharmacy", "Autre pharmacie"),
    _sub("veterinary", "clinic", "Veterinary clinic", "Clinique vétérinaire"),
    _sub("veterinary", "grooming", "Grooming", "Toilettage"),
    _sub("veterinary", "other", "Other veterinary", "Autre vétérinaire"),
    _sub("consulting", "consulting", "Consulting", "Conseil"),
    _sub("consulting", "agency", "Agency", "Agence"),
    _sub("consulting", "architecture", "Architecture", "Architecture"),
    _sub("consulting", "other", "Other professional services", "Autre service professionnel"),
    _sub("public_services", "municipal", "Municipal", "Municipal"),
    _sub("public_services", "government", "Government", "Gouvernement"),
    _sub("public_services", "other", "Other public services", "Autre service public"),
    _sub("telecom", "isp", "Internet provider", "Fournisseur Internet"),
    _sub("telecom", "network", "Network services", "Services réseau"),
    _sub("telecom", "other", "Other telecom", "Autre télécom"),
    _sub("commercial_real_estate", "offices", "Offices", "Bureaux"),
    _sub("commercial_real_estate", "commercial_space", "Commercial space", "Local commercial"),
    _sub("commercial_real_estate", "other", "Other commercial real estate", "Autre immobilier commercial"),
    _sub("property_management", "rental_management", "Rental management", "Gestion locative"),
    _sub("property_management", "condo", "Condo syndicate", "Syndicat de copropriété"),
    _sub("property_management", "other", "Other property management", "Autre gestion immobilière"),
    _sub("fitness_gym", "gym", "Gym", "Salle de sport"),
    _sub("fitness_gym", "yoga", "Yoga or pilates", "Yoga ou pilates"),
    _sub("fitness_gym", "other", "Other fitness", "Autre sport"),
    _sub("events", "events", "Events", "Événements"),
    _sub("events", "wedding", "Weddings", "Mariages"),
    _sub("events", "entertainment", "Entertainment", "Spectacle"),
    _sub("events", "other", "Other events", "Autre événementiel"),
    _sub("delivery_courier", "courier", "Courier", "Coursier"),
    _sub("delivery_courier", "parcel", "Parcel delivery", "Livraison de colis"),
    _sub("delivery_courier", "other", "Other delivery", "Autre livraison"),
    _sub("cleaning_services", "commercial", "Commercial cleaning", "Nettoyage commercial"),
    _sub("cleaning_services", "residential", "Residential cleaning", "Nettoyage résidentiel"),
    _sub("cleaning_services", "other", "Other cleaning", "Autre nettoyage"),
    *(CompanySubsector(f"{code}.{slug}", code, extension_labels(code, index)) for code, _en, _fr, _engine, _modules, subs in EXTENDED_SECTORS for index, (slug, _sub_en, _sub_fr) in enumerate(subs)),
    _sub("custom", "general", "General", "Général"),
    _sub("custom", "other", "Other", "Autre"),
)

COMPANY_SUBSECTORS_BY_CODE: dict[str, CompanySubsector] = {item.code: item for item in COMPANY_SUBSECTORS}
COMPANY_SUBSECTOR_CODES: tuple[str, ...] = tuple(item.code for item in COMPANY_SUBSECTORS)


def subsectors_for(sector_code: str | None) -> tuple[CompanySubsector, ...]:
    code = str(sector_code or "").strip().lower()
    return tuple(item for item in COMPANY_SUBSECTORS if item.sector_code == code)


def is_company_subsector_code(value: object, sector_code: str | None = None) -> bool:
    code = str(value or "").strip().lower()
    item = COMPANY_SUBSECTORS_BY_CODE.get(code)
    if item is None:
        return False
    if sector_code is None:
        return True
    return item.sector_code == str(sector_code or "").strip().lower()


def company_subsector_label(code: object, locale: str = "en") -> str:
    item = COMPANY_SUBSECTORS_BY_CODE.get(str(code or "").strip().lower())
    if item is None:
        return str(code or "")
    base = str(locale or "en").split("-")[0]
    return item.labels.get(locale) or item.labels.get(base) or item.labels["en"]

