export const TILE_SIZE = 256;
const MERCATOR_LIMIT = 85.0511287798066;

export function wrapLongitude(longitude: number) {
  return ((longitude + 180) % 360 + 360) % 360 - 180;
}

export function latLngToWorldPx(lat: number, lng: number, zoom: number) {
  const clampedLat = Math.max(-MERCATOR_LIMIT, Math.min(MERCATOR_LIMIT, lat));
  const scale = TILE_SIZE * 2 ** zoom;
  const x = ((wrapLongitude(lng) + 180) / 360) * scale;
  const sinLat = Math.sin(clampedLat * Math.PI / 180);
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
  return { x, y: Math.max(0, Math.min(scale, y)) };
}

export function worldPxToLatLng(x: number, y: number, zoom: number) {
  const scale = TILE_SIZE * 2 ** zoom;
  const lng = wrapLongitude(x / scale * 360 - 180);
  const n = Math.PI - 2 * Math.PI * Math.max(0, Math.min(scale, y)) / scale;
  const lat = Math.atan(Math.sinh(n)) * 180 / Math.PI;
  return { latitude: lat, longitude: lng };
}

export function nearestWorldDelta(x: number, centerX: number, zoom: number) {
  const width = TILE_SIZE * 2 ** zoom;
  return ((x - centerX + width / 2) % width + width) % width - width / 2;
}

export function isMercatorLocation(lat: number, lng: number) {
  return Number.isFinite(lat) && Number.isFinite(lng) && Math.abs(lat) <= MERCATOR_LIMIT && Math.abs(lng) <= 180;
}
