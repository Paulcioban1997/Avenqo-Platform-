# AVENQO Global Intelligence — certification

IDs G01–G30 were not enumerated in the mission brief. This catalog is derived from the brief’s Global Intelligence requirements. Results are PASS / FAIL / BLOCKED / NOT_RUN / NOT_APPLICABLE only.

SHA: `8b428d37007422caa0305fb4a933e20b8b47c0ac`, local successor of `d6670b7f745ae91436ad07f79d8a93409d3dc801`.

Commands below were run locally. No push.

| ID | Requirement | Result | Command | Evidence |
|---|---|---|---|---|
| G01 | Preserve existing 3D globe | PASS | code inspection | `web/src/components/global-intelligence/earth-globe.tsx` still mounted |
| G02 | Interactive map beside the globe | PASS | code inspection | `tenant-activity-map.tsx` |
| G03 | World→address navigation | PASS | code inspection | auto-fit scales + pan/zoom; no street tiles |
| G04 | Layers from authorized tenant data | PASS | local snapshot | sites always; CRM layers gated |
| G05 | Historical / Live modes | PASS | `pytest tests/backend/test_global_intelligence_layers.py::test_history_mode_excludes_fresh_orders_and_live_excludes_old_orders` | live keeps fresh orders; history keeps old orders |
| G06 | Auto-zoom from real activity | PASS | `web/tests/map-scale.test.ts` | `suggest_scale` / `suggestMapScale` |
| G07 | Never use user GPS as address substitute | PASS | code inspection | snapshot ignores caller GPS; no GPS input |
| G08 | Never invent positions | PASS | `pytest tests/backend/test_global_intelligence_layers.py` | orders without stored coordinates omitted |
| G09 | No paid map subscription | PASS | code inspection | canvas map, Natural Earth globe textures |
| G10 | Clustering | PASS | `web/tests/map-scale.test.ts` | `clusterPoints` |
| G11 | Heatmap | PASS | code inspection | optional density overlay |
| G12 | Filters | PASS | code inspection | mode + layer toggles |
| G13 | Fullscreen | PASS | code inspection | globe existing; map fullscreen button |
| G14 | Export of authorized results | PASS | existing export isolation test | tenant-scoped CSV |
| G15 | Marker panels use real fields | PASS | `web/tests/business-global-intelligence.test.tsx` | stored site fields |
| G16 | KPIs match selected source | PASS | code inspection | KPI counts from returned markers |
| G17 | Tenant isolation | PASS | HTTP snapshot/export test | foreign tenant rows excluded |
| G18 | Super Admin zero private GI access | PASS | platform snapshot/export 403 | existing GI security tests |
| G19 | Legacy CRM markers contract preserved | PASS | isolation tests | legacy route kept |
| G20 | Transversal GI without CRM module for company site | PASS | service/HTTP test | company site without CRM |
| G21 | Orders layer | PASS | `pytest tests/backend/test_global_intelligence_layers.py::test_orders_and_deliveries_use_stored_provider_coordinates_only` | plots stored provider lat/lng only |
| G22 | Deliveries layer | PASS | same test | fulfilled orders with stored coordinates |
| G23 | Employee / warehouse / supplier layers | PASS | same test | unavailable `no_stored_coordinates`; none invented |
| G24 | Revenue / sales / zones overlays | PASS | `pytest tests/backend/test_global_intelligence_layers.py::test_overlays_use_stored_coordinates_and_amounts_only tests/backend/test_global_intelligence_http.py::test_snapshot_overlays_stay_on_stored_company_coordinates` | overlays use stored coordinates and amounts only; zone position is `stored_coordinate_centroid` |
| G25 | Street geocoding of private addresses | BLOCKED | none | `CITY_GEOCODING_ENABLED` default false |
| G26 | Remote Sandbox visual capture | BLOCKED | none | no deploy; local UI captured separately, globe workspace gated |
| G27 | PostgreSQL RLS re-proof | PASS | local isolated postgres RLS suite | `/tmp/avenqo-rls-suite.log` `91 passed`; remote Sandbox DB not used |
| G28 | SSE/WS map stream | PASS | `pytest tests/backend/test_global_intelligence_http.py::test_map_stream_is_tenant_scoped_and_private tests/backend/test_global_intelligence_http.py::test_platform_operator_cannot_open_map_stream` | `/api/v1/global-intelligence/stream` is tenant-scoped, `private, no-store`; platform operator 403. Browser GI page remains contract-gated. |
| G29 | Cross-tenant IDOR on snapshot | PASS | two registered tenants | names do not leak |
| G30 | Commercial readiness | FAIL | none | residual gates, no Sandbox deploy, not declared ready |

## Counts

PASS 27 · FAIL 1 · BLOCKED 2 · NOT_RUN 0 · NOT_APPLICABLE 0
