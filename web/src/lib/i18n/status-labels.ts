import { globalV3Text } from "./global-v3-copy";

const STATUS_MAP: Record<string, readonly [string, string]> = {
  active: ["Actif", "Active"],
  inactive: ["Inactif", "Inactive"],
  completed: ["Terminé", "Completed"],
  done: ["Terminé", "Completed"],
  approved: ["Approuvé", "Approved"],
  rejected: ["Refusé", "Rejected"],
  pending: ["En attente", "Pending"],
  pending_signature: ["Signature en attente", "Pending signature"],
  customer_signed: ["Signé (client)", "Customer signed"],
  fully_executed: ["Signé par toutes les parties", "Fully executed"],
  signed: ["Signé", "Signed"],
  draft: ["Brouillon", "Draft"],
  confirmed: ["Confirmé", "Confirmed"],
  cancelled: ["Annulé", "Cancelled"],
  canceled: ["Annulé", "Cancelled"],
  blocked: ["Bloqué", "Blocked"],
  in_progress: ["En cours", "In progress"],
  todo: ["À faire", "To do"],
  ready: ["Prêt", "Ready"],
  connected: ["Connecté", "Connected"],
  disconnected: ["Déconnecté", "Disconnected"],
  error: ["Erreur", "Error"],
  failed: ["Échec", "Failed"],
  paid: ["Payé", "Paid"],
  unpaid: ["Impayé", "Unpaid"],
  refunded: ["Remboursé", "Refunded"],
  partial: ["Partiel", "Partial"],
  open: ["Ouvert", "Open"],
  closed: ["Fermé", "Closed"],
  archived: ["Archivé", "Archived"],
  incomplete: ["Incomplet", "Incomplete"],
  ready_for_cpa: ["Prêt pour le comptable", "Ready for accountant"],
  draft_generated: ["Préparatoire généré", "Draft generated"],
  amended: ["Modifié", "Amended"],
  not_applicable: ["Non applicable", "Not applicable"],
  assigned: ["Assigné", "Assigned"],
  available: ["Disponible", "Available"],
  coming_soon: ["Bientôt disponible", "Coming soon"],
  unavailable: ["Indisponible", "Unavailable"],
  trial: ["Essai gratuit", "Free trial"],
  trialing: ["Essai gratuit", "Free trial"],
  past_due: ["Paiement en retard", "Past due"],
  scheduled: ["Planifié", "Scheduled"],
  no_show: ["Absent", "No-show"],
  accepted: ["Accepté", "Accepted"],
  declined: ["Refusé", "Declined"],
  expired: ["Expiré", "Expired"],
};

const LEAVE_TYPE_MAP: Record<string, readonly [string, string]> = {
  vacation: ["Congés payés", "Paid vacation"],
  paid_leave: ["Congés payés", "Paid leave"],
  sick: ["Maladie", "Sick leave"],
  sickness: ["Maladie", "Sick leave"],
  personal: ["Congé personnel", "Personal leave"],
  unpaid: ["Sans solde", "Unpaid leave"],
  parental: ["Congé parental", "Parental leave"],
  bereavement: ["Deuil", "Bereavement leave"],
  remote: ["Télétravail", "Remote work"],
  training: ["Formation", "Training"],
  other: ["Autre absence", "Other absence"],
};

const SOURCE_TYPE_MAP: Record<string, readonly [string, string]> = {
  dataset: ["Jeu de données", "Dataset"],
  dataset_import: ["Import de fichier", "File import"],
  manual: ["Saisie manuelle", "Manual"],
  connector: ["Connecteur", "Connector"],
  shopify: ["Shopify", "Shopify"],
  woocommerce: ["WooCommerce", "WooCommerce"],
  retail: ["Commerce de détail", "Retail"],
  commerce: ["Commerce", "Commerce"],
  ocr: ["Document numérisé (OCR)", "Scanned document (OCR)"],
  pos: ["Point de vente (POS)", "Point of Sale (POS)"],
  csv: ["Fichier CSV", "CSV file"],
  xlsx: ["Fichier Excel", "Excel file"],
  excel: ["Fichier Excel", "Excel file"],
  api: ["API connectée", "Connected API"],
  webhook: ["Événement en direct", "Live event"],
  realtime: ["Temps réel", "Real-time"],
  historical: ["Historique", "Historical"],
  imported_order: ["Commande importée", "Imported order"],
  sale: ["Vente", "Sale"],
  payment_confirmed: ["Paiement confirmé", "Payment confirmed"],
  invoice_issued: ["Facture émise", "Invoice issued"],
  receipt_available: ["Reçu disponible", "Receipt available"],
  refund: ["Remboursement", "Refund"],
  exchange: ["Échange", "Exchange"],
};

const MODULE_CATEGORY_MAP: Record<string, readonly [string, string]> = {
  commerce: ["Commerce", "Commerce"],
  customer: ["Relation client", "Customer"],
  growth: ["Croissance", "Growth"],
  operations: ["Opérations", "Operations"],
  finance: ["Finances", "Finance"],
  documents: ["Documents", "Documents"],
  people: ["Ressources humaines", "People"],
  communication: ["Communication", "Communication"],
  content: ["Contenu", "Content"],
  legal: ["Juridique", "Legal"],
  automation: ["Automatisation", "Automation"],
  markets: ["Marchés", "Markets"],
};

const MODULE_LABEL_MAP: Record<string, readonly [string, string]> = {
  retail: ["Intelligence d'entreprise", "Enterprise Intelligence"],
  crm: ["Relation client (CRM)", "CRM"],
  marketing: ["Marketing", "Marketing"],
  appointments: ["Rendez-vous", "Appointments"],
  accounting: ["Comptabilité", "Accounting"],
  ocr: ["Documents & OCR", "Documents & OCR"],
  hr: ["Ressources humaines", "Human Resources"],
  voice: ["Téléphonie & Voix", "Voice"],
  media: ["Médias", "Media"],
  legal: ["Contrats & Juridique", "Legal & Contracts"],
  workflow: ["Automatisations", "Automations"],
  procurement: ["Achats & fournisseurs", "Procurement & Suppliers"],
  ai_agents: ["Assistants IA", "AI Assistants"],
  trading: ["Marchés financiers", "Markets"],
};

const MODULE_DESC_MAP: Record<string, readonly [string, string]> = {
  retail: [
    "Analyses des ventes, commandes, produits, clients et stocks.",
    "Sales, orders, products, customers, and inventory intelligence.",
  ],
  crm: [
    "Gestion des clients, prospects, rendez-vous et suivis commerciaux.",
    "Clients, leads, appointments, and commercial follow-ups.",
  ],
  marketing: [
    "Campagnes et contenus générés à partir de votre contexte autorisé.",
    "Campaign copy generated from your authorized business context.",
  ],
  appointments: [
    "Prise de rendez-vous autonome (actuellement incluse dans le CRM).",
    "Standalone booking product. Scheduling is available today inside CRM.",
  ],
  accounting: [
    "Suivi financier, factures, grand livre, rapprochements et fiscalité.",
    "Financial tracking, invoices, ledger, reconciliation, and tax.",
  ],
  ocr: [
    "Importation sécurisée, lecture OCR, classement et exportation de documents.",
    "Secure upload, text extraction, classification, and export.",
  ],
  hr: [
    "Employés, postes, horaires, congés, compétences et tâches d'équipe.",
    "Employees, roles, schedules, leave requests, skills, and team tasks.",
  ],
  voice: [
    "Standard téléphonique intelligent et appels assistés.",
    "Intelligent phone switchboard and assisted voice calls.",
  ],
  media: [
    "Création de contenus texte et visuels avec suivi des crédits.",
    "Authorized content generation with credit tracking and history.",
  ],
  legal: [
    "Analyse documentaire et contrats avec limites explicites de non-conseil.",
    "Document analysis and contracts with explicit non-advice limits.",
  ],
  workflow: [
    "Déclencheurs, conditions et automatisations isolées par entreprise.",
    "Tenant-scoped triggers, conditions, and workflow automations.",
  ],
  procurement: [
    "Demandes d’achat, devis, commandes fournisseurs et analyse des dépenses.",
    "Purchase requests, quotes, supplier orders and spend analysis.",
  ],
  ai_agents: [
    "Catalogue d'assistants métier avec historique d'exécution.",
    "Catalog of implemented assistants with execution history.",
  ],
  trading: [
    "Prix publics crypto (Binance et Coinbase). Aucun courtage ni conseil.",
    "Public crypto prices from Binance and Coinbase. No brokerage or advice.",
  ],
};

function lookup(
  map: Record<string, readonly [string, string]>,
  raw: string | null | undefined,
  locale: string,
): string | null {
  if (!raw) return null;
  const key = raw.trim().toLowerCase().replace(/[\s-]+/g, "_");
  const entry = map[key];
  if (!entry) return null;
  return globalV3Text(locale, entry[0], entry[1]);
}

export function localizeStatus(status: string | null | undefined, locale: string): string {
  return lookup(STATUS_MAP, status, locale) ?? (status || "—");
}

export function localizeLeaveType(leaveType: string | null | undefined, locale: string): string {
  return lookup(LEAVE_TYPE_MAP, leaveType, locale) ?? (leaveType || "—");
}

export function localizeSourceType(sourceType: string | null | undefined, locale: string): string {
  return lookup(SOURCE_TYPE_MAP, sourceType, locale) ?? (sourceType || "—");
}

export function localizeModuleCategory(category: string | null | undefined, locale: string): string {
  return lookup(MODULE_CATEGORY_MAP, category, locale) ?? (category || "—");
}

export function localizeModuleName(moduleKey: string | null | undefined, locale: string, fallback?: string): string {
  return lookup(MODULE_LABEL_MAP, moduleKey, locale) ?? fallback ?? (moduleKey || "");
}

export function localizeModuleDescription(moduleKey: string | null | undefined, locale: string, fallback?: string): string {
  return lookup(MODULE_DESC_MAP, moduleKey, locale) ?? fallback ?? "";
}
