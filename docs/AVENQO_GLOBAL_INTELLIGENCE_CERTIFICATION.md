# AVENQO Global Intelligence — certification

IDs G01–G30 were not enumerated in the mission brief. This catalog is derived from the brief’s Global Intelligence requirements. Results are PASS / FAIL / BLOCKED / NOT_RUN only.

| ID | Requirement | Result | Evidence |
|---|---|---|---|
| G01 | Preserve existing 3D globe | PASS | `web/src/components/global-intelligence/earth-globe.tsx` still mounted |
| G02 | Interactive map beside the globe | PASS | `tenant-activity-map.tsx` |
| G03 | World→address navigation | PASS | auto-fit scales + pan/zoom; no street tiles |
| G04 | Layers from authorized tenant data | PASS | sites always; CRM layers gated |
| G05 | Historical / Live modes | PASS | appointment time filters |
| G06 | Auto-zoom from real activity | PASS | `suggest_scale` / `suggestMapScale` |
| G07 | Never use user GPS as address substitute | PASS | snapshot ignores caller GPS; no GPS input |
| G08 | Never invent positions | PASS | `test_snapshot_never_invents_coordinates_or_cross_tenant_rows` |
| G09 | No paid map subscription | PASS | canvas map, Natural Earth globe textures |
| G10 | Clustering | PASS | `clusterPoints` + `web/tests/map-scale.test.ts` |
| G11 | Heatmap | PASS | optional density overlay |
| G12 | Filters | PASS | mode + layer toggles |
| G13 | Fullscreen | PASS | globe existing; map fullscreen button |
| G14 | Export of authorized results | PASS | `/export` tenant isolation test |
| G15 | Marker panels use real fields | PASS | UI test for stored site fields |
| G16 | KPIs match selected source | PASS | KPI counts from returned markers |
| G17 | Tenant isolation | PASS | HTTP snapshot/export test |
| G18 | Super Admin zero private GI access | PASS | platform snapshot/export 403 |
| G19 | Legacy CRM markers contract preserved | PASS | isolation tests still pass |
| G20 | Transversal GI without CRM module for company site | PASS | service test without CRM |
| G21 | Orders layer | NOT_RUN | no stored order coordinates |
| G22 | Deliveries layer | NOT_RUN | no stored delivery coordinates |
| G23 | Employee / warehouse / supplier layers | NOT_RUN | no stored coordinates wired |
| G24 | Revenue / sales / zones overlays | NOT_RUN | not implemented |
| G25 | Street geocoding of private addresses | BLOCKED | `CITY_GEOCODING_ENABLED` default false |
| G26 | Remote Sandbox visual capture | NOT_RUN | no deploy; local UI not opened in a browser this turn |
| G27 | PostgreSQL RLS re-proof | BLOCKED | local tests used SQLite |
| G28 | SSE/WS map stream | NOT_RUN | Global Data uses HTTP snapshot, hourly refresh |
| G29 | Cross-tenant IDOR on snapshot | PASS | two registered tenants, names do not leak |
| G30 | Commercial readiness | FAIL | residual layers, no Sandbox deploy, not declared ready |
