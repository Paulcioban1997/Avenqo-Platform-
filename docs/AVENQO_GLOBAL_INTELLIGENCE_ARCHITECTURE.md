# AVENQO Global Intelligence — architecture

Environment: Sandbox local branch only. No Production deploy.

## Surfaces

| Surface | Route / API | Data |
|---|---|---|
| Tenant Global Data UI | `/dashboard?mode=global` | Existing 3D `EarthGlobe` plus `TenantActivityMap` |
| Transversal snapshot | `GET /api/v1/global-intelligence/snapshot` | Stored coordinates only |
| Authorized export | `GET /api/v1/global-intelligence/export` | CSV of the same authorized markers |
| Legacy company-site markers | `GET /api/v1/crm/global-intelligence/markers` | Unchanged company-site contract |
| Super Admin atlas | `GET /api/v1/platform/overview` | SaaS metadata, city-center of globe-visible companies |

Technical ids stay `global`, `live`, `history`.

## Data rules

- Company id comes from JWT/session tenant context.
- A marker is plotted only when latitude and longitude are already stored and finite.
- User GPS is never accepted as a substitute for a business address.
- Empty tenants receive no invented point. Suggested scale is `world`.
- CRM client, prospect, and appointment layers load only when the caller has `crm:clients:read` and the CRM module is active.
- Synthetic and deleted CRM clients are excluded.
- Super Admin cannot call tenant Global Data routes.

## Scale

Auto-fit uses the span of real markers: address, city, metro, regional, national, world. Clustering and heatmap operate on those same points. No paid map tiles.

## Layers implemented

`sites`, `clients`, `prospects`, `appointments`.

Layers named in the brief that still lack stored coordinates in this SHA: orders, deliveries, authorized employees, branches, warehouses, suppliers, revenue, sales, zones, operations.
