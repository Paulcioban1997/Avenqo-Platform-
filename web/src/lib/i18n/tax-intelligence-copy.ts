import type { LocaleCode } from "./types";

export interface TaxIntelligenceCopy {
  centerTitle: string;
  centerSubtitle: string;
  countryLabel: string;
  countrySearchPlaceholder: string;
  subdivisionLabel: string;
  fiscalYearLabel: string;
  generateBtn: string;
  generatingBtn: string;
  downloadPackZipBtn: string;
  kpiPrepared: string;
  kpiToValidate: string;
  kpiMissing: string;
  kpiApplicable: string;
  federalSection: string;
  provincialSection: string;
  nonApplicableSection: string;
  statusNotApplicable: string;
  statusIncomplete: string;
  statusDraftGenerated: string;
  statusReadyForCpa: string;
  statusApproved: string;
  statusAmended: string;
  statusCancelled: string;
  previewBtn: string;
  approveBtn: string;
  amendBtn: string;
  cancelBtn: string;
  auditHistoryTitle: string;
  missingFieldsTitle: string;
  anomaliesTitle: string;
  justificationsTitle: string;
  reconciliationTitle: string;
  preparatoryBadge: string;
  verifiedRulesBadge: string;
  pendingRulesBadge: string;
  noDataYet: string;
  closeBtn: string;
}

const FR_TAX: TaxIntelligenceCopy = {
  centerTitle: "Centre de préparation fiscale",
  centerSubtitle: "Dossiers fiscaux préparatoires calculés à partir de vos données réelles autorisées (validation CPA requise).",
  countryLabel: "Pays / Juridiction",
  countrySearchPlaceholder: "Rechercher un pays (49 juridictions)…",
  subdivisionLabel: "Province / État / Région",
  fiscalYearLabel: "Année fiscale",
  generateBtn: "Préparer les déclarations",
  generatingBtn: "Préparation en cours…",
  downloadPackZipBtn: "Pack Comptable (.zip)",
  kpiPrepared: "Documents préparés",
  kpiToValidate: "À valider",
  kpiMissing: "Informations manquantes",
  kpiApplicable: "Documents applicables",
  federalSection: "Documents fiscaux fédéraux",
  provincialSection: "Documents provinciaux / Revenu Québec",
  nonApplicableSection: "Documents non applicables (aucune obligation détectée)",
  statusNotApplicable: "Non applicable",
  statusIncomplete: "Incomplet",
  statusDraftGenerated: "Brouillon généré",
  statusReadyForCpa: "Prêt pour validation CPA",
  statusApproved: "Approuvé",
  statusAmended: "Amendé",
  statusCancelled: "Annulé",
  previewBtn: "Inspecter",
  approveBtn: "Approuver (CPA / Dir.)",
  amendBtn: "Amender (v+1)",
  cancelBtn: "Annuler",
  auditHistoryTitle: "Journal d'audit fiscal",
  missingFieldsTitle: "Champs obligatoires manquants",
  anomaliesTitle: "Anomalies & contrôles",
  justificationsTitle: "Règles & calculs appliqués",
  reconciliationTitle: "Rapprochement comptable",
  preparatoryBadge: "Brouillon préparatoire — Non transmis",
  verifiedRulesBadge: "Règles fiscales certifiées",
  pendingRulesBadge: "Catalogue international — Règles locales en attente de certification",
  noDataYet: "Chargement du centre fiscal…",
  closeBtn: "Fermer",
};

const EN_TAX: TaxIntelligenceCopy = {
  centerTitle: "Tax Preparation Center",
  centerSubtitle: "Preparatory tax filings computed from your authorized real company data (CPA review required).",
  countryLabel: "Country / Jurisdiction",
  countrySearchPlaceholder: "Search a country (49 jurisdictions)…",
  subdivisionLabel: "Province / State / Subdivision",
  fiscalYearLabel: "Fiscal year",
  generateBtn: "Prepare tax filings",
  generatingBtn: "Preparing…",
  downloadPackZipBtn: "Accountant Pack (.zip)",
  kpiPrepared: "Prepared documents",
  kpiToValidate: "Pending review",
  kpiMissing: "Missing information",
  kpiApplicable: "Applicable documents",
  federalSection: "Federal tax filings",
  provincialSection: "Provincial / Quebec filings",
  nonApplicableSection: "Not applicable (no real tax obligation detected)",
  statusNotApplicable: "Not applicable",
  statusIncomplete: "Incomplete",
  statusDraftGenerated: "Draft generated",
  statusReadyForCpa: "Ready for CPA review",
  statusApproved: "Approved",
  statusAmended: "Amended",
  statusCancelled: "Cancelled",
  previewBtn: "Inspect",
  approveBtn: "Approve",
  amendBtn: "Amend (v+1)",
  cancelBtn: "Cancel",
  auditHistoryTitle: "Tax audit trail",
  missingFieldsTitle: "Missing mandatory fields",
  anomaliesTitle: "Anomalies & controls",
  justificationsTitle: "Applied rules & calculations",
  reconciliationTitle: "Ledger reconciliation",
  preparatoryBadge: "Preparatory Draft — Not transmitted",
  verifiedRulesBadge: "Validated tax rules",
  pendingRulesBadge: "Global catalog — Local tax rules pending certification",
  noDataYet: "Loading tax center…",
  closeBtn: "Close",
};

function makeTaxCopy(base: TaxIntelligenceCopy, overrides: Partial<TaxIntelligenceCopy>): TaxIntelligenceCopy {
  return { ...base, ...overrides };
}

export const TAX_INTELLIGENCE_COPY: Record<LocaleCode, TaxIntelligenceCopy> = {
  fr: FR_TAX,
  "fr-FR": FR_TAX,
  en: EN_TAX,
  "en-GB": EN_TAX,
  es: makeTaxCopy(EN_TAX, {
    centerTitle: "Centro de preparación fiscal",
    countryLabel: "País / Jurisdicción",
    subdivisionLabel: "Provincia / Estado / Región",
    fiscalYearLabel: "Año fiscal",
    generateBtn: "Preparar declaraciones",
    downloadPackZipBtn: "Pack Contable (.zip)",
    kpiPrepared: "Documentos preparados",
    kpiToValidate: "Por validar",
    kpiMissing: "Información faltante",
    kpiApplicable: "Documentos aplicables",
    federalSection: "Declaraciones federales",
    provincialSection: "Declaraciones provinciales / regionales",
    statusNotApplicable: "No aplicable",
    statusIncomplete: "Incompleto",
    statusDraftGenerated: "Borrador generado",
    statusReadyForCpa: "Listo para CPA",
    statusApproved: "Aprobado",
    statusAmended: "Enmendado",
    statusCancelled: "Cancelado",
  }),
  pt: makeTaxCopy(EN_TAX, {
    centerTitle: "Centro de preparação fiscal",
    countryLabel: "País / Jurisdição",
    fiscalYearLabel: "Ano fiscal",
    generateBtn: "Preparar declarações",
    kpiPrepared: "Documentos preparados",
    kpiToValidate: "Por validar",
    kpiMissing: "Informações em falta",
    kpiApplicable: "Documentos aplicáveis",
  }),
  ro: makeTaxCopy(EN_TAX, {
    centerTitle: "Centru de pregătire fiscală",
    countryLabel: "Țară / Jurisdicție",
    fiscalYearLabel: "An fiscal",
    generateBtn: "Pregătește declarațiile",
    kpiPrepared: "Documente pregătite",
    kpiToValidate: "De validat",
    kpiMissing: "Informații lipsă",
    kpiApplicable: "Documente aplicabile",
  }),
  de: makeTaxCopy(EN_TAX, {
    centerTitle: "Steuervorbereitungszentrum",
    countryLabel: "Land / Steuergebiet",
    subdivisionLabel: "Bundesland / Kanton / Region",
    fiscalYearLabel: "Steuerjahr",
    generateBtn: "Steuererklärungen vorbereiten",
    kpiPrepared: "Vorbereitete Dokumente",
    kpiToValidate: "Zu prüfen",
    kpiMissing: "Fehlende Angaben",
    kpiApplicable: "Anwendbare Dokumente",
  }),
  it: makeTaxCopy(EN_TAX, { centerTitle: "Centro preparazione fiscale", generateBtn: "Prepara dichiarazioni", kpiPrepared: "Documenti preparati", kpiToValidate: "Da validare" }),
  nl: makeTaxCopy(EN_TAX, { centerTitle: "Belastingvoorbereidingscentrum", generateBtn: "Aangiften voorbereiden" }),
  pl: makeTaxCopy(EN_TAX, { centerTitle: "Centrum przygotowania podatkowego", generateBtn: "Przygotuj deklaracje" }),
  cs: makeTaxCopy(EN_TAX, { centerTitle: "Centrum daňové přípravy", generateBtn: "Připravit přiznání" }),
  sv: makeTaxCopy(EN_TAX, { centerTitle: "Skatteförberedelsecenter", generateBtn: "Förbered deklarationer" }),
  el: makeTaxCopy(EN_TAX, { centerTitle: "Κέντρο Φορολογικής Προετοιμασίας", generateBtn: "Προετοιμασία δηλώσεων" }),
  ru: makeTaxCopy(EN_TAX, { centerTitle: "Центр налоговой подготовки", generateBtn: "Подготовить отчёты" }),
  uk: makeTaxCopy(EN_TAX, { centerTitle: "Центр податкової підготовки", generateBtn: "Підготувати декларації" }),
  tr: makeTaxCopy(EN_TAX, { centerTitle: "Vergi Hazırlık Merkezi", generateBtn: "Beyannameleri hazırla" }),
  ar: makeTaxCopy(EN_TAX, { centerTitle: "مركز الإعداد الضريبي", generateBtn: "إعداد الإقرارات" }),
  "ar-EG": makeTaxCopy(EN_TAX, { centerTitle: "مركز الإعداد الضريبي", generateBtn: "إعداد الإقرارات" }),
  he: makeTaxCopy(EN_TAX, { centerTitle: "מרכז הכנת מס", generateBtn: "הכן דוחות מס" }),
  fa: makeTaxCopy(EN_TAX, { centerTitle: "مرکز آماده‌سازی مالیاتی", generateBtn: "آماده‌سازی اظهارنامه‌ها" }),
  zh: makeTaxCopy(EN_TAX, { centerTitle: "税务筹备中心", generateBtn: "生成报税草稿" }),
  ja: makeTaxCopy(EN_TAX, { centerTitle: "税務申告準備センター", generateBtn: "申告書類を作成" }),
  ko: makeTaxCopy(EN_TAX, { centerTitle: "세무 신고 준비 센터", generateBtn: "세무 서류 준비" }),
  hi: makeTaxCopy(EN_TAX, { centerTitle: "कर तैयारी केंद्र", generateBtn: "कर विवरण तैयार करें" }),
  bn: makeTaxCopy(EN_TAX, { centerTitle: "কর প্রস্তুতি কেন্দ্র", generateBtn: "নথি প্রস্তুত করুন" }),
  ur: makeTaxCopy(EN_TAX, { centerTitle: "ٹیکس تیاری مرکز", generateBtn: "دستاویزات تیار کریں" }),
  ta: makeTaxCopy(EN_TAX, { centerTitle: "வரி தயாரிப்பு மையம்" }),
  pa: makeTaxCopy(EN_TAX, { centerTitle: "ਟੈਕਸ ਤਿਆਰੀ ਕੇਂਦਰ" }),
  ne: makeTaxCopy(EN_TAX, { centerTitle: "कर तयारी केन्द्र" }),
  vi: makeTaxCopy(EN_TAX, { centerTitle: "Trung tâm chuẩn bị thuế", generateBtn: "Chuẩn bị hồ sơ thuế" }),
  th: makeTaxCopy(EN_TAX, { centerTitle: "ศูนย์เตรียมเอกสารภาษี", generateBtn: "เตรียมแบบภาษี" }),
  id: makeTaxCopy(EN_TAX, { centerTitle: "Pusat Persiapan Pajak", generateBtn: "Siapkan dokumen pajak" }),
  ms: makeTaxCopy(EN_TAX, { centerTitle: "Pusat Persediaan Cukai", generateBtn: "Sediakan pemfailan cukai" }),
  tl: makeTaxCopy(EN_TAX, { centerTitle: "Sentro ng Paghahanda ng Buwis" }),
  my: makeTaxCopy(EN_TAX, { centerTitle: "အခွန်ပြင်ဆင်မှုစင်တာ" }),
  km: makeTaxCopy(EN_TAX, { centerTitle: "មជ្ឈមណ្ឌលរៀបចំពន្ធ" }),
  mn: makeTaxCopy(EN_TAX, { centerTitle: "Татварын бэлтгэлийн төв" }),
  ka: makeTaxCopy(EN_TAX, { centerTitle: "საგადასახადო მომზადების ცენტრი" }),
  hy: makeTaxCopy(EN_TAX, { centerTitle: "Հարկային նախապատրաստման կենտրոն" }),
  sw: makeTaxCopy(EN_TAX, { centerTitle: "Kituo cha Maandalizi ya Kodi" }),
  am: makeTaxCopy(EN_TAX, { centerTitle: "የግብር ዝግጅት ማዕከል" }),
  af: makeTaxCopy(EN_TAX, { centerTitle: "Belastingvoorbereidingsentrum" }),
  ha: makeTaxCopy(EN_TAX, { centerTitle: "Cibiyar Shirye-shiryen Haraji" }),
};

export function getTaxIntelligenceCopy(locale: LocaleCode | string): TaxIntelligenceCopy {
  if (locale in TAX_INTELLIGENCE_COPY) {
    return TAX_INTELLIGENCE_COPY[locale as LocaleCode];
  }
  if (locale.toLowerCase().startsWith("fr")) {
    return FR_TAX;
  }
  return EN_TAX;
}
