# Master local currency — implementation checkpoint

Candidate follows merged #327. This is a draft; **not a release or commercial certification**.

- The 49 onboarding country codes map to 43 currencies. The country's legal/billing eligibility is distinct from language.
- Existing CAD anchors and legacy Stripe price identifiers stay untouched. New foreign tariffs require a complete six-offer configuration in STRIPE_MASTER_LOCAL_PLAN_PRICES, each using a distinct immutable Stripe Price ID and provider minor-unit amount; no inferred exchange rate.
- GET /api/v1/billing/plans?country=US validates the six configured prices against Stripe before exposing local amounts. Missing/mismatching tariffs return local_price_available=false, not an invented converted tariff. Ordinary /plans preserves CAD reference behavior.
- Explicit registration billing_country locks the billing country and currency for new Master accounts; older accounts retain the existing CAD behavior. Checkout, card-first trial and plan changes use the locked currency, and foreign amounts are verified against Stripe before a payment flow.
- Missing work before merge: verify country-specific presentment availability and rate provenance, configure and test foreign prices exclusively in Stripe TEST, connect the header country selection and all pricing/signup/onboarding/billing/Flutter views to the exact tariff endpoint, audit invoice conversion and tax/settlement handling, verify provider webhooks and renewals, certify margin. No LIVE transaction or tariff modification.
- Full CI and hosted acceptance are required. No local test claim: the Windows executor remains unavailable during this checkpoint.

### Web candidate (not deployed)
- Explicit marketing country selection persists independently from language; choosing a regional language selects its default country, then the country can be changed independently.
- Pricing and registration show foreign amounts only from a complete provider-verified country quote. Unavailable offers are not silently converted or payable in CAD. Canadian anchor values remain unchanged.
- New foreign registrations carry the ISO billing country and the server freezes billing currency through onboarding. Authenticated subscription and checkout read the server lock and refuse unavailable quotes; plan and interval from server take precedence over old browser intent.
- Quote path is rate-limited; tests cover stale asynchronous responses and persistence. Final CI and hosted end-to-end acceptance remain mandatory.
- Pending: Flutter and all invoice/payment amount presentation including zero-decimal currencies, server binding of checkout to the exact quote, provider country/currency availability, approved currency pricing and profitability, actual Stripe TEST lifecycle, 44-language interface checks, and production release gate. No Stripe LIVE test or production promotion occurred.


### 2026-12-29 — #328 merged to Sandbox, not Production
- Candidate 44a0dee3e961288788340a581db95b2b09ea057b: CI 52449849118 and security 52449849109 succeeded. Backend PostgreSQL migration/RLS batch: 105 passed, including intentional denied access and pre-migration tests. Other suites contain skips; this is not the seven Master certifications.
- Merge e867e9e49d8ba94387935c7e7b60108341c81e1f targets integration/avenqo-sandbox-latest-20261113; Render dep-dcpk06c9v7es73f0un8g live; Railway API ac12cf51-79cd-4faf-92c6-41437f7e8c1d success; Railway production remains on main. Post-merge CI 52453968241 in progress at checkpoint.
- Hosted UI actually shows 249 localized country/territory options, including TR/TRY, RO/RON, FR/EUR and NZ/NZD. Turkish pricing hero and trial/tax wording display in Turkish with TRY; the three prices currently show localized unavailable state, not CAD.
- Explicit Stripe TEST connector account acct_1Tg86nK4vojCzpX2 returns active TRY Base monthly Price price_1Urrc9K4vojCzpX27orOpvcY at 251763 minor units, livemode=false. The deployed Railway API logged Stripe resource_missing HTTP 404 for the same Price ID at 05:09:38 UTC. Railway OAuth redacts STRIPE_SECRET_KEY; do not guess or change credentials. Verify the account/mode of the actual Sandbox credential and existing CAD/historical prices plus webhook signing configuration before changing the binding. No LIVE testing. Provider-only Stripe test lifecycles do not certify Avenqo integration.
- Follow-up candidate: seven supplemental commercial pricing strings across 41 primary languages / 44 locales; CAD tax-anchor contract and generated Web/Dart consistency tested locally; Chinese local tax label no longer hardcoded as Canadian dollars. Other untranslated strings/FAQ and authenticated UI remain unvalidated. Full CI and hosted verification pending; translations are not native-reviewed.
