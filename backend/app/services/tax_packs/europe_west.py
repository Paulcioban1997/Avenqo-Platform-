"""Western Europe Tax Packs: FR, GB, DE, ES, IT, NL, PT, CH, SE, GR."""

from __future__ import annotations

from backend.app.services.tax_packs.americas import _years_uniform
from backend.app.services.tax_packs.base import (
    InternationalTaxPackSpec,
    SubdivisionRateOverride,
    TaxFormSpec,
)
from backend.app.services.tax_rules_canada import D

EUROPE_WEST_PACKS: dict[str, InternationalTaxPackSpec] = {
    "FR": InternationalTaxPackSpec(
        country_code="FR",
        country_name_en="France",
        country_name_fr="France",
        authority_short="DGFiP",
        authority_full="DGFiP & URSSAF",
        currency_code="EUR",
        indirect_tax_name="TVA (20 % / 5,5 %)",
        accounting_standard="PCG France",
        tax_id_label_fr="Numéro SIREN / SIRET",
        tax_id_label_en="French SIREN / SIRET",
        indirect_id_label_fr="Numéro de TVA intracommunautaire (FR)",
        indirect_id_label_en="French EU VAT Number",
        official_url="https://www.impots.gouv.fr",
        forms=(
            TaxFormSpec("DSN-MENSUELLE", "payroll", "URSSAF / DGFiP", "DSN — Déclaration Sociale Nominative & PAS", "DSN — Monthly Payroll & Source Withholding", "5th / 15th monthly"),
            TaxFormSpec("RECAP-PAS-URSSAF", "payroll_summary", "URSSAF / DGFiP", "Bordereau récapitulatif URSSAF & PASRAU", "URSSAF & PAS Summary Statement", "Monthly"),
            TaxFormSpec("CA3-TVA", "indirect_tax", "DGFiP", "CA3 — Déclaration de TVA (20 %)", "Form CA3 — VAT Return (20%)", "Monthly / Quarterly"),
            TaxFormSpec("2065-SD-IS", "corporate", "DGFiP", "2065-SD & Liasse 2050 — Impôt sur les sociétés (15 % / 25 %)", "Form 2065-SD — Corporate Tax Return (IS)", "May (3 months after FYE)"),
            TaxFormSpec("2031-2035-PRO", "self_employed", "DGFiP", "2031 BIC / 2035 BNC — Entreprise individuelle", "Form 2031/2035 — Sole Proprietor Return", "May"),
            TaxFormSpec("2777-SD-PFU", "dividend", "DGFiP", "2777-SD / IFU 2561 — Prélèvement forfaitaire dividendes (PFU 30 %)", "Form 2777-SD — Dividend Withholding (30% PFU)", "15th next month"),
        ),
        years=_years_uniform({
            y: ("0.1500", "0.2500", "0.0000", "0.2460", "0.2150", "0.4200", "0.1400", None, "0.2000", "0.0550", "0.3000", f"CGI art. 219 / BOSS URSSAF {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "GB": InternationalTaxPackSpec(
        country_code="GB",
        country_name_en="United Kingdom",
        country_name_fr="Royaume-Uni",
        authority_short="HMRC",
        authority_full="HM Revenue & Customs (HMRC)",
        currency_code="GBP",
        indirect_tax_name="VAT (20 % / 5 %)",
        accounting_standard="UK GAAP (FRS 102)",
        tax_id_label_fr="Company Registration / UTR HMRC",
        tax_id_label_en="HMRC UTR / Companies House Number",
        indirect_id_label_fr="Numéro VAT GB",
        indirect_id_label_en="UK VAT Number",
        official_url="https://www.gov.uk/government/organisations/hm-revenue-customs",
        forms=(
            TaxFormSpec("RTI-FPS-P60", "payroll", "HMRC", "RTI FPS & P60 — Rémunération PAYE & National Insurance", "RTI FPS & P60 — PAYE & NIC", "On or before payday"),
            TaxFormSpec("RTI-EPS-SUMMARY", "payroll_summary", "HMRC", "RTI EPS & P32 — Sommaire employeur PAYE/NIC", "RTI EPS / P32 Employer Payment Summary", "19th monthly"),
            TaxFormSpec("VAT-MTD", "indirect_tax", "HMRC", "VAT Return (MTD) — Taxe sur la valeur ajoutée (20 %)", "VAT Return (Making Tax Digital)", "Quarterly"),
            TaxFormSpec("CT600", "corporate", "HMRC", "CT600 — Déclaration de l'impôt sur les sociétés (19 % / 25 %)", "CT600 — Company Tax Return (19%-25%)", "12 months after FYE"),
            TaxFormSpec("SA103", "self_employed", "HMRC", "SA103 Self Assessment — Travailleur autonome", "SA103 — Self-Employment Return", "Jan 31"),
            TaxFormSpec("SA800", "partnership", "HMRC", "SA800 — Déclaration des sociétés de personnes", "SA800 — Partnership Tax Return", "Jan 31"),
            TaxFormSpec("DIVIDEND-VOUCHER", "dividend", "HMRC", "Dividend Voucher & Registre des dividendes", "Dividend Vouchers & Distribution Summary", "Annual"),
        ),
        years=_years_uniform({
            2024: ("0.1900", "0.2500", "0.0000", "0.2000", "0.0800", "0.1380", "0.1500", None, "0.2000", "0.0500", "0.0000", "HMRC Finance Act 2024 (NIC 8% / Er 13.8%)"),
            2025: ("0.1900", "0.2500", "0.0000", "0.2000", "0.0800", "0.1500", "0.1500", None, "0.2000", "0.0500", "0.0000", "HMRC Autumn Budget 2025 (Employer NIC 15%)"),
            2026: ("0.1900", "0.2500", "0.0000", "0.2000", "0.0800", "0.1500", "0.1500", None, "0.2000", "0.0500", "0.0000", "HMRC Rates & Thresholds 2026-27"),
        }),
    ),
    "DE": InternationalTaxPackSpec(
        country_code="DE",
        country_name_en="Germany",
        country_name_fr="Allemagne",
        authority_short="BZSt / Finanzamt",
        authority_full="Bundeszentralamt für Steuern (BZSt) & Finanzamt",
        currency_code="EUR",
        indirect_tax_name="USt / MwSt (19 % / 7 %)",
        accounting_standard="HGB / IFRS",
        tax_id_label_fr="Steuernummer / Handelsregister",
        tax_id_label_en="German Steuernummer",
        indirect_id_label_fr="USt-IdNr. (DE)",
        indirect_id_label_en="German VAT ID (USt-IdNr.)",
        official_url="https://www.bzst.de",
        forms=(
            TaxFormSpec("LOHNSTEUERBESCHEINIGUNG", "payroll", "Finanzamt", "Lohnsteuerbescheinigung — Certificat de paie annuel", "Lohnsteuerbescheinigung — Wage Tax Certificate", "Feb 28"),
            TaxFormSpec("LOHNSTEUER-ANMELDUNG", "payroll_summary", "Finanzamt", "Lohnsteuer-Anmeldung — Sommaire mensuel retenues & Sozialversicherung", "Monthly Wage Tax & Social Summary", "10th next month"),
            TaxFormSpec("USTVA", "indirect_tax", "Finanzamt", "UStVA — Umsatzsteuer-Voranmeldung (19 %)", "UStVA — Preliminary VAT Return (19%)", "10th next month"),
            TaxFormSpec("KST-1-GEWST", "corporate", "Finanzamt", "KSt 1 & GewSt — Körperschaftsteuer (15 % + 5,5 % SolZ + Gewerbesteuer)", "KSt 1 & Trade Tax — Corporate Tax Return", "Jul 31"),
            TaxFormSpec("EST-EUER", "self_employed", "Finanzamt", "ESt & EÜR — Einnahmenüberschussrechnung", "ESt & EÜR — Sole Proprietor Return", "Jul 31"),
            TaxFormSpec("KAPEST-ANMELDUNG", "dividend", "BZSt", "Kapitalertragsteuer-Anmeldung (25 % + SolZ)", "Capital Gains / Dividend Tax Return (26.375%)", "On distribution"),
        ),
        years=_years_uniform({
            y: ("0.1500", "0.1500", "0.0550", "0.2600", "0.2020", "0.2020", "0.1600", "96600", "0.1900", "0.0700", "0.26375", f"EStG / KStG / UStG {y}")
            for y in (2024, 2025, 2026)
        }),
        subdivision_overrides={
            "DE-BY": SubdivisionRateOverride("DE-BY", "Finanzamt Bayern", corp_local_rate=D("0.1400")),
            "DE-BE": SubdivisionRateOverride("DE-BE", "Finanzamt Berlin", corp_local_rate=D("0.1435")),
            "DE-HH": SubdivisionRateOverride("DE-HH", "Finanzamt Hamburg", corp_local_rate=D("0.1645")),
            "DE-NW": SubdivisionRateOverride("DE-NW", "Finanzamt NRW", corp_local_rate=D("0.1575")),
        },
    ),
    "ES": InternationalTaxPackSpec(
        country_code="ES",
        country_name_en="Spain",
        country_name_fr="Espagne",
        authority_short="AEAT",
        authority_full="Agencia Estatal de Administración Tributaria (AEAT)",
        currency_code="EUR",
        indirect_tax_name="IVA (21 % / 10 %)",
        accounting_standard="PGC España",
        tax_id_label_fr="NIF / CIF Empresa",
        tax_id_label_en="Spanish NIF / CIF",
        indirect_id_label_fr="NIF-IVA (ES)",
        indirect_id_label_en="Spanish EU VAT NIF",
        official_url="https://sede.agenciatributaria.gob.es",
        forms=(
            TaxFormSpec("MODELO-111", "payroll", "AEAT", "Modelo 111 / 190 — Retenciones IRPF salaires & professionnels", "Modelo 111 / 190 — Payroll & Professional IRPF Withholding", "Quarterly / Jan 31"),
            TaxFormSpec("MODELO-303", "indirect_tax", "AEAT", "Modelo 303 & 390 — Autoliquidación IVA (21 %)", "Modelo 303 — Quarterly VAT Return (21%)", "Quarterly"),
            TaxFormSpec("MODELO-200", "corporate", "AEAT", "Modelo 200 — Impuesto sobre Sociedades (23 % / 25 %)", "Modelo 200 — Corporate Income Tax Return", "Jul 25"),
            TaxFormSpec("MODELO-130", "self_employed", "AEAT", "Modelo 130 — Autónomos pago fraccionado IRPF", "Modelo 130 — Self-Employed Quarterly Return", "Quarterly"),
            TaxFormSpec("MODELO-123", "dividend", "AEAT", "Modelo 123 — Retenciones dividendes (19 %)", "Modelo 123 — Dividend Withholding Return (19%)", "Quarterly"),
        ),
        years=_years_uniform({
            y: ("0.2300", "0.2500", "0.0000", "0.2000", "0.0647", "0.2990", "0.1500", None, "0.2100", "0.1000", "0.1900", f"AEAT Ley IS / LIVA {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "IT": InternationalTaxPackSpec(
        country_code="IT",
        country_name_en="Italy",
        country_name_fr="Italie",
        authority_short="Agenzia delle Entrate",
        authority_full="Agenzia delle Entrate & INPS",
        currency_code="EUR",
        indirect_tax_name="IVA (22 % / 10 %)",
        accounting_standard="OIC / IFRS",
        tax_id_label_fr="Codice Fiscale / Partita IVA",
        tax_id_label_en="Italian Codice Fiscale / P.IVA",
        indirect_id_label_fr="Partita IVA (IT)",
        indirect_id_label_en="Italian Partita IVA",
        official_url="https://www.agenziaentrate.gov.it",
        forms=(
            TaxFormSpec("CERTIFICAZIONE-UNICA", "payroll", "Agenzia delle Entrate", "CU (Certificazione Unica) — Rémunérations & INPS", "Certificazione Unica (CU) — Annual Wage & Tax Statement", "Mar 16"),
            TaxFormSpec("F24-UNIEMENS", "payroll_summary", "INPS / AdE", "F24 & UniEmens — Sommaire mensuel retenues IRPEF/INPS", "F24 / UniEmens Payroll Remittance Summary", "16th monthly"),
            TaxFormSpec("DICHIARAZIONE-IVA", "indirect_tax", "Agenzia delle Entrate", "Dichiarazione IVA / LIPE (22 %)", "Annual & Periodic VAT Return (22%)", "Apr 30"),
            TaxFormSpec("REDDITI-SC-IRES", "corporate", "Agenzia delle Entrate", "Redditi SC & IRAP — IRES (24 %) + IRAP (3,9 %)", "Redditi SC — Corporate Tax IRES 24% + IRAP 3.9%", "Oct 31"),
            TaxFormSpec("REDDITI-PF", "self_employed", "Agenzia delle Entrate", "Redditi PF — Travailleur autonome / Forfettario", "Redditi PF — Sole Proprietor Return", "Oct 31"),
            TaxFormSpec("MODELLO-770-DIV", "dividend", "Agenzia delle Entrate", "Modello 770 — Ritenute su dividendi (26 %)", "Modello 770 — Dividend Withholding (26%)", "Oct 31"),
        ),
        years=_years_uniform({
            y: ("0.2400", "0.2400", "0.1625", "0.1500", "0.0919", "0.3000", "0.1800", None, "0.2200", "0.1000", "0.2600", f"TUIR IRES 24% + IRAP 3.9% ({y})")
            for y in (2024, 2025, 2026)
        }),
    ),
    "NL": InternationalTaxPackSpec(
        country_code="NL",
        country_name_en="Netherlands",
        country_name_fr="Pays-Bas",
        authority_short="Belastingdienst",
        authority_full="Belastingdienst",
        currency_code="EUR",
        indirect_tax_name="BTW (21 % / 9 %)",
        accounting_standard="Dutch GAAP / IFRS",
        tax_id_label_fr="RSIN / KvK-nummer",
        tax_id_label_en="Dutch RSIN / KvK",
        indirect_id_label_fr="BTW-identificatienummer (NL)",
        indirect_id_label_en="Dutch BTW / VAT Number",
        official_url="https://www.belastingdienst.nl",
        forms=(
            TaxFormSpec("LOONAANGIFTE", "payroll", "Belastingdienst", "Aangifte Loonheffingen — Salaires & cotisations", "Loonaangifte — Payroll Tax Return", "Monthly"),
            TaxFormSpec("BTW-AANGIFTE", "indirect_tax", "Belastingdienst", "Omzetbelasting (BTW-aangifte 21 %)", "BTW Return — Value Added Tax (21%)", "Quarterly"),
            TaxFormSpec("VPB-AANGIFTE", "corporate", "Belastingdienst", "Vennootschapsbelasting (VPB 19 % / 25,8 %)", "VPB — Corporate Income Tax Return", "Jun 1"),
            TaxFormSpec("IB-ONDERNEMERS", "self_employed", "Belastingdienst", "Inkomstenbelasting Ondernemers (ZZP)", "Income Tax Return for Entrepreneurs (ZZP)", "May 1"),
            TaxFormSpec("DIVIDENDBELASTING", "dividend", "Belastingdienst", "Aangifte Dividendbelasting (15 %)", "Dividend Withholding Tax Return (15%)", "Within 1 month"),
        ),
        years=_years_uniform({
            y: ("0.1900", "0.2580", "0.0000", "0.2200", "0.0932", "0.1850", "0.1900", None, "0.2100", "0.0900", "0.1500", f"Wet Vpb / Wet OB {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "PT": InternationalTaxPackSpec(
        country_code="PT",
        country_name_en="Portugal",
        country_name_fr="Portugal",
        authority_short="AT",
        authority_full="Autoridade Tributária e Aduaneira (AT)",
        currency_code="EUR",
        indirect_tax_name="IVA (23 % / 6 %)",
        accounting_standard="SNC Portugal",
        tax_id_label_fr="NIF / NIPC Empresa",
        tax_id_label_en="Portuguese NIF / NIPC",
        indirect_id_label_fr="NIF IVA (PT)",
        indirect_id_label_en="Portuguese EU VAT NIF",
        official_url="https://www.portaldasfinancas.gov.pt",
        forms=(
            TaxFormSpec("DMR-AT", "payroll", "AT / Segurança Social", "DMR — Declaração Mensal de Remunerações", "DMR — Monthly Remuneration Statement", "10th next month"),
            TaxFormSpec("DP-IVA", "indirect_tax", "AT", "Declaração Periódica de IVA (23 %)", "Periodic VAT Return (23%)", "Monthly / Quarterly"),
            TaxFormSpec("MODELO-22-IRC", "corporate", "AT", "Modelo 22 — Imposto IRC (17 % PME / 21 %)", "Modelo 22 — Corporate Tax Return (IRC)", "May 31"),
            TaxFormSpec("IRS-ANEXO-B", "self_employed", "AT", "Modelo 3 Anexo B — Trabalhadores Independentes", "IRS Schedule B — Self-Employed Return", "Jun 30"),
            TaxFormSpec("MODELO-39-DIV", "dividend", "AT", "Modelo 39 — Rendimentos de capitais / Dividendes (28 %)", "Modelo 39 — Dividend Tax Return (28%)", "Jan 31"),
        ),
        years=_years_uniform({
            y: ("0.1700", "0.2000", "0.0000", "0.2000", "0.1100", "0.2375", "0.1500", None, "0.2300", "0.0600", "0.2800", f"AT CIRC / CIVA {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "CH": InternationalTaxPackSpec(
        country_code="CH",
        country_name_en="Switzerland",
        country_name_fr="Suisse",
        authority_short="ESTV / AFC",
        authority_full="Administration fédérale des contributions (ESTV/AFC) & Cantons",
        currency_code="CHF",
        indirect_tax_name="TVA / MWST (8,1 % / 2,6 %)",
        accounting_standard="Swiss CO / Swiss GAAP FER",
        tax_id_label_fr="IDE / UID (CHE-xxx.xxx.xxx)",
        tax_id_label_en="Swiss UID / IDE",
        indirect_id_label_fr="Numéro TVA (CHE-xxx.xxx.xxx TVA)",
        indirect_id_label_en="Swiss VAT Number (MWST)",
        official_url="https://www.estv.admin.ch",
        forms=(
            TaxFormSpec("LOHNAUSWEIS", "payroll", "AFC / Caisses AVS", "Certificat de salaire / Lohnausweis & AVS/AI/LPP", "Salary Certificate (Lohnausweis) & AVS/AHV", "Jan 31"),
            TaxFormSpec("MWST-TVA", "indirect_tax", "ESTV / AFC", "Décompte TVA / MWST (8,1 %)", "Swiss VAT / MWST Return (8.1%)", "Quarterly"),
            TaxFormSpec("IMPOT-SOCIETES-CH", "corporate", "ESTV / Canton", "Déclaration d'impôt des sociétés (IFD 8,5 % + Cantonal)", "Corporate Profit Tax Return (Fed + Cantonal)", "6–9 months after FYE"),
            TaxFormSpec("ACTIVITE-INDEPENDANTE-CH", "self_employed", "Canton / AVS", "Déclaration des indépendants (AVS + Impôt)", "Self-Employed Tax & AVS Return", "Mar 31"),
            TaxFormSpec("FORM-103-IMPOT-ANTICIPE", "dividend", "ESTV / AFC", "Formulaire 103 — Impôt anticipé sur dividendes (35 %)", "Form 103 — Dividend Withholding Tax (35%)", "Within 30 days"),
        ),
        years=_years_uniform({
            y: ("0.0850", "0.0850", "0.0000", "0.1800", "0.0640", "0.0640", "0.1200", None, "0.0810", "0.0260", "0.3500", f"LIFD / LTVA 8.1% ({y})")
            for y in (2024, 2025, 2026)
        }),
        subdivision_overrides={
            "CH-ZG": SubdivisionRateOverride("CH-ZG", "Steuerverwaltung Zug", corp_local_rate=D("0.0350")),
            "CH-ZH": SubdivisionRateOverride("CH-ZH", "Steueramt Zürich", corp_local_rate=D("0.1120")),
            "CH-GE": SubdivisionRateOverride("CH-GE", "AFC Genève", corp_local_rate=D("0.0550")),
            "CH-VD": SubdivisionRateOverride("CH-VD", "ACI Vaud", corp_local_rate=D("0.0550")),
        },
    ),
    "SE": InternationalTaxPackSpec(
        country_code="SE",
        country_name_en="Sweden",
        country_name_fr="Suède",
        authority_short="Skatteverket",
        authority_full="Skatteverket (Swedish Tax Agency)",
        currency_code="SEK",
        indirect_tax_name="Moms (25 % / 12 %)",
        accounting_standard="K3 / IFRS",
        tax_id_label_fr="Organisationsnummer",
        tax_id_label_en="Swedish Organisationsnummer",
        indirect_id_label_fr="Momsregistreringsnummer (SE)",
        indirect_id_label_en="Swedish VAT Number",
        official_url="https://www.skatteverket.se",
        forms=(
            TaxFormSpec("AGI-SKATTEVERKET", "payroll", "Skatteverket", "AGI — Arbetsgivardeklaration på individnivå", "AGI — Monthly PAYE & Employer Fee Return", "12th next month"),
            TaxFormSpec("MOMSDEKLARATION", "indirect_tax", "Skatteverket", "Momsdeklaration (25 %)", "Swedish VAT (Moms) Return (25%)", "Monthly / Quarterly"),
            TaxFormSpec("INK2-AKTIEBOLAG", "corporate", "Skatteverket", "Inkomstdeklaration 2 (INK2) — Impôt sociétés (20,6 %)", "Form INK2 — Corporate Income Tax (20.6%)", "Jul 1"),
            TaxFormSpec("INK1-NE", "self_employed", "Skatteverket", "INK1 Bilaga NE — Enskild näringsverksamhet", "Form INK1 / NE — Sole Trader Business Schedule", "May 2"),
            TaxFormSpec("KU31-DIVIDEND", "dividend", "Skatteverket", "KU31 — Kontrolluppgift utdelning (30 %)", "KU31 — Dividend Statement (30%)", "Jan 31"),
        ),
        years=_years_uniform({
            y: ("0.2060", "0.2060", "0.0000", "0.2897", "0.0700", "0.3142", "0.2400", None, "0.2500", "0.1200", "0.3000", f"Skatteverket IL / ML {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "GR": InternationalTaxPackSpec(
        country_code="GR",
        country_name_en="Greece",
        country_name_fr="Grèce",
        authority_short="AADE",
        authority_full="AADE (Independent Authority for Public Revenue)",
        currency_code="EUR",
        indirect_tax_name="FPA / VAT (24 % / 13 %)",
        accounting_standard="Greek Accounting Standards / IFRS",
        tax_id_label_fr="AFM (ΑΦΜ)",
        tax_id_label_en="Greek AFM Tax ID",
        indirect_id_label_fr="Numéro TVA EL",
        indirect_id_label_en="Greek EU VAT (EL)",
        official_url="https://www.aade.gr",
        forms=(
            TaxFormSpec("APD-FMY", "payroll", "AADE / e-EFKA", "FMY & APD — Retenues salaires & EFKA", "FMY Payroll WHT & APD Social Return", "Monthly"),
            TaxFormSpec("F2-VAT-AADE", "indirect_tax", "AADE", "Déclaration F2 TVA / ΦΠΑ (24 %)", "Form F2 — VAT Return (24%)", "Monthly / Quarterly"),
            TaxFormSpec("FORM-N-CIT", "corporate", "AADE", "Formulaire N — Impôt des sociétés (22 %)", "Form N — Corporate Income Tax Return (22%)", "Jun 30"),
            TaxFormSpec("FORM-E3", "self_employed", "AADE", "Formulaire E1 / E3 — Activité indépendante", "Form E3 — Individual Business Statement", "Jun 30"),
            TaxFormSpec("WHT-DIVIDEND-GR", "dividend", "AADE", "Retenue à la source sur dividendes (5 %)", "Dividend Withholding Return (5%)", "Monthly"),
        ),
        years=_years_uniform({
            y: ("0.2200", "0.2200", "0.0000", "0.2200", "0.1387", "0.2229", "0.1500", None, "0.2400", "0.1300", "0.0500", f"AADE Law 4172/2013 & 2859/2000 ({y})")
            for y in (2024, 2025, 2026)
        }),
    ),
}
