export interface TrendSeriesPoint {
  revenue: number;
  orders: number;
  customers?: number | null;
  conversion_rate?: number | null;
}

/** A series is drawn only when at least two periods carry a real, finite value. */
function realSeries(values: Array<number | null | undefined>): number[] | undefined {
  const usable = values.filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  return usable.length >= 2 ? usable : undefined;
}

/**
 * Mini-chart series for a KPI tile, from the per-period trend returned by the API.
 * Returns undefined whenever the data does not really contain the series.
 */
export function trendSparkline(
  key: string,
  points: readonly TrendSeriesPoint[],
  conversionType?: string | null,
): number[] | undefined {
  if (points.length < 2) return undefined;
  if (key === "revenue") return points.map((point) => point.revenue);
  if (key === "orders") return points.map((point) => point.orders);
  if (key === "average_order_value" || key === "aov") {
    return realSeries(points.filter((point) => point.orders > 0).map((point) => point.revenue / point.orders));
  }
  if (key === "customers" || key === "active_customers") return realSeries(points.map((point) => point.customers));
  if (key === "ecommerce_conversion_rate" && conversionType === "sessions") {
    return realSeries(points.map((point) => point.conversion_rate));
  }
  return undefined;
}
