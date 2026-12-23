export type ResourceState = "loading" | "ready" | "forbidden" | "unavailable" | "error";

export interface Resource<T> {
  state: ResourceState;
  data: T | null;
}

export interface SalesTrendPoint {
  period: string;
  revenue: number;
  orders: number;
}

export interface SalesForecastPoint {
  period: string;
  value: number;
  orders_volume?: number | null;
  lower_bound?: number | null;
  upper_bound?: number | null;
}

export interface SalesForecast {
  granularity: string;
  method?: string | null;
  horizon?: number | null;
  forecasted_total: number;
  forecasted_orders?: number | null;
  lower_bound?: number | null;
  upper_bound?: number | null;
  historical_context?: string | null;
  points: SalesForecastPoint[];
}

export interface SalesSummaryPayload {
  status?: string;
  available?: boolean;
  currency: string;
  summary: {
    revenue: number;
    orders: number;
    average_order_value?: number;
    revenue_change_percent?: number | null;
    orders_change_percent?: number | null;
  } | null;
  trend?: { granularity: string; points: SalesTrendPoint[] } | null;
  forecast: SalesForecast | null;
  forecast_unavailable_reason?: string | null;
  data_freshness?: { freshness_status?: string; last_updated_at?: string | null } | null;
}

export interface AnomalySource {
  selection?: string | null;
  provider?: string | null;
  name?: string | null;
}

export interface InventoryAnomaly {
  id: string;
  type?: string;
  product: string;
  sku: string;
  metric?: string;
  explanation?: string;
  expected_range: { lower: number; upper: number | null };
  observed_value: number;
  delta: number;
  severity: string;
  detected_at?: string;
  source?: AnomalySource;
}

export interface InventoryPayload {
  anomalies: InventoryAnomaly[];
  anomaly_state?: string;
  anomaly_sample_size?: number;
}

export interface RecommendationItem {
  id: string;
  type: string;
  severity: string;
  priority?: string;
  title: string;
  description: string;
  metric: string;
  period?: string | null;
  source?: AnomalySource;
  evidence?: Record<string, unknown>;
  confidence?: number | null;
  estimated_impact?: number | null;
  affected_product?: { name?: string | null } | null;
  suggested_action?: string;
  action_route?: string | null;
}

export interface RecommendationsPayload {
  currency?: string;
  recommendation_state?: string;
  recommendations: RecommendationItem[];
}

export interface SectorEntry {
  code: string;
  engine_sector: string;
  label?: string;
  label_fr?: string;
  label_en?: string;
  declared_source?: string;
  custom_name?: string | null;
  is_primary?: boolean;
}

export interface SectorSuggestion extends SectorEntry {
  id: string;
  confidence: number;
  sources: { name: string | null; confidence: number }[];
}

export interface SectorKpiDefinition {
  key: string;
  label_fr: string;
  label_en: string;
  unit?: string;
  sector_code?: string;
}

export interface SectorProfilePayload {
  primary: SectorEntry;
  secondary: SectorEntry[];
  suggestions: SectorSuggestion[];
  recommended_modules: string[];
  suggested_kpis: SectorKpiDefinition[];
  needs_confirmation?: boolean;
  can_edit?: boolean;
}

export interface LiveKpi {
  key: string;
  label_fr: string;
  label_en: string;
  unit?: string;
  value: number;
  previous_value?: number | null;
  delta_percent?: number | null;
  currency?: string | null;
}

export interface LiveAlert {
  id: string;
  name?: string;
  metric_key?: string;
  current_value?: number;
  threshold?: number;
  severity?: string;
}

export interface LivePayload {
  live_status?: string;
  is_live?: boolean;
  currency?: string;
  kpis: LiveKpi[];
  triggered_alerts: LiveAlert[];
}

export type ForecastHorizon = "7d" | "30d" | "90d";

export interface SplitItem {
  label: string;
  revenue: number;
  orders: number;
  share: number;
}

export interface DimensionSplit {
  available: boolean;
  reason?: string | null;
  items: SplitItem[];
}

export interface ConversionPayload {
  available: boolean;
  reason?: string | null;
  value?: number | null;
  type?: string | null;
}

/** Tenant-scoped breakdowns read from `/api/v1/dashboard`; only real, authorised rows ever appear here. */
export interface BreakdownPayload {
  currency?: string;
  regional_split: DimensionSplit;
  category_split: DimensionSplit;
  conversion: ConversionPayload;
}

export interface EnterpriseIntelligenceData {
  sales: Resource<SalesSummaryPayload>;
  inventory: Resource<InventoryPayload>;
  recommendations: Resource<RecommendationsPayload>;
  sector: Resource<SectorProfilePayload>;
  live: Resource<LivePayload>;
  /** Present only when the caller asked for it (the full module); the dashboard summary never fetches it. */
  breakdown?: Resource<BreakdownPayload>;
  reload: () => void;
  refreshing: boolean;
}
