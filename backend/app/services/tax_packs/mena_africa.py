"""MENA & Africa Tax Packs: SA, IR, EG, IL, MA, ZA, KE, NG, ET."""

from __future__ import annotations

from backend.app.services.tax_packs.asia_pacific import _ap_pack
from backend.app.services.tax_packs.base import InternationalTaxPackSpec, TaxFormSpec

MENA_AFRICA_PACKS: dict[str, InternationalTaxPackSpec] = {
    "SA": _ap_pack(
        "SA", "Saudi Arabia", "Arabie saoudite", "ZATCA", "ZATCA (Zakat, Tax and Customs Authority)", "SAR",
        "VAT (15 %)", "SOCPA / IFRS", "TIN / CR Number", "Saudi ZATCA TIN", "VAT Number (15 digits)", "ZATCA VAT Number",
        "https://zatca.gov.sa",
        (
            TaxFormSpec("GOSI-PAYROLL-SA", "payroll", "GOSI", "GOSI — Cotisations sociales employés & employeur", "GOSI — Monthly Social Insurance Contribution Return", "Monthly"),
            TaxFormSpec("ZATCA-VAT-15", "indirect_tax", "ZATCA", "Déclaration TVA ZATCA (15 %)", "ZATCA VAT Return (15%)", "Monthly / Quarterly"),
            TaxFormSpec("ZAKAT-CIT-SA", "corporate", "ZATCA", "Déclaration Zakat (2,5 %) / Impôt sociétés (20 %)", "Annual Zakat / Corporate Tax Return", "120 days post-FYE"),
            TaxFormSpec("SOLE-ZAKAT-SA", "self_employed", "ZATCA", "Déclaration Zakat / Activité individuelle", "Individual Business Zakat Return", "120 days post-FYE"),
            TaxFormSpec("WHT-DIVIDEND-SA", "dividend", "ZATCA", "WHT — Retenue dividendes non-résidents (5 %)", "Monthly Withholding Tax Return (5%)", "10th next month"),
        ),
        {y: ("0.2000", "0.2000", "0.0000", "0.0250", "0.0975", "0.1175", "0.0000", None, "0.1500", "0.0000", "0.0500", f"ZATCA VAT 15% & Income Tax Law ({y})") for y in (2024, 2025, 2026)},
    ),
    "IR": _ap_pack(
        "IR", "Iran", "Iran", "INTA", "Iranian National Tax Administration (INTA)", "IRR",
        "VAT (10 %)", "Iranian Accounting Standards", "National Economic Code / TIN", "Iranian Tax ID", "VAT Reg. Code", "Iranian VAT Registration",
        "https://www.intamedia.ir",
        (
            TaxFormSpec("SALARY-TAX-TAMIN-IR", "payroll", "INTA / SSO", "Impôt sur les salaires & Sécurité sociale (Tamin 7 %+23 %)", "Monthly Salary Tax & Social Security Return", "Monthly"),
            TaxFormSpec("VAT-QUARTERLY-IR", "indirect_tax", "INTA", "Déclaration trimestrielle TVA (10 %)", "Quarterly VAT Return (10%)", "15 days post-quarter"),
            TaxFormSpec("CIT-DIRECT-TAX-IR", "corporate", "INTA", "Impôt sur les sociétés (Art. 105 Direct Taxes Act — 25 %)", "Corporate Income Tax Return (25%)", "4 months post-FYE"),
            TaxFormSpec("MASHAGHEL-SOLE-IR", "self_employed", "INTA", "Mashaghel — Entreprise individuelle", "Individual Business Tax Return", "Khordad 31"),
            TaxFormSpec("DIVIDEND-SUMMARY-IR", "dividend", "INTA", "Registre des distributions (exonérées après IS)", "Dividend Distribution Summary", "Annual"),
        ),
        {y: ("0.2500", "0.2500", "0.0000", "0.1500", "0.0700", "0.2300", "0.1000", None, "0.1000", "0.0000", "0.0000", f"Direct Taxes Act Art. 105 & Budget Law VAT 10% ({y})") for y in (2024, 2025, 2026)},
    ),
    "EG": _ap_pack(
        "EG", "Egypt", "Égypte", "ETA", "Egyptian Tax Authority (ETA)", "EGP",
        "VAT (14 %)", "EAS / IFRS", "Tax Registration Number (9 digits)", "Egyptian Tax Reg. Number", "VAT Reg.", "Egyptian VAT Reg.",
        "https://www.eta.gov.eg",
        (
            TaxFormSpec("FORM-4-SALARY-EG", "payroll", "ETA / NOSI", "Form 4 Salary Tax & Social Insurance", "Quarterly Form 4 Salary Tax & Social Insurance", "Monthly / Quarterly"),
            TaxFormSpec("FORM-10-VAT-EG", "indirect_tax", "ETA", "Form 10 — Déclaration mensuelle TVA (14 %)", "Form 10 — Monthly VAT Return (14%)", "1 month post-period"),
            TaxFormSpec("CORPORATE-TAX-EG", "corporate", "ETA", "Déclaration Corporate Income Tax (22,5 %)", "Corporate Income Tax Return (22.5%)", "Apr 30"),
            TaxFormSpec("INDIVIDUAL-TAX-EG", "self_employed", "ETA", "Déclaration revenu individuel (Loi 91/2005)", "Individual Commercial Income Return", "Mar 31"),
            TaxFormSpec("DIVIDEND-WHT-EG", "dividend", "ETA", "Retenue sur dividendes (10 %)", "Dividend Withholding Return (10%)", "Quarterly"),
        ),
        {y: ("0.2250", "0.2250", "0.0000", "0.1500", "0.1100", "0.1875", "0.1000", None, "0.1400", "0.0500", "0.1000", f"Egyptian Tax Law 91/2005 & VAT 67/2016 ({y})") for y in (2024, 2025, 2026)},
    ),
    "IL": _ap_pack(
        "IL", "Israel", "Israël", "ITA", "Israel Tax Authority (ITA)", "ILS",
        "Ma'am / VAT (17 % -> 18 %)", "IFRS / Israeli GAAP", "Company / Tax ID (HP / BN)", "Israeli Company ID", "Osek Murshe / VAT ID", "Israeli VAT Registration",
        "https://www.gov.il/en/departments/israel_tax_authority",
        (
            TaxFormSpec("FORM-102-106-IL", "payroll", "ITA / Bituach Leumi", "Form 102 & Form 106 — Paie, Mas Hachnasa & Bituach Leumi", "Forms 102/106 — Payroll WHT & National Insurance", "15th monthly / Mar 31"),
            TaxFormSpec("MAAM-VAT-IL", "indirect_tax", "ITA", "Déclaration Ma'am / TVA", "Periodic VAT (Ma'am) Return", "15th next month"),
            TaxFormSpec("FORM-1214-CIT", "corporate", "ITA", "Form 1214 — Corporate Income Tax Return (23 %)", "Form 1214 — Company Tax Return (23%)", "5 months post-FYE"),
            TaxFormSpec("FORM-1301-SOLE", "self_employed", "ITA", "Form 1301 — Osek Patur / Osek Murshe", "Form 1301 — Individual Business Return", "Apr 30 / May 31"),
            TaxFormSpec("FORM-856-DIVIDEND", "dividend", "ITA", "Retenue dividendes (25 % / 30 %)", "Dividend Withholding Return (25%)", "15th next month"),
        ),
        {
            2024: ("0.2300", "0.2300", "0.0000", "0.2000", "0.0700", "0.0760", "0.1800", None, "0.1700", "0.0000", "0.2500", "ITA Income Tax Ord. & VAT 17% (2024)"),
            2025: ("0.2300", "0.2300", "0.0000", "0.2000", "0.0700", "0.0760", "0.1800", None, "0.1800", "0.0000", "0.2500", "ITA VAT increase 17% -> 18% effective Jan 1, 2025"),
            2026: ("0.2300", "0.2300", "0.0000", "0.2000", "0.0700", "0.0760", "0.1800", None, "0.1800", "0.0000", "0.2500", "ITA CIT 23% & VAT 18% (2026)"),
        },
    ),
    "MA": _ap_pack(
        "MA", "Morocco", "Maroc", "DGI", "Direction Générale des Impôts Maroc (DGI) & CNSS", "MAD",
        "TVA (20 % / 10 %)", "CGNC Maroc", "ICE / Identifiant Fiscal (IF)", "Moroccan ICE / IF", "Identifiant Fiscal TVA", "Moroccan TVA IF",
        "https://www.tax.gov.ma",
        (
            TaxFormSpec("IR-SALAIRES-CNSS-MA", "payroll", "DGI / CNSS", "État 9421 IR Salaires & Bordereau CNSS / AMO", "Monthly IR Payroll & CNSS/AMO Declaration", "End of month / Feb 28"),
            TaxFormSpec("TVA-DGI-MA", "indirect_tax", "DGI", "Déclaration TVA Maroc (20 % / 10 %)", "Monthly / Quarterly VAT Return (20%)", "20th next month"),
            TaxFormSpec("IS-LIASSE-MA", "corporate", "DGI", "Liasse fiscale IS (20 % <=100M MAD / 35 %)", "Corporate Income Tax (IS) Return", "3 months post-FYE"),
            TaxFormSpec("IR-PRO-MA", "self_employed", "DGI", "Déclaration IR Revenus professionnels / CPU", "Individual Professional Income Return", "Apr 30"),
            TaxFormSpec("TPA-DIVIDENDES-MA", "dividend", "DGI", "Retenue à la source TPA sur dividendes", "Dividend Withholding Return (TPA)", "Monthly"),
        ),
        {
            2024: ("0.2000", "0.3500", "0.0000", "0.2000", "0.0674", "0.2109", "0.1200", None, "0.2000", "0.1000", "0.1250", "Loi de Finances Maroc 2024 (IS 20%, TPA 12.5%)"),
            2025: ("0.2000", "0.3500", "0.0000", "0.2000", "0.0674", "0.2109", "0.1200", None, "0.2000", "0.1000", "0.1125", "Loi de Finances Maroc 2025 (TPA 11.25%)"),
            2026: ("0.2000", "0.3500", "0.0000", "0.2000", "0.0674", "0.2109", "0.1200", None, "0.2000", "0.1000", "0.1000", "CGI Maroc art. 19 & 73 (TPA 10% en 2026)"),
        },
    ),
    "ZA": _ap_pack(
        "ZA", "South Africa", "Afrique du Sud", "SARS", "South African Revenue Service (SARS)", "ZAR",
        "VAT (15 %)", "IFRS / IFRS for SMEs", "Income Tax Ref. / CIPC Reg.", "SARS Tax Ref. / CIPC", "VAT Registration Number", "SARS VAT Number",
        "https://www.sars.gov.za",
        (
            TaxFormSpec("EMP201-EMP501-IRP5", "payroll", "SARS", "EMP201, EMP501 & IRP5 — PAYE, UIF & SDL", "EMP201/EMP501 & IRP5 — Payroll, UIF & SDL", "7th monthly"),
            TaxFormSpec("VAT201", "indirect_tax", "SARS", "VAT201 — Déclaration TVA (15 %)", "Form VAT201 — Value Added Tax Return (15%)", "25th next month"),
            TaxFormSpec("ITR14-CIT", "corporate", "SARS", "ITR14 — Company Income Tax Return (27 %)", "Form ITR14 — Corporate Income Tax (27%)", "12 months post-FYE"),
            TaxFormSpec("ITR12-SOLE", "self_employed", "SARS", "ITR12 — Travailleur autonome / Sole Proprietor", "Form ITR12 — Individual Business Tax Return", "Jan 20"),
            TaxFormSpec("DTR01-DIVIDEND", "dividend", "SARS", "DTR01 / DTR02 — Dividends Tax Return (20 %)", "DTR01 — Dividends Withholding Tax (20%)", "End of next month"),
        ),
        {y: ("0.2700", "0.2700", "0.0000", "0.1800", "0.0100", "0.0200", "0.1800", None, "0.1500", "0.0000", "0.2000", f"SARS Income Tax Act & VAT Act 89/1991 ({y})") for y in (2024, 2025, 2026)},
    ),
    "KE": _ap_pack(
        "KE", "Kenya", "Kenya", "KRA", "Kenya Revenue Authority (KRA)", "KES",
        "VAT (16 %)", "IFRS", "KRA PIN", "Kenya KRA PIN", "KRA PIN VAT Obligation", "Kenya KRA VAT PIN",
        "https://www.kra.go.ke",
        (
            TaxFormSpec("P10-PAYE-KE", "payroll", "KRA", "P10 — Monthly PAYE, NSSF, SHIF & Housing Levy", "Form P10 — Monthly PAYE & Statutory Deductions", "9th next month"),
            TaxFormSpec("VAT3-KRA", "indirect_tax", "KRA", "VAT 3 — Déclaration mensuelle TVA (16 %)", "Form VAT 3 — Monthly VAT Return (16%)", "20th next month"),
            TaxFormSpec("IT2C-CORPORATE-KE", "corporate", "KRA", "IT2C — Company Income Tax Return (30 %)", "Form IT2C — Corporate Income Tax Return (30%)", "6 months post-FYE"),
            TaxFormSpec("IT1-INDIVIDUAL-KE", "self_employed", "KRA", "IT1 — Entrepreneur individuel", "Form IT1 — Individual Business Return", "Jun 30"),
            TaxFormSpec("WHT-DIVIDEND-KE", "dividend", "KRA", "Withholding Tax on Dividends (5 % / 15 %)", "Dividend WHT Return (5%)", "20th next month"),
        ),
        {y: ("0.3000", "0.3000", "0.0000", "0.1500", "0.0425", "0.0425", "0.1800", None, "0.1600", "0.0800", "0.0500", f"KRA Income Tax Act Cap 470 & Finance Act ({y})") for y in (2024, 2025, 2026)},
    ),
    "NG": _ap_pack(
        "NG", "Nigeria", "Nigeria", "FIRS", "Federal Inland Revenue Service (FIRS) & State IRS", "NGN",
        "VAT (7,5 %)", "IFRS", "FIRS TIN / RC Number", "Nigeria FIRS TIN", "VAT TIN", "Nigeria VAT TIN",
        "https://www.firs.gov.ng",
        (
            TaxFormSpec("PAYE-PENSION-NG", "payroll", "State IRS / PenCom", "PAYE Remittance Schedule & PenCom Pension (8 %+10 %)", "Monthly PAYE & Pension Schedule", "10th next month"),
            TaxFormSpec("VAT-FORM-002-NG", "indirect_tax", "FIRS", "VAT Form 002 — Déclaration mensuelle TVA (7,5 %)", "VAT Form 002 — Monthly VAT Return (7.5%)", "21st next month"),
            TaxFormSpec("CIT-EDT-RETURN-NG", "corporate", "FIRS", "CIT & Tertiary Education Tax (20 % méd. / 30 % + 3 % EDT)", "Company Income Tax & Education Tax Return", "6 months post-FYE"),
            TaxFormSpec("PIT-DIRECT-NG", "self_employed", "State IRS", "PIT Form A — Sole Proprietor", "Personal Income Tax Business Return", "Mar 31"),
            TaxFormSpec("WHT-DIVIDEND-NG", "dividend", "FIRS", "Withholding Tax Schedule — Dividends (10 %)", "Dividend WHT Schedule (10%)", "21st next month"),
        ),
        {y: ("0.2000", "0.3000", "0.1000", "0.1500", "0.0800", "0.1000", "0.1200", None, "0.0750", "0.0000", "0.1000", f"Nigeria CITA / Finance Act ({y})") for y in (2024, 2025, 2026)},
    ),
    "ET": _ap_pack(
        "ET", "Ethiopia", "Éthiopie", "MOR", "Ministry of Revenues Ethiopia (MOR)", "ETB",
        "VAT (15 %)", "IFRS", "TIN (10 digits)", "Ethiopia TIN", "VAT Registration Certificate", "Ethiopia VAT ID",
        "https://www.mor.gov.et",
        (
            TaxFormSpec("SCHED-A-PAYROLL-ET", "payroll", "MOR", "Schedule A — Employment Income Tax & Pension (7 %+11 %)", "Schedule A — Monthly Employment Tax & Pension", "30th next Ethiopian month"),
            TaxFormSpec("VAT-RETURN-ET", "indirect_tax", "MOR", "Déclaration mensuelle TVA (15 %)", "Monthly VAT Return (15%)", "30th next month"),
            TaxFormSpec("SCHED-C-CIT-ET", "corporate", "MOR", "Schedule C — Business Profit Tax (30 %)", "Schedule C — Corporate Profit Tax Return (30%)", "4 months post-FYE"),
            TaxFormSpec("SCHED-C-SOLE-ET", "self_employed", "MOR", "Schedule C — Sole Proprietor / Cat A-B", "Schedule C — Individual Business Tax Return", "2–4 months post-FYE"),
            TaxFormSpec("SCHED-D-DIVIDEND-ET", "dividend", "MOR", "Schedule D — Retenue dividendes (10 %)", "Schedule D — Dividend WHT Return (10%)", "Within 2 months"),
        ),
        {y: ("0.3000", "0.3000", "0.0000", "0.1800", "0.0700", "0.1100", "0.1500", None, "0.1500", "0.0000", "0.1000", f"Federal Income Tax Proc. 979/2016 & VAT 285/2002 ({y})") for y in (2024, 2025, 2026)},
    ),
}
