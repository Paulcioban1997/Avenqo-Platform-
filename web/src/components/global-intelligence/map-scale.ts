export type MapScale = "address" | "city" | "metro" | "regional" | "national" | "world";

export interface GeoPoint {
  latitude: number;
  longitude: number;
}

export function suggestMapScale(points: GeoPoint[]): {
  scale: MapScale;
  center: GeoPoint | null;
  span: number;
} {
  if (points.length === 0) return { scale: "world", center: null, span: 360 };
  const lats = points.map((point) => point.latitude);
  const lngs = points.map((point) => point.longitude);
  const minLat = Math.min(...lats);
  const maxLat = Math.max(...lats);
  const minLng = Math.min(...lngs);
  const maxLng = Math.max(...lngs);
  const span = Math.max(maxLat - minLat, maxLng - minLng);
  let scale: MapScale = "world";
  if (span < 0.08) scale = "address";
  else if (span < 0.45) scale = "city";
  else if (span < 1.8) scale = "metro";
  else if (span < 8) scale = "regional";
  else if (span < 25) scale = "national";
  return {
    scale,
    center: { latitude: (minLat + maxLat) / 2, longitude: (minLng + maxLng) / 2 },
    span,
  };
}

export function clusterPoints<T extends GeoPoint & { id: string }>(
  points: T[],
  cellDegrees: number,
): Array<{ id: string; latitude: number; longitude: number; count: number; members: T[] }> {
  if (cellDegrees <= 0) {
    return points.map((point) => ({
      id: point.id,
      latitude: point.latitude,
      longitude: point.longitude,
      count: 1,
      members: [point],
    }));
  }
  const buckets = new Map<string, T[]>();
  for (const point of points) {
    const key = `${Math.floor(point.latitude / cellDegrees)}:${Math.floor(point.longitude / cellDegrees)}`;
    const bucket = buckets.get(key) ?? [];
    bucket.push(point);
    buckets.set(key, bucket);
  }
  return [...buckets.entries()].map(([key, members]) => ({
    id: `cluster:${key}`,
    latitude: members.reduce((sum, item) => sum + item.latitude, 0) / members.length,
    longitude: members.reduce((sum, item) => sum + item.longitude, 0) / members.length,
    count: members.length,
    members,
  }));
}
