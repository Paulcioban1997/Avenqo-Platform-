"""Americas International Tax Packs: United States (US), Mexico (MX), Brazil (BR)."""

from __future__ import annotations

from backend.app.services.tax_packs.base import (
    InternationalTaxPackSpec,
    SubdivisionRateOverride,
    TaxFormSpec,
    YearRateProfile,
)
from backend.app.services.tax_rules_canada import D


def _years_uniform(
    rates: dict[int, tuple[str, str, str, str, str, str, str, str | None, str, str, str, str]]
) -> dict[int, YearRateProfile]:
    out: dict[int, YearRateProfile] = {}
    for yr, vals in rates.items():
        (c_sme, c_gen, c_sur, se, p_emp, p_er, p_wht, cap, ind_std, ind_red, div_wht, cite) = vals
        out[yr] = YearRateProfile(
            fiscal_year=yr,
            corp_small_rate=D(c_sme),
            corp_general_rate=D(c_gen),
            corp_surcharge_rate=D(c_sur),
            self_employed_rate=D(se),
            payroll_emp_social_rate=D(p_emp),
            payroll_er_social_rate=D(p_er),
            payroll_income_wht_default=D(p_wht),
            payroll_social_cap=D(cap) if cap else None,
            indirect_standard_rate=D(ind_std),
            indirect_reduced_rate=D(ind_red),
            dividend_wht_rate=D(div_wht),
            official_citation=cite,
        )
    return out


# All 50 US States + DC statutory baseline state sales tax & corporate tax rates
_US_STATE_OVERRIDES: dict[str, SubdivisionRateOverride] = {
    code: SubdivisionRateOverride(
        subdivision_code=code,
        local_authority=f"{code} Dept. of Revenue",
        indirect_rate_override=D(s_rate),
        corp_local_rate=D(c_rate),
    )
    for code, s_rate, c_rate in (
        ("US-AL", "0.0400", "0.0650"), ("US-AK", "0.0000", "0.0940"), ("US-AZ", "0.0560", "0.0490"),
        ("US-AR", "0.0650", "0.0480"), ("US-CA", "0.0725", "0.0884"), ("US-CO", "0.0290", "0.0440"),
        ("US-CT", "0.0635", "0.0750"), ("US-DE", "0.0000", "0.0870"), ("US-DC", "0.0600", "0.0825"),
        ("US-FL", "0.0600", "0.0550"), ("US-GA", "0.0400", "0.0539"), ("US-HI", "0.0400", "0.0640"),
        ("US-ID", "0.0600", "0.05695"), ("US-IL", "0.0625", "0.0950"), ("US-IN", "0.0700", "0.0490"),
        ("US-IA", "0.0600", "0.0710"), ("US-KS", "0.0650", "0.0650"), ("US-KY", "0.0600", "0.0500"),
        ("US-LA", "0.0445", "0.0750"), ("US-ME", "0.0550", "0.0893"), ("US-MD", "0.0600", "0.0825"),
        ("US-MA", "0.0625", "0.0800"), ("US-MI", "0.0600", "0.0600"), ("US-MN", "0.06875", "0.0980"),
        ("US-MS", "0.0700", "0.0500"), ("US-MO", "0.04225", "0.0400"), ("US-MT", "0.0000", "0.0675"),
        ("US-NE", "0.0550", "0.0584"), ("US-NV", "0.0685", "0.0000"), ("US-NH", "0.0000", "0.0750"),
        ("US-NJ", "0.06625", "0.0900"), ("US-NM", "0.05125", "0.0590"), ("US-NY", "0.0400", "0.0650"),
        ("US-NC", "0.0475", "0.0250"), ("US-ND", "0.0500", "0.0431"), ("US-OH", "0.0575", "0.0000"),
        ("US-OK", "0.0450", "0.0400"), ("US-OR", "0.0000", "0.0760"), ("US-PA", "0.0600", "0.0849"),
        ("US-RI", "0.0700", "0.0700"), ("US-SC", "0.0600", "0.0500"), ("US-SD", "0.0420", "0.0000"),
        ("US-TN", "0.0700", "0.0650"), ("US-TX", "0.0625", "0.0000"), ("US-UT", "0.0610", "0.0455"),
        ("US-VT", "0.0600", "0.0850"), ("US-VA", "0.0530", "0.0600"), ("US-WA", "0.0650", "0.0000"),
        ("US-WV", "0.0600", "0.0650"), ("US-WI", "0.0500", "0.0790"), ("US-WY", "0.0400", "0.0000"),
    )
}


AMERICAS_PACKS: dict[str, InternationalTaxPackSpec] = {
    "US": InternationalTaxPackSpec(
        country_code="US",
        country_name_en="United States",
        country_name_fr="États-Unis",
        authority_short="IRS",
        authority_full="Internal Revenue Service (IRS) & State Tax Agencies",
        currency_code="USD",
        indirect_tax_name="State Sales & Use Tax",
        accounting_standard="US GAAP",
        tax_id_label_fr="EIN fédéral (Employer Identification Number)",
        tax_id_label_en="Federal EIN",
        indirect_id_label_fr="Permis de taxe de vente d'État",
        indirect_id_label_en="State Sales Tax Permit",
        official_url="https://www.irs.gov/forms-instructions",
        forms=(
            TaxFormSpec("W-2", "payroll", "IRS", "W-2 — Relevé annuel des salaires et retenues", "Form W-2 — Wage and Tax Statement", "Jan 31"),
            TaxFormSpec("W-3", "payroll_summary", "IRS", "W-3 — Sommaire de transmission W-2 (SSA)", "Form W-3 — Transmittal of Wage and Tax Statements", "Jan 31"),
            TaxFormSpec("941", "payroll_summary", "IRS", "Formulaire 941 — Déclaration trimestrielle FICA/retenues", "Form 941 — Employer's Quarterly Federal Tax Return", "Quarterly"),
            TaxFormSpec("1099-NEC", "contractor", "IRS", "1099-NEC — Rémunération des non-salariés", "Form 1099-NEC — Nonemployee Compensation", "Jan 31"),
            TaxFormSpec("1099-DIV", "dividend", "IRS", "1099-DIV — Dividendes et distributions", "Form 1099-DIV — Dividends and Distributions", "Jan 31"),
            TaxFormSpec("1120", "corporate", "IRS", "Formulaire 1120 — Impôt fédéral des sociétés (21 %)", "Form 1120 — U.S. Corporation Income Tax Return", "Apr 15"),
            TaxFormSpec("1065", "partnership", "IRS", "Formulaire 1065 — Déclaration des sociétés de personnes (K-1)", "Form 1065 — U.S. Return of Partnership Income", "Mar 15"),
            TaxFormSpec("SCHEDULE-C", "self_employed", "IRS", "Schedule C (1040) — Entreprise individuelle", "Schedule C (Form 1040) — Profit or Loss From Business", "Apr 15"),
            TaxFormSpec("STATE-SALES-TAX", "indirect_tax", "State Dept. of Revenue", "Taxe de vente d'État (Sales & Use Tax)", "State Sales & Use Tax Return", "Monthly / Quarterly", scope="regional"),
        ),
        years=_years_uniform({
            2024: ("0.2100", "0.2100", "0.0000", "0.1530", "0.0765", "0.0765", "0.1800", "168600", "0.0600", "0.0000", "0.0000", "IRS Pub. 15 (2024) & TCJA 21%"),
            2025: ("0.2100", "0.2100", "0.0000", "0.1530", "0.0765", "0.0765", "0.1800", "176100", "0.0600", "0.0000", "0.0000", "IRS Pub. 15 (2025) & Notice 1036"),
            2026: ("0.2100", "0.2100", "0.0000", "0.1530", "0.0765", "0.0765", "0.1800", "181500", "0.0600", "0.0000", "0.0000", "IRS Pub. 15 / 15-T (2026)"),
        }),
        subdivision_overrides=_US_STATE_OVERRIDES,
    ),
    "MX": InternationalTaxPackSpec(
        country_code="MX",
        country_name_en="Mexico",
        country_name_fr="Mexique",
        authority_short="SAT",
        authority_full="Servicio de Administración Tributaria (SAT)",
        currency_code="MXN",
        indirect_tax_name="IVA (16 % / 0 %)",
        accounting_standard="NIF México",
        tax_id_label_fr="RFC (Registro Federal de Contribuyentes)",
        tax_id_label_en="Mexican RFC",
        indirect_id_label_fr="RFC / Enregistrement IVA",
        indirect_id_label_en="RFC VAT Registration",
        official_url="https://www.sat.gob.mx",
        forms=(
            TaxFormSpec("CFDI-NOMINA", "payroll", "SAT", "CFDI Nómina 4.0 — Fiches de paie et IMSS", "CFDI Payroll 4.0 — Employee Slips & IMSS", "Monthly"),
            TaxFormSpec("RESUMEN-ISR-NOMINA", "payroll_summary", "SAT", "Déclaration mensuelle ISR salaires / IMSS", "Monthly Payroll ISR Withholding Summary", "17th next month"),
            TaxFormSpec("IVA-MENSUAL-DIOT", "indirect_tax", "SAT", "Déclaration mensuelle IVA & DIOT (16 %)", "Monthly IVA & DIOT Return (16%)", "17th next month"),
            TaxFormSpec("ISR-PM-ANUAL", "corporate", "SAT", "Déclaration annuelle ISR Personas Morales (30 %)", "Annual Corporate Income Tax Return (30%)", "Mar 31"),
            TaxFormSpec("RESICO-PF", "self_employed", "SAT", "ISR Personas Físicas / RESICO", "Individual Business / RESICO Return", "Apr 30"),
            TaxFormSpec("CFDI-DIVIDENDOS", "dividend", "SAT", "CFDI Retenciones — Dividendes (10 % ISR adicional)", "CFDI Dividend Withholding Return (10%)", "Feb 15"),
        ),
        years=_years_uniform({
            y: ("0.3000", "0.3000", "0.0000", "0.0250", "0.0245", "0.1450", "0.1500", None, "0.1600", "0.0000", "0.1000", f"SAT LISR / LIVA {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
    "BR": InternationalTaxPackSpec(
        country_code="BR",
        country_name_en="Brazil",
        country_name_fr="Brésil",
        authority_short="RFB",
        authority_full="Receita Federal do Brasil (RFB)",
        currency_code="BRL",
        indirect_tax_name="PIS / COFINS / CBS",
        accounting_standard="CPC / IFRS",
        tax_id_label_fr="CNPJ (Cadastro Nacional da Pessoa Jurídica)",
        tax_id_label_en="Brazilian CNPJ",
        indirect_id_label_fr="Inscrição Estadual / CNPJ",
        indirect_id_label_en="State Registration / CNPJ",
        official_url="https://www.gov.br/receitafederal",
        forms=(
            TaxFormSpec("ESOCIAL-FOLHA", "payroll", "RFB", "eSocial / DCTFWeb — Rémunérations & INSS/FGTS", "eSocial / DCTFWeb — Payroll & INSS/FGTS", "Monthly"),
            TaxFormSpec("EFD-CONTRIBUICOES", "indirect_tax", "RFB", "EFD-Contribuições — PIS/COFINS/CBS", "EFD-Contribuições — Indirect Tax Return", "10th business day"),
            TaxFormSpec("ECF-IRPJ-CSLL", "corporate", "RFB", "ECF — Impôt des sociétés IRPJ (15 %) + CSLL (9 %)", "ECF — Corporate Tax Return IRPJ + CSLL", "Jul 31"),
            TaxFormSpec("DASN-SIMEI-IRPF", "self_employed", "RFB", "IRPF / Carnê-Leão — Activité individuelle", "IRPF Individual Business Return", "May 31"),
            TaxFormSpec("EFD-REINF-DIV", "dividend", "RFB", "EFD-Reinf (R-4010) — Distributions et dividendes", "EFD-Reinf — Dividend & Capital Distributions", "15th next month"),
        ),
        years=_years_uniform({
            y: ("0.2400", "0.3400", "0.0000", "0.2000", "0.0900", "0.2800", "0.1500", None, "0.0925", "0.0365", "0.0000", f"Receita Federal Lei 9.249 / RIR {y}")
            for y in (2024, 2025, 2026)
        }),
    ),
}
