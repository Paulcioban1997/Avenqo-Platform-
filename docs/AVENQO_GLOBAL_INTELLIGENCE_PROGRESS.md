# AVENQO Global Intelligence — progress

Date: 2026-12-20  
Branch: `cursor/avenqo-cosmic-premium-v3-9d53`  
Status: local implementation. Not pushed. Not commercially ready.

## Done

- Preserved the existing 3D globe.
- Added a canvas activity map with auto-fit, clustering, heatmap, pan/zoom, fullscreen, and layer filters.
- Added transversal snapshot/export APIs gated by `data:read` or `live:read` and an active subscription.
- Kept `/api/v1/crm/global-intelligence/markers` and its isolation tests.
- Historical/Live filters apply to appointment markers from stored client addresses.

## Partial

- World→address navigation is auto-fit plus pan/zoom on stored points. There is no street-tile basemap.
- Marker panel shows stored name, street when present, city, country, timezone, local time, day/night.

## Missing / blocked

- Orders, deliveries, employees, warehouses, suppliers, revenue overlays: no stored coordinates used at runtime.
- Street geocoding remains off while `CITY_GEOCODING_ENABLED` is false.
- Paid map providers were not added.
