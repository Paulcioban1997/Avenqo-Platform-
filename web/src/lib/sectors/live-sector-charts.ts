import { COMPANY_SECTORS, getCompanySector } from "./company-sectors";

export type LiveDistributionKey = "by_product_or_service" | "by_site" | "by_event_type" | "by_category";
export type LivePeakView = "hourly" | "daily";

export interface LiveSectorChartSpec {
  /** Distribution drawn as the sector's lead chart. */
  primary: LiveDistributionKey;
  /** Time view that matters most to the activity rhythm of the sector. */
  peak: LivePeakView;
  /** Event types the sector cares about most (highlighted in the operation mix). */
  emphasis: string[];
}

const SALES = ["SaleCreated", "PaymentSettled", "PaymentRefunded"];
const APPOINTMENTS = ["AppointmentCompleted", "AppointmentBooked", "PaymentSettled"];
const FIELD = ["DeliveryCompleted", "ShipmentDispatched", "PaymentSettled"];
const BILLING = ["InvoiceCreated", "PaymentReceived", "PaymentSettled"];
const RECURRING = ["SubscriptionRenewed", "InvoiceCreated", "PaymentSettled"];

/** One explicit entry per company-sector taxonomy code (54), so no sector silently falls back. */
export const LIVE_SECTOR_CHARTS: Record<string, LiveSectorChartSpec> = {
  auto: { primary: "by_product_or_service", peak: "daily", emphasis: ["SaleCreated", "InvoiceCreated", "PaymentSettled"] },
  medical: { primary: "by_product_or_service", peak: "hourly", emphasis: APPOINTMENTS },
  restaurant: { primary: "by_product_or_service", peak: "hourly", emphasis: ["SaleCreated", "PaymentSettled", "InventoryUpdated"] },
  retail: { primary: "by_product_or_service", peak: "hourly", emphasis: SALES },
  transport: { primary: "by_site", peak: "daily", emphasis: FIELD },
  real_estate: { primary: "by_product_or_service", peak: "daily", emphasis: ["InvoiceCreated", "PaymentReceived", "SubscriptionRenewed"] },
  hospitality: { primary: "by_event_type", peak: "hourly", emphasis: ["SaleCreated", "AppointmentBooked", "PaymentSettled"] },
  beauty: { primary: "by_product_or_service", peak: "hourly", emphasis: APPOINTMENTS },
  construction: { primary: "by_site", peak: "daily", emphasis: ["InvoiceCreated", "ExpenseRecorded", "PaymentSettled"] },
  finance: { primary: "by_event_type", peak: "daily", emphasis: BILLING },
  insurance: { primary: "by_event_type", peak: "daily", emphasis: RECURRING },
  legal: { primary: "by_product_or_service", peak: "daily", emphasis: BILLING },
  education: { primary: "by_product_or_service", peak: "daily", emphasis: ["SubscriptionRenewed", "InvoiceCreated", "PaymentSettled"] },
  hr_recruitment: { primary: "by_product_or_service", peak: "daily", emphasis: BILLING },
  it_services: { primary: "by_product_or_service", peak: "daily", emphasis: RECURRING },
  manufacturing: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "ExpenseRecorded"] },
  agriculture: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "SaleCreated"] },
  wholesale: { primary: "by_product_or_service", peak: "daily", emphasis: ["SaleCreated", "ShipmentDispatched", "PaymentSettled"] },
  pharmacy: { primary: "by_product_or_service", peak: "hourly", emphasis: ["SaleCreated", "InventoryUpdated", "PaymentSettled"] },
  veterinary: { primary: "by_product_or_service", peak: "hourly", emphasis: APPOINTMENTS },
  consulting: { primary: "by_product_or_service", peak: "daily", emphasis: BILLING },
  public_services: { primary: "by_category", peak: "daily", emphasis: ["CustomBusinessEvent", "InvoiceCreated", "PaymentReceived"] },
  telecom: { primary: "by_event_type", peak: "daily", emphasis: RECURRING },
  commercial_real_estate: { primary: "by_site", peak: "daily", emphasis: ["InvoiceCreated", "PaymentReceived", "SubscriptionRenewed"] },
  property_management: { primary: "by_site", peak: "daily", emphasis: ["InvoiceCreated", "PaymentReceived", "ExpenseRecorded"] },
  fitness_gym: { primary: "by_event_type", peak: "hourly", emphasis: ["SubscriptionRenewed", "AppointmentCompleted", "SaleCreated"] },
  events: { primary: "by_product_or_service", peak: "daily", emphasis: ["AppointmentBooked", "SaleCreated", "PaymentSettled"] },
  delivery_courier: { primary: "by_site", peak: "hourly", emphasis: FIELD },
  cleaning_services: { primary: "by_site", peak: "daily", emphasis: ["AppointmentCompleted", "InvoiceCreated", "PaymentSettled"] },
  forestry: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "ExpenseRecorded"] },
  fish_aquaculture: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "SaleCreated"] },
  mining_resources: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "ExpenseRecorded"] },
  energy_utilities: { primary: "by_site", peak: "daily", emphasis: BILLING },
  environment_waste: { primary: "by_site", peak: "daily", emphasis: FIELD },
  architecture_engineering: { primary: "by_product_or_service", peak: "daily", emphasis: BILLING },
  civil_infrastructure: { primary: "by_site", peak: "daily", emphasis: ["InvoiceCreated", "ExpenseRecorded", "PaymentSettled"] },
  online_commerce: { primary: "by_product_or_service", peak: "hourly", emphasis: SALES },
  banking: { primary: "by_event_type", peak: "daily", emphasis: BILLING },
  accountancy: { primary: "by_event_type", peak: "daily", emphasis: BILLING },
  scientific_research: { primary: "by_category", peak: "daily", emphasis: ["CustomBusinessEvent", "ExpenseRecorded", "InvoiceCreated"] },
  artificial_intelligence: { primary: "by_product_or_service", peak: "daily", emphasis: RECURRING },
  robotics: { primary: "by_site", peak: "daily", emphasis: ["InventoryUpdated", "ShipmentDispatched", "ExpenseRecorded"] },
  cybersecurity: { primary: "by_category", peak: "daily", emphasis: ["CustomBusinessEvent", "InvoiceCreated", "PaymentSettled"] },
  media_journalism: { primary: "by_category", peak: "daily", emphasis: ["CustomBusinessEvent", "SubscriptionRenewed", "InvoiceCreated"] },
  aviation_aerospace: { primary: "by_site", peak: "daily", emphasis: ["CustomBusinessEvent", "ExpenseRecorded", "InvoiceCreated"] },
  maritime: { primary: "by_site", peak: "daily", emphasis: FIELD },
  rail: { primary: "by_site", peak: "daily", emphasis: FIELD },
  arts_entertainment: { primary: "by_product_or_service", peak: "daily", emphasis: ["AppointmentBooked", "SaleCreated", "PaymentSettled"] },
  fashion_textile: { primary: "by_product_or_service", peak: "daily", emphasis: ["InventoryUpdated", "SaleCreated", "ShipmentDispatched"] },
  private_security: { primary: "by_site", peak: "daily", emphasis: ["CustomBusinessEvent", "InvoiceCreated", "PaymentSettled"] },
  community_nonprofit: { primary: "by_category", peak: "daily", emphasis: ["CustomBusinessEvent", "ExpenseRecorded", "PaymentReceived"] },
  home_services: { primary: "by_site", peak: "daily", emphasis: APPOINTMENTS },
  crafts: { primary: "by_product_or_service", peak: "daily", emphasis: ["InventoryUpdated", "InvoiceCreated", "SaleCreated"] },
  custom: { primary: "by_event_type", peak: "daily", emphasis: ["CustomBusinessEvent", "SaleCreated", "PaymentSettled"] },
};

export const LIVE_SECTOR_CHART_CODES = COMPANY_SECTORS.map((sector) => sector.code);

export function liveSectorChartSpec(code: string | null | undefined): LiveSectorChartSpec {
  const known = getCompanySector(code);
  return LIVE_SECTOR_CHARTS[known?.code ?? "custom"] ?? LIVE_SECTOR_CHARTS.custom;
}

