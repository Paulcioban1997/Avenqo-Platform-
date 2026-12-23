# AVENQO Global Intelligence — security

## Controls

- Tenant id is taken from the authenticated session, never from a query parameter.
- Snapshot and export require `data:read` or `live:read`.
- CRM layers additionally require `crm:clients:read` and CRM entitlement.
- Platform operators are denied tenant Global Data routes by the existing allowlist.
- Export returns the same authorized marker set as the snapshot. It does not add emails, phones, or revenue.
- No map API key is used. No paid tile provider is configured.
- Geocoding of new company cities stays behind `CITY_GEOCODING_ENABLED` (default false). Private CRM streets are not sent to a geocoder by this feature.

## Tests run on this branch

- `tests/backend/test_global_intelligence_isolation.py` — legacy company-site contract
- `tests/backend/test_global_intelligence_v3.py` — stored coords, no invented points, live/history appointment filter
- `tests/backend/test_global_intelligence_http.py` — tenant isolation, export, platform deny, unknown layer 422

PostgreSQL RLS re-proof on a remote Sandbox database was not run in this environment: BLOCKED.
